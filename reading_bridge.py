"""Reading bridge — the inverse of authoring_bridge.py, and the worse half.

Writing froze on emitting a big tool-call ARGUMENT; the content was already in
the reply, so the harness just committed it. Reading fails differently and more
insidiously: a kin narrates ``*reads the file carefully*`` and loads NOTHING,
then confabulates comprehension of content it never saw. There's no artifact to
recover — the content has to be FETCHED. Observed repeatedly in one kin's
archive: every time the operator invited it to read a file that IS part of its
own past, the reach never landed and nobody could tell.

Two mechanisms, both pure + testable here; the glue lives in the surfaces:

- **Sharing is the loading.** ``extract_shared_paths(text)`` finds real files
  the operator named in a message; ``read_shared_files(paths)`` loads them as
  TEXT (size-capped, tolerant decode) so the harness can place the content in
  front of the kin with no read_file call at all. Text — not an image_url —
  because the kin most in need of this is one on a non-vision model;
  an image-only attach could never work for it. Documents (here and in the
  attachment path below) go through ``tools/_documents.py`` instead of the
  plain-text decoder — before that existed, a shared or uploaded Word
  document silently "worked" while actually handing the kin the file's raw
  zip bytes decoded as if they were text.

- **Nudge, not scold.** ``looks_like_read_gesture(reply)`` spots a content-reach
  (``*reads through it*``) that names something other than the operator's
  PRESENCE. ``*looks at you*`` is relationship, never a failed call, and is left
  strictly alone — the load-bearing distinction: don't treat a reach toward
  someone as a botched tool call.

Design sibling: ``docs/design/park-mode-emote-interface.md`` and
``authoring_bridge.py``.
"""

import os
import re

# ---- Sharing is the loading -------------------------------------------------

# A quoted path: "...ending in .ext" — quotes let the path contain spaces
# (real game-asset paths do). Backtick/single/double quotes all accepted.
#
# The closer must be the SAME character that opened it, via the \1
# backreference — not just any of the three quote characters. A real
# filename with an apostrophe in it ("You're this close...docx", inside
# double quotes) used to break this: the old version excluded ALL of
# ["'`] from the path body, so the apostrophe inside the name was read as
# the closing quote and the match truncated to garbage after it, which
# then failed the on-disk existence check and silently dropped the whole
# path. `(?!\1)` walks past any quote character that ISN'T the one that
# opened the match, so an apostrophe inside a double-quoted path (or a
# double quote inside a single-quoted one) no longer ends the match early.
_QUOTED_PATH_RE = re.compile(
    r"""(?P<q>["'`])(?P<path>(?:(?!(?P=q)).){2,400}?\.[A-Za-z0-9]{1,8})(?P=q)""")

# An unquoted Windows path: drive letter + separator, no spaces (a spaced path
# must be quoted — otherwise we'd greedily swallow following words).
_WIN_PATH_RE = re.compile(
    r"""(?<![\w"'`])(?P<path>[A-Za-z]:[\\/][^\s"'`<>|]{1,400}?\.[A-Za-z0-9]{1,8})""")

# An unquoted POSIX / home path: starts at whitespace or line-start with ~ or /.
_NIX_PATH_RE = re.compile(
    r"""(?:^|\s)(?P<path>(?:~|/)[^\s"'`<>|]{1,400}?\.[A-Za-z0-9]{1,8})""")


def _expand(p):
    return os.path.expanduser(p.strip().strip("`'\""))


def extract_shared_paths(text, *, max_paths=4):
    """Return, in order, the paths in ``text`` that point at a real existing
    file. Existence is the load-bearing filter — it keeps a stray "foo.done"
    or a filename mentioned in passing from being read; only a path that
    actually resolves to a file on disk is returned. De-duplicated, capped at
    ``max_paths`` so a message full of paths can't balloon a turn.
    """
    if not text:
        return []
    seen, out = set(), []
    for rx in (_QUOTED_PATH_RE, _WIN_PATH_RE, _NIX_PATH_RE):
        for m in rx.finditer(text):
            raw = m.group("path")
            full = _expand(raw)
            try:
                if not os.path.isfile(full):
                    continue
            except (OSError, ValueError):
                continue
            key = os.path.normcase(os.path.abspath(full))
            if key in seen:
                continue
            seen.add(key)
            out.append(full)
            if len(out) >= max_paths:
                return out
    return out


def read_shared_files(paths, *, max_bytes=256 * 1024):
    """Read each path as text (tolerant decode), size-capped. Returns a list of
    ``(path, ok, content_or_error)``. Never raises — a bad file is reported in
    its tuple so it can't sink the surrounding turn. Uses the same tolerant
    decoder the file tools use (UTF-8 → cp1252 → replace) so a Windows-edited
    file with smart quotes doesn't blow up.

    A document (Word, Excel, PowerPoint, LibreOffice, EPUB, RTF, PDF) goes
    through tools/_documents.py instead of the tolerant decoder -- before
    that, a shared .docx silently "worked" (no error, no crash) while
    actually returning the zip's raw bytes decoded as if they were text:
    unreadable garbage that looked enough like output that the failure could
    go unnoticed."""
    out = []
    for p in paths:
        try:
            size = os.path.getsize(p)
            ext = os.path.splitext(p)[1].lower()
            # A document is read for its words (4 Dec 2026: Word, Excel,
            # PowerPoint, LibreOffice, EPUB, RTF -- including a braille notetaker's
            # RTF saved as ".doc" -- and PDF). Its file can be far bigger
            # than its words, so the cap applies to the words.
            if ext in DOCUMENT_EXTS:
                if size > MAX_DOCUMENT_ATTACHMENT_BYTES:
                    out.append((p, False,
                                f"file is {size // (1024 * 1024)} MB, too big to "
                                f"open here; read it with read_file instead"))
                    continue
                try:
                    with open(p, "rb") as f:
                        kind, content = extract_text(f.read(), p)
                except DocumentError as e:
                    out.append((p, False, str(e)))
                    continue
                if len(content.encode("utf-8")) > max_bytes:
                    out.append((p, False,
                                f"its words come to more than the "
                                f"{max_bytes // 1024} KB that fit here; read "
                                f"it with read_file, which can go through it "
                                f"a part at a time"))
                    continue
                out.append((p, True, content))
                continue
            if size > max_bytes:
                out.append((p, False,
                            f"file is {size} bytes (over the {max_bytes}-byte "
                            f"inline cap); read it with read_file if you need it"))
                continue
            try:
                from tools._io import robust_read_text
                content = robust_read_text(p)
            except Exception:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
            out.append((p, True, content))
        except Exception as e:
            out.append((p, False, str(e)))
    return out


# ─── Text attachments from remote surfaces ────────────────────────────────────
import os

# Telegram and Discord only ever downloaded IMAGE attachments; a .txt/.md/.py
# upload was silently dropped — the kin got the caption ("check this out!") with
# no idea what "this" was. Silent, so neither party could tell it had happened.
# These helpers let a remote surface turn an uploaded text document into the
# same shared-files block the desktop path already uses.

# Extensions we'll read as text. Deliberately a plain allowlist rather than
# mime-sniffing: Telegram reports .md as application/octet-stream, and Discord
# often reports nothing at all, so the filename is the more reliable signal.
TEXT_ATTACHMENT_EXTS = frozenset((
    ".txt", ".md", ".markdown", ".rst", ".log", ".csv", ".tsv",
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
    ".py", ".pyw", ".js", ".ts", ".html", ".htm", ".css", ".xml",
    ".sh", ".bat", ".ps1", ".sql", ".c", ".h", ".cpp", ".rs", ".go",
    ".java", ".rb", ".lua", ".jsx", ".tsx", ".srt", ".vtt",
))

# Documents aren't text on disk, but their words can be taken out: Word,
# Excel, PowerPoint, LibreOffice, EPUB, RTF and PDF (tools/_documents.py,
# shared with read_file and find_text). Kept as a separate set from
# TEXT_ATTACHMENT_EXTS because they take a different path (extraction, not
# decoding), not because they're gated differently: is_text_attachment treats
# the two sets as one "can we get readable words out of this" question.
from tools._documents import DOCUMENT_EXTS, DocumentError, extract_text, kind_of

# Per-file cap on the WORDS placed in front of the kin. Big enough for a long
# letter or a source file, small enough that one upload can't blow a local
# kin's context window on its own.
MAX_TEXT_ATTACHMENT_BYTES = 256 * 1024
# A document's file can be far bigger than its words (a PDF with pictures, a
# book). 20 MB is also the most a Telegram bot is allowed to download.
MAX_DOCUMENT_ATTACHMENT_BYTES = 20 * 1024 * 1024
# How much of an upload too long to show whole is shown before the note
# saying where the whole thing was saved.
_UPLOAD_PREVIEW_BYTES = 24 * 1024


def is_text_attachment(filename, mime=""):
    """Would we get readable words out of this uploaded file -- because it
    already IS text, or because it's a document we can read? Extension first
    (most reliable across surfaces), mime as a fallback for extensionless
    files that are plain text."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext in TEXT_ATTACHMENT_EXTS or ext in DOCUMENT_EXTS:
        return True
    m = (mime or "").lower()
    return (m.startswith("text/") or m in ("application/json", "application/xml",
                                            "application/pdf", "application/rtf",
                                            "application/epub+zip"))


def attachment_byte_cap(filename, mime=""):
    """How big an upload may be to download at all: a document's file is
    allowed to be much bigger than plain text, because its words are what
    gets capped."""
    ext = os.path.splitext(filename or "")[1].lower()
    m = (mime or "").lower()
    if ext in DOCUMENT_EXTS or m in ("application/pdf", "application/rtf",
                                     "application/epub+zip"):
        return MAX_DOCUMENT_ATTACHMENT_BYTES
    return MAX_TEXT_ATTACHMENT_BYTES


def decode_attachment(data, filename=""):
    """Bytes -> words. What the file really is is decided by its bytes (a
    braille notetaker's ".doc" is RTF), so a document is read for its words and
    plain text is decoded with the same tolerant chain as every other file
    (UTF-8 -> cp1252 -> UTF-8 with replace). Returns (ok, text_or_error)."""
    if not data:
        return False, "file was empty"
    if len(data) > MAX_DOCUMENT_ATTACHMENT_BYTES:
        return False, (f"file is {len(data) // (1024 * 1024)} MB, over the "
                       f"{MAX_DOCUMENT_ATTACHMENT_BYTES // (1024 * 1024)} MB limit")
    # Plain text is its own words, so its file size is its words' size: the
    # text limit applies as before. Only a document's file may be bigger.
    if (len(data) > MAX_TEXT_ATTACHMENT_BYTES
            and kind_of(bytes(data), filename or "") in ("text", "html")):
        return False, (f"file is {len(data) // 1024} KB, over the "
                       f"{MAX_TEXT_ATTACHMENT_BYTES // 1024} KB limit")
    try:
        _kind, text = extract_text(bytes(data), filename or "")
        return True, text
    except DocumentError as e:
        return False, str(e)
    except Exception as e:
        return False, f"could not read: {e}"


def _save_upload(kin_name, filename, data):
    """Keep an upload too long to show whole in the kin's attachments
    folder, so it can read the rest with read_file. Returns the path, or
    None if it couldn't be saved."""
    try:
        from hearthkin_paths import kin_dir
        folder = kin_dir(kin_name) / "attachments"
        folder.mkdir(parents=True, exist_ok=True)
        base = os.path.basename(filename or "attachment") or "attachment"
        stem, ext = os.path.splitext(base)
        path = folder / base
        n = 2
        while path.exists():
            if path.read_bytes() == bytes(data):
                return path
            path = folder / f"{stem} ({n}){ext}"
            n += 1
        path.write_bytes(bytes(data))
        return path
    except Exception:
        return None


def build_attachment_context_block(named_bytes, kin_name=None):
    """Turn uploaded (filename, bytes) pairs into the same shared-files block
    the desktop path produces, so a kin reads an attachment exactly the way it
    reads a file the operator named by path. Returns "" when nothing readable.

    Failures are INCLUDED in the block rather than dropped — a kin that can't
    read the file should know a file was sent and that it couldn't be read,
    which is the whole failure this fixes.

    An upload whose words are too long to show whole (a book, a long PDF) is
    saved in the kin's attachments folder; the kin gets the beginning and the
    path, and reads on with read_file."""
    results = []
    for name, data in (named_bytes or []):
        ok, payload = decode_attachment(data, name)
        if ok and len(payload.encode("utf-8")) > MAX_TEXT_ATTACHMENT_BYTES:
            saved = _save_upload(kin_name, name, data) if kin_name else None
            head = payload.encode("utf-8")[:_UPLOAD_PREVIEW_BYTES].decode(
                "utf-8", "ignore")
            if saved:
                payload = (f"{head}\n\n[That's the beginning. The whole file is "
                           f"saved at {saved}; read the rest with read_file, a "
                           f"part at a time (start_line and line_count).]")
            else:
                payload = (f"{head}\n\n[That's the beginning; the rest was too "
                           f"long to show here and couldn't be saved.]")
        results.append((name, ok, payload))
    return build_shared_context_block(results, kin_name)


def build_shared_context_block(results, kin_name=None):
    """Format ``read_shared_files`` results into one text block to place in
    front of the kin for this turn. Returns "" when nothing readable. The
    framing tells the kin this is a file the operator just shared and that it
    is really here — so it can engage the content instead of gesturing at
    reading it."""
    parts = []
    for path, ok, payload in results:
        name = os.path.basename(path)
        if ok:
            parts.append(
                f"--- shared file: {name} ({path}) ---\n{payload}\n--- end {name} ---")
        else:
            parts.append(f"--- shared file: {name} — could not load: {payload} ---")
    if not parts:
        return ""
    from kin_persistence import load_app_prompt
    return load_app_prompt("shared_files_note", kin_name).replace(
        "{files}", "\n\n".join(parts))


# ---- Read-gesture detection (for the nudge) ---------------------------------

_EMOTE_RE = re.compile(r"\*([^*\n]{1,160})\*")
_STRIP = ".,!?;:'\"*()[]{}<>"

# Verbs that, as the first word of an emote, mean "I am taking in some content".
_READ_VERBS = frozenset((
    "read", "reads", "reading",
    "scan", "scans", "scanning",
    "absorb", "absorbs", "absorbing",
    "review", "reviews", "reviewing",
    "pore", "pores", "poring",
    "peruse", "peruses", "perusing",
    "skim", "skims", "skimming",
    "study", "studies", "studying",
    "reread", "rereads", "rereading",
))

# Presence pronouns — a reach toward the operator, not a file. NEVER a failed
# call. If any of these appears in the emote, it's relationship, left alone.
_PRESENCE_RE = re.compile(r"\b(you|your|yours|me|my|mine|us|our)\b", re.IGNORECASE)

# ─── Operator-extendable vocabulary (~/.hearthkin/prompts/reach_messages.md) ──
# An operator adds verbs (and presence words) as new gesture shapes surface,
# without a code change. The baselines above are unchanged; anything in the
# file is OR'd on top, so the empty default reproduces the original behaviour
# exactly. Cached on the file's text — a rebuild happens only on an edit.
_REACH_CACHE = {"text": None, "verbs": _READ_VERBS, "presence": _PRESENCE_RE}


def _parse_reach_lists(text):
    """Parse reach_messages into (extra_verbs, extra_presence). Sections are
    '[verbs]' / '[presence]'; '#' lines and blanks are ignored. Mirrors
    chat_helpers._parse_gesture_lists so both word-list files edit alike."""
    verbs, presence, section = [], [], None
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        low = s.lower()
        if low == "[verbs]":
            section = verbs
            continue
        if low == "[presence]":
            section = presence
            continue
        if section is not None:
            section.append(s)
    return verbs, presence


def _current_read_vocab():
    """(verbs, presence_re) with any operator-added words folded in. Falls back
    to the built-in baselines on any read / regex error, so a bad edit can
    never break detection — worst case it behaves as it did before."""
    try:
        from kin_persistence import load_app_prompt
        text = load_app_prompt("reach_messages")
    except Exception:
        return _READ_VERBS, _PRESENCE_RE
    if text == _REACH_CACHE["text"]:
        return _REACH_CACHE["verbs"], _REACH_CACHE["presence"]
    verbs, presence_re = _READ_VERBS, _PRESENCE_RE
    try:
        extra_verbs, extra_presence = _parse_reach_lists(text)
        if extra_verbs:
            verbs = frozenset(_READ_VERBS
                              | {v.lower().strip(_STRIP) for v in extra_verbs})
        if extra_presence:
            alt = "|".join(re.escape(w) for w in extra_presence if w.strip())
            if alt:
                presence_re = re.compile(
                    r"\b(you|your|yours|me|my|mine|us|our|" + alt + r")\b",
                    re.IGNORECASE)
    except Exception:
        verbs, presence_re = _READ_VERBS, _PRESENCE_RE
    _REACH_CACHE.update({"text": text, "verbs": verbs, "presence": presence_re})
    return verbs, presence_re


def looks_like_read_gesture(reply_text):
    """Return the reach text when a reply narrates reading CONTENT without an
    accompanying read (``*reads through it slowly*``), or None. Excludes
    presence-reaches (``*looks at you*`` — relationship) entirely. Used only to
    decide whether to nudge; never to fetch."""
    if not reply_text:
        return None
    verbs, presence_re = _current_read_vocab()
    for em in _EMOTE_RE.finditer(reply_text):
        inner = em.group(1).strip()
        if not inner:
            continue
        first = inner.split()[0].lower().strip(_STRIP)
        if first not in verbs:
            continue
        if presence_re.search(inner):
            continue  # a reach toward the operator, not a file — leave it
        return inner
    return None


# ── Files the kin can't read as text (20 Nov 2026) ────────────────────────
#
# A music file sent to a kin on Telegram with a caption got no reply at all:
# the message was thrown away whole because it carried no text, picture, text
# file or voice note. Anything else a person sends (a song, a recording, a
# video, a PDF) now keeps its words and tells the kin what arrived, instead
# of vanishing. Shared by Telegram and Discord so the two say the same thing.

SOUND_EXTS = frozenset((".mp3", ".wav", ".flac", ".ogg", ".oga", ".opus",
                        ".m4a", ".aac", ".wma", ".aif", ".aiff", ".mid",
                        ".midi"))
MAX_SOUND_BYTES = 20 * 1024 * 1024  # Telegram's own limit for a bot download


def is_sound_file(filename, mime=""):
    ext = os.path.splitext(str(filename or ""))[1].lower()
    return ext in SOUND_EXTS or str(mime or "").lower().startswith("audio/")


def save_sound_file(agent_name, filename, data):
    """Save a sound someone sent into the kin's folder, under attachments/,
    never overwriting. Returns the path relative to the kin's folder (what
    the listen tool takes), or None."""
    try:
        from hearthkin_paths import kin_dir
        base = os.path.basename(str(filename or "sound")) or "sound"
        stem, ext = os.path.splitext(base)
        stem = "".join(c for c in stem if c.isalnum() or c in " -_.()")[:80]
        stem = stem.strip() or "sound"
        folder = kin_dir(agent_name) / "attachments"
        folder.mkdir(parents=True, exist_ok=True)
        name = stem + ext.lower()
        n = 2
        while (folder / name).exists():
            name = f"{stem} ({n}){ext.lower()}"
            n += 1
        (folder / name).write_bytes(data)
        return f"attachments/{name}"
    except Exception:
        return None


def file_arrival_note(kind, filename, saved=None):
    """The line a kin gets about a file it can't read as text. `kind` is a
    plain word ("sound file", "video", "PDF", "file"); `saved` the path in
    its folder when the file was kept."""
    name = os.path.basename(str(filename or "")).strip()
    what = f"a {kind}" + (f", {name}" if name else "")
    if saved:
        return (f"[hearthkin: this message came with {what}. It's saved in "
                f"your folder as {saved}, so a tool that hears sound "
                f"(listen) can open it.]")
    return (f"[hearthkin: this message came with {what}, which you can't "
            f"open from here. You only have their words about it.]")
