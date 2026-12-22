# SPDX-License-Identifier: CC0-1.0

"""Shared helpers for the filesystem tools: atomic write, kin-scoped
path resolution, tolerant text decoding.

Imported by write_file, edit_file, read_file, memory_search, note —
anywhere a tool touches the filesystem and we want predictable
behavior:

  - atomic_write_text: all-or-nothing writes via temp-file rename.
  - resolve_kin_path: relative paths land inside the kin's own folder,
    not the Python process's cwd.
  - find_existing_path / heal_parent_dirs: forgiving fallback resolution
    for when a model gets a path ALMOST right (a phantom space after a
    paren, a case slip) — fuzzy-match each component against disk, but
    only when the match is unambiguous. Reads/edits heal the whole path;
    writes heal only the parent chain so a new-file write is never
    silently redirected onto an existing file.
  - robust_decode / robust_read_text: tolerant UTF-8 → cp1252 →
    UTF-8-with-replace decode chain so Windows-edited files with
    smart-character bytes (em-dash, en-dash, smart quotes) don't
    blow up the strict-UTF-8 readers.

Kept separate from `hearthkin.pyw`'s helpers to avoid the tools/
package having to import the main script (and the circular dependency
that would create)."""

import os
import re
import tempfile
from pathlib import Path

from hearthkin_paths import kin_dir


def robust_decode(data):
    """Decode bytes as text with a fallback chain that handles file shapes
    commonly seen on Windows. UTF-8 is tried first (matches anything the
    Python ecosystem writes); cp1252 catches files edited in Windows-
    native tools where em-dashes, en-dashes, and smart quotes ended up
    as single 0x80–0x9F bytes; UTF-8 with errors="replace" is the
    last-resort fallback so genuinely malformed input still returns a
    usable (if lossy) string rather than raising.

    Without the cp1252 fallback, memory_search crashed on a kin's own
    soul/memory because the prose used em-dashes (0x97 in cp1252) and
    the read pass was strict-UTF-8. With it, those characters round-trip
    correctly into Unicode em-dashes instead of mojibaking into `?`."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError:
        pass
    return data.decode("utf-8", errors="replace")


def robust_read_text(path):
    """Read a file and decode it tolerantly via `robust_decode`. Raises
    only on file I/O errors (missing file, permission, etc.) — never on
    encoding."""
    return robust_decode(Path(path).read_bytes())


def atomic_write_bytes(path, data):
    """atomic_write_text for a file that isn't text (a document): written to
    a temp file beside it, then renamed over, so the original is never left
    half-written."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, str(path))
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_write_text(path, content):
    """Write `content` to `path` atomically. Creates parent directories
    if missing. On any error during the write, the temp file is cleaned
    up and the exception re-raised — the destination is never partially
    overwritten."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        os.replace(tmp, str(path))
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def shared_inbox(agent_name):
    """The one file outside a kin's own folder that every kin may use: the kin
    inbox (~/.hearthkin/kin/inbox.md), where kin leave each other notes and
    Hearthkin news is posted. The heartbeat and the base prompt both point
    kin at it by its full path, so a fenced kin (Telegram, Discord, wake-ups,
    heartbeats) was refused the very file it was told to read (23 Nov 2026,
    found while fencing wake-ups). Returns the resolved path, or None."""
    if not agent_name:
        return None
    try:
        return (kin_dir(agent_name).parent / "inbox.md").resolve()
    except Exception:
        return None


def _is_shared_inbox(path, agent_name):
    box = shared_inbox(agent_name)
    if box is None:
        return False
    try:
        return Path(path).expanduser().resolve() == box
    except Exception:
        return False


class FenceRefusal(str):
    """A refusal because of a fence the person keeps (their places, the
    person-only folder, Hearthkin's own files), as opposed to a mistake like
    an empty path. resolve_kin_path tells the kin to say so to its person,
    and writes it in the logbook, so the person learns of it either way
    (9 Dec 2026: "I won't know until it tells me, or until the app itself
    does")."""


def _person_only_refusal(path):
    """The person-only folder holds what only the person decides (the places
    a kin can reach, for one). No kin may read or change it, on any surface,
    the desktop included."""
    from ._places import is_person_only
    if is_person_only(path):
        return FenceRefusal(
            "that folder holds what only your person decides, and no "
            "kin's file tools can open it, on any surface.")
    return None


def _hearthkin_write_refusal(path, for_write):
    """Hearthkin's own records, which only Hearthkin writes: the logs folder,
    with the logbook of what changed in it (logbook.py, 9 Dec 2026). A kin
    may read them; no kin's file tools may change them, on any surface, the
    desktop included. A record the recorded can rewrite isn't one."""
    if not for_write:
        return None
    try:
        from hearthkin_paths import logs_dir, config_dir
        root = logs_dir().resolve()
        p = Path(path).expanduser().resolve()
        if p == root or root in p.parents:
            return FenceRefusal(
                "that's Hearthkin's own record (the logs folder, with the "
                "logbook of what changed). You can read it; only "
                "Hearthkin writes it, on every surface.")
        # Hearthkin's own settings file, the app-wide one (9 Dec 2026).
        if p == (config_dir() / "config.json").resolve():
            return FenceRefusal(
                "that's Hearthkin's own settings file, the app-wide one. "
                "You can read it; only your person changes it, in "
                "Hearthkin's Preferences.")
    except Exception:
        pass
    return None


# The fence's value on a wake-up or a heartbeat (hearthkin_cron.wake_confine):
# truthy like True, so every "if confine:" holds as before, and it also says
# nobody is watching, so the places open only while talking stay shut
# (12 Dec 2026). Passed down with the call, never read from shared state: a
# heartbeat and a chat can run at the same moment in one process.
UNATTENDED = "unattended"


def _place_check(path, agent_name, for_write, unattended=False):
    """(allowed, error) for a path outside the kin's folder on a fenced
    surface: allowed if it's in one of the kin's places, and for a write,
    only a read-and-write place."""
    from ._places import describe, place_for
    hit = place_for(path, agent_name, unattended)
    if hit is None:
        if unattended and place_for(path, agent_name) is not None:
            return False, FenceRefusal(
                f"{path} is in a place your person opened to you only while "
                f"you're talking, not on wake-ups or heartbeats. Your places "
                f"here: {describe(agent_name, True)}.")
        return False, None
    root, write, _raw = hit
    if for_write and not write:
        return False, FenceRefusal(
            f"{root} is open to you to read, not to change. "
            f"Your places: {describe(agent_name)}.")
    return True, None


# ── Other spellings of a path (12 Dec 2026) ──────────────────────────────
#
# Found by trying them, on the desktop, where file tools reach anywhere:
# "\\?\C:\..." (Windows' long-path form of an ordinary path) and
# "\\localhost\C$\..." (this computer's own drive reached as a network
# share) both got past the person-only fence and the logs fence, which
# compare against the ordinary spelling. Junctions and 8.3 short names held
# (resolve() follows them). So, before any check:
#   * the long-path form becomes the ordinary path;
#   * device paths (\\.\, \\?\GLOBALROOT, \\?\Volume{...}) are refused;
#   * this computer reached as a network share, or any hidden "$" share, is
#     refused: everything on it has an ordinary path, which the fences see.
# A share on another machine (a NAS) is still fine.

_ODD_PATH = ("you used a way of spelling a path that Hearthkin doesn't "
             "allow from a kin's file tools (a device path, a hidden "
             "share, or this computer reached as a network share). Use "
             "the ordinary path instead, like C:\\Users\\...")


def _this_computer_names():
    names = {"localhost", "127.0.0.1", "::1", "[::1]", "0:0:0:0:0:0:0:1", "."}
    try:
        import socket
        import platform
        for n in (socket.gethostname(), socket.getfqdn(), platform.node()):
            if n:
                names.add(n.lower())
        try:
            names.update(socket.gethostbyname_ex(socket.gethostname())[2])
        except OSError:
            pass
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None):
                names.add(str(info[4][0]).lower())
        except OSError:
            pass
    except Exception:
        pass
    return names


def _plain_path(path_str):
    """(ordinary path string, None) or (None, refusal) for a path written in
    one of the other spellings above."""
    s = str(path_str or "")
    low = s.replace("/", "\\").lower()
    if (low.startswith("\\\\.\\") or low.startswith("\\\\?\\globalroot")
            or low.startswith("\\\\?\\volume{")):
        return None, FenceRefusal(_ODD_PATH)
    if low.startswith("\\\\?\\unc\\"):
        s = "\\\\" + s[8:]
        low = "\\\\" + low[8:]
    elif low.startswith("\\\\?\\"):
        s = s[4:]
        low = low[4:]
    if low.startswith("\\\\") and not low.startswith("\\\\\\"):
        parts = [x for x in low[2:].split("\\") if x]
        host = parts[0] if parts else ""
        share = parts[1] if len(parts) > 1 else ""
        if (host in _this_computer_names() or host.startswith("127.")
                or share.endswith("$")):
            return None, FenceRefusal(_ODD_PATH)
    return s, None


def _resolved_is_odd(p):
    """A path that only RESOLVES to one of those spellings (a drive mapped to
    this computer's own share, say)."""
    try:
        _s, err = _plain_path(str(Path(p).resolve()))
        return err
    except Exception:
        return None


def path_within_kin(path, agent_name, for_write=False, confine=True):
    """True iff `path` resolves inside the kin's own directory, or inside one
    of the places its person opened to it (tools/_places.py; read-only places
    count only when not writing).

    Used to RE-ASSERT containment after fuzzy path-healing on a confined
    (remote) surface: `_fuzzy_walk` only descends into on-disk entries so it
    can't traverse `..`, but a symlink already inside the kin dir could point
    out. `.resolve()` follows symlinks, so this catches that residual case
    (audit J1). Returns False on any error or missing agent_name.
    `confine` is the surface's fence value: UNATTENDED leaves out the places
    open only while talking."""
    if not agent_name:
        return False
    try:
        if _person_only_refusal(path):
            return False
        kin_root = kin_dir(agent_name).resolve()
        rp = Path(path).resolve()
        try:
            rp.relative_to(kin_root)
            return True
        except ValueError:
            pass
        ok, _err = _place_check(rp, agent_name, for_write,
                                confine == UNATTENDED)
        return ok
    except Exception:
        return False


def resolve_kin_path(path_str, agent_name, confine=False, for_write=False):
    """See _resolve_kin_path. A refusal by one of the person's fences is
    also told to the person (logbook) and ends with a cue for the kin to
    tell them, if it needs what it was refused."""
    p, err = _resolve_kin_path(path_str, agent_name, confine=confine,
                               for_write=for_write)
    if err and isinstance(err, FenceRefusal):
        try:
            import logbook
            logbook.refused(agent_name, path_str, for_write)
        except Exception:
            pass
        err = (str(err) + " If you need this, tell your person what you were "
               "trying to do; they can open it for you, and this was "
               "noted in the logbook.")
    return p, err


def _resolve_kin_path(path_str, agent_name, confine=False, for_write=False):
    """Resolve a model-provided path according to hearthkin's kin-scoping
    convention: relative paths land inside the kin's own directory and
    are not allowed to traverse out of it; absolute paths are honored
    as-is so the model can deliberately reach outside its folder when
    that's what it actually wants.

    `confine=True` REVOKES the absolute-path escape hatch, except for the
    places the person opened to this kin (tools/_places.py: the kin inbox
    and the house folder to begin with, and whatever else is on its list).
    This is set by REMOTE surfaces (Telegram, Discord) and by wake-ups and
    heartbeats, so a remotely-driven or prompt-injected kin can't read or
    overwrite arbitrary host files -- the absolute opt-out is only safe for
    the trusted local operator at the desktop (2026-07 security audit D1).
    `for_write=True` (write tools) also refuses a read-only place.

    The person-only folder is refused whatever `confine` says.

    The kin directory is `~/.hearthkin/kin/<agent_name>/`. Without
    this scoping, the Python process's cwd (whatever the user ran the
    app from -- typically the repo folder) would silently become the
    base for every relative path the model produces, leading to "write
    test.md" landing next to the app's own source files rather than in
    the kin's own folder where the model intended.

    Returns `(Path, None)` on success or `(None, error_message)` on
    failure. The caller is responsible for prefixing the error with
    its tool name. The error string is model-facing -- it should steer
    the next attempt.

    If `agent_name` is empty (which would be a framework bug, since the
    context-binding in tools/__init__.py injects it) the function falls
    back to a cwd-relative resolution rather than raising, so a tool
    invoked from a non-kin path (e.g. a future cron job) still works.
    """
    if not path_str:
        return None, "path was empty."
    # Models routinely wrap a path in stray whitespace ("  soul.md ") or
    # carry a trailing newline in from copied text. Leading whitespace also
    # makes an absolute path read as relative (" C:\\x" isn't is_absolute()),
    # silently misrouting it inside the kin dir. Strip it -- a path component
    # that's genuinely meant to start/end with a space is essentially never
    # real, and Windows strips trailing spaces from names anyway.
    path_str = path_str.strip()
    if not path_str:
        return None, "path was empty."
    path_str, odd = _plain_path(path_str)
    if odd:
        return None, odd
    p = Path(path_str).expanduser()
    if p.is_absolute():
        err = (_resolved_is_odd(p) or _person_only_refusal(p)
               or _hearthkin_write_refusal(p, for_write))
        if err:
            return None, err
        if confine:
            ok, perr = _place_check(p, agent_name, for_write,
                                    confine == UNATTENDED)
            if ok:
                return p.resolve(), None
            if perr:
                return None, perr
            from ._places import describe
            return None, FenceRefusal(
                "absolute paths aren't allowed here, except the places your "
                "person opened to you: on Telegram, Discord, wake-ups and "
                "heartbeats your file tools stay inside your own kin folder "
                f"and those places. Your places: "
                f"{describe(agent_name, confine == UNATTENDED)}. "
                "Use a relative path like 'memory.md' or 'notes/today.md', or "
                "a full path inside one of your places. "
                "If you need to reach further from here, "
                "your person can add a place for you in Kin settings, Tools "
                "tab, \"Places this kin can reach\", or turn on \"Let remote "
                "(Telegram/Discord) file tools reach outside the kin folder\" "
                "(or the wake-up and heartbeat ones) under Tool behaviour "
                "settings. (The desktop chat is restricted only if your "
                "person switched that on.)"
            )
        return p, None
    if not agent_name:
        if confine:
            return None, "path could not be confined to a kin directory."
        return p.resolve(), None
    kin_root = kin_dir(agent_name).resolve()
    if not kin_root.exists():
        return None, f"no kin directory for {agent_name!r}."
    target = (kin_root / p).resolve()
    err = (_person_only_refusal(target)
           or _hearthkin_write_refusal(target, for_write))
    if err:
        return None, err
    try:
        target.relative_to(kin_root)
    except ValueError:
        ok, perr = _place_check(target, agent_name, for_write,   # "../inbox.md"
                                confine == UNATTENDED)
        if ok:
            return target, None
        if perr:
            return None, perr
        return None, (
            f"{path_str!r} resolves outside your kin directory. Use a "
            f"path inside your folder, or pass an absolute path "
            f"(e.g. C:\\Users\\... on Windows, or ~/... on POSIX) "
            f"if you really mean somewhere else."
        )
    return target, None


_WS_RE = re.compile(r"\s+")


def _norm_name(name):
    """Normalize a path component for fuzzy comparison: drop ALL whitespace
    and casefold. Catches the common small-model path fumbles — a phantom
    space after an opening paren (`notes ( drafts, misc)` vs the real
    `notes (drafts, misc)`), a doubled internal space, a stray case
    difference — without being so loose that it collapses genuinely
    different names together."""
    return _WS_RE.sub("", name).casefold()


def _fuzzy_walk(p, heal_final):
    """Walk `p` component-by-component from its (existing) anchor. When a
    literal component isn't on disk, fuzzy-match it (whitespace- and
    case-insensitively, via `_norm_name`) against the real directory
    listing. A component is substituted only when EXACTLY ONE on-disk entry
    matches its normalized form — zero matches or several candidates both
    mean "don't guess," and the walk bails.

    `heal_final=True` (reads/edits): the final component is fuzzy-matched
    like every other, so success means the whole path now points at a real
    file or directory.

    `heal_final=False` (writes): the final component — the filename the
    model wants to create — is kept verbatim; only the parent directory
    chain is healed. This is deliberate: writes create new files, so we
    must never silently redirect a new-file write onto some pre-existing
    file with a similar name.

    Returns `(Path, healed_bool)`. `healed_bool` is True iff at least one
    component was substituted. When nothing could be healed the returned
    Path is the input unchanged and the caller keeps its normal
    missing-file handling — always gate on `healed_bool`."""
    parts = p.parts
    if not parts:
        return p, False
    cur = Path(parts[0])
    if not cur.exists():
        return p, False  # anchor / drive itself is missing — nothing to do
    comps = parts[1:]
    last = len(comps) - 1
    healed = False
    for i, comp in enumerate(comps):
        candidate = cur / comp
        if candidate.exists():
            cur = candidate
            continue
        if i == last and not heal_final:
            cur = candidate  # keep the intended filename verbatim
            break
        target = _norm_name(comp)
        if not target:
            return p, False
        try:
            entries = list(os.scandir(cur))
        except OSError:
            return p, False
        matches = [e.name for e in entries if _norm_name(e.name) == target]
        if len(matches) != 1:
            return p, False  # zero or ambiguous — refuse to guess
        cur = cur / matches[0]
        healed = True
    return cur, healed


def find_existing_path(p):
    """For reads/edits: given a Path that isn't there as typed, try to
    locate the existing file the model probably meant by fuzzy-matching each
    path component against disk (see `_fuzzy_walk`). Returns the healed Path
    when a unique fuzzy match was found and it exists, else None so the
    caller keeps its normal "no file" error."""
    p = Path(p)
    if p.exists():
        return p
    healed_path, healed = _fuzzy_walk(p, heal_final=True)
    if healed and healed_path.exists():
        return healed_path
    return None


def heal_parent_dirs(p):
    """For writes: given a Path whose parent directory doesn't exist as
    typed, try to correct just the directory chain (keeping the intended
    filename) by fuzzy-matching the parent components against disk. Returns
    the healed Path — parent corrected, same filename — when a unique fuzzy
    match landed on an existing directory, else None.

    The filename itself is never fuzzed: without this, a write to
    `.../notes ( drafts, misc)/new.txt` would have `atomic_write_text`
    silently create a mis-spelled sibling `notes ( drafts, misc)` folder
    next to the real `notes (drafts, misc)`. Healing the parent redirects
    the write into the folder the model actually meant."""
    p = Path(p)
    if p.parent.exists():
        return None
    healed_path, healed = _fuzzy_walk(p, heal_final=False)
    if healed and healed_path.parent.exists():
        return healed_path
    return None


# ─── Identity files: soul.md and memory.md ────────────────────────── #

# The two files the app LOADS as a kin's identity: `load_soul()` reads
# <kin>/soul.md and the memory index is <kin>/memory.md. Nothing else is
# the soul, whatever it is named or wherever it sits.
IDENTITY_NAMES = ("soul.md", "memory.md")


def is_canonical_identity_file(p, agent_name):
    """True when `p` IS the soul / memory index the app actually loads.

    Compared against the kin's own root, not by name: a file called
    soul.md somewhere else is a different file and this must say so.
    """
    if not agent_name:
        return False
    try:
        return (Path(p).resolve().parent == kin_dir(agent_name).resolve()
                and Path(p).name.lower() in IDENTITY_NAMES)
    except Exception:
        return False


def identity_misplacement_note(p, agent_name):
    """A warning for a write to something NAMED like an identity file that
    isn't one, or "" when there is nothing to warn about.

    This exists because of a real, months-long failure that produced no
    error at any point. A kin wrote to `memory/soul.md` — a legal path
    inside its own folder — believing it was editing its soul. Every write
    succeeded and said so. The app loads `<kin>/soul.md`, one folder up, so
    none of it was ever loaded, and nothing anywhere said the two were
    different files.

    A success message that is true but misleading is worse than an error.
    """
    try:
        if Path(p).name.lower() not in IDENTITY_NAMES:
            return ""
        if is_canonical_identity_file(p, agent_name):
            return ""
        real = kin_dir(agent_name) / Path(p).name.lower()
    except Exception:
        return ""
    return (f"  NOTE: this is not the {Path(p).name} the app loads — that is "
            f"{real}. Nothing written here reaches your prompt.")


def backup_identity_file(p, agent_name):
    """Copy the soul / memory index aside before it is overwritten.

    `write_file` replaces a file whole, so one call can end a kin's
    identity with no error and no undo. The app already does exactly this
    for its own prompt templates (`_backup_prompt_file`); the kin's own
    identity had nothing. Copies to `<kin>/backups/<name>.<ts>.bak`.

    Best-effort by design: a backup failure must never block the write, or
    a full disk would stop a kin editing itself. Returns a short note for
    the tool result, or "" when nothing was backed up.
    """
    if not is_canonical_identity_file(p, agent_name):
        return ""
    src = Path(p)
    if not src.exists():
        return ""
    try:
        import shutil
        import time
        bdir = kin_dir(agent_name) / "backups"
        bdir.mkdir(parents=True, exist_ok=True)
        # Second resolution is not enough on its own: a kin correcting
        # itself twice in the same second would have the second backup land
        # on the first, and the version worth keeping is the OLDEST one --
        # the state before any of it started.
        #
        # The counter is ALWAYS present and zero-padded so the folder sorts
        # chronologically by name. An unsuffixed first file plus "-2", "-3"
        # sorts the original LAST ('-' < '.'), which is precisely backwards
        # for someone scanning the folder in a hurry.
        stamp = time.strftime("%Y%m%d_%H%M%S")
        n = 1
        dest = bdir / f"{src.name}.{stamp}-{n:02d}.bak"
        while dest.exists():
            n += 1
            dest = bdir / f"{src.name}.{stamp}-{n:02d}.bak"
        shutil.copy2(str(src), str(dest))
        return f"  (previous {src.name} saved to backups/{dest.name})"
    except Exception:
        return ""


# ─── Any other file: a short rolling backup before it is replaced ─── #

# How many earlier copies of one file to keep. Enough to undo a bad morning
# (a scheduled run that clobbered something, then a second run on top of it),
# small enough that a file a kin rewrites every hour doesn't fill the disk.
# The number is the person's: app_limits "limit_file_backups" (0 = all).


def _backup_label(src, agent_name):
    """A flat, readable name for `src` inside backups/files/.

    A file in the kin's own folder keeps its path, with the folder breaks
    turned into "__" (`memory/plurality-journal.md` becomes
    `memory__plurality-journal.md`), so a person looking in the folder can
    tell what each backup is without opening it. A file outside the kin's
    folder gets its own name plus a short tag from its folder, so two
    different `notes.md` files elsewhere never share backups."""
    src = Path(src)
    try:
        rel = src.resolve().relative_to(kin_dir(agent_name).resolve())
        return "__".join(rel.parts)
    except Exception:
        import hashlib
        tag = hashlib.sha1(
            os.path.normcase(str(src.resolve().parent)).encode("utf-8")
        ).hexdigest()[:8]
        return f"outside-{tag}__{src.name}"


def backup_file_before_change(p, agent_name, keep=None):
    """Copy `p` aside before a tool replaces or shrinks it.

    The soul and memory index already had this (`backup_identity_file`).
    Every other file had nothing -- and the file that was actually lost was
    an ordinary one, a journal in the kin's memory folder. Copies go to
    `<kin>/backups/files/<label>.<ts>-NN.bak`; only the newest `keep` per
    file are kept. The `.bak` ending keeps them out of memory search and
    recall, which read only .md and .txt.

    Best-effort, like the identity backup: a failed backup never blocks the
    change. Returns a short note for the tool result, or "" when nothing was
    copied (no kin, no file, an empty file, or an identity file -- those
    have their own backup above)."""
    if not agent_name:
        return ""
    if keep is None:
        import app_limits
        keep = app_limits.limit("limit_file_backups")
    src = Path(p)
    try:
        if not src.is_file() or src.stat().st_size == 0:
            return ""
    except OSError:
        return ""
    if is_canonical_identity_file(src, agent_name):
        return ""
    try:
        import shutil
        import time
        bdir = kin_dir(agent_name) / "backups" / "files"
        bdir.mkdir(parents=True, exist_ok=True)
        label = _backup_label(src, agent_name)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        # Count on from the HIGHEST counter used this second, not the first
        # free one: pruning deletes the low numbers, and reusing "-01" would
        # make the newest copy sort as the oldest and be pruned at once.
        prefix = f"{label}.{stamp}-"
        used = [int(q.name[len(prefix):-4]) for q in bdir.iterdir()
                if q.name.startswith(prefix) and q.name.endswith(".bak")
                and q.name[len(prefix):-4].isdigit()]
        n = max(used, default=0) + 1
        dest = bdir / f"{prefix}{n:02d}.bak"
        shutil.copy2(str(src), str(dest))
        # Prune: names sort oldest-first (zero-padded stamp and counter).
        mine = sorted(q for q in bdir.iterdir()
                      if q.name.startswith(label + ".") and q.suffix == ".bak"
                      and q.name[len(label) + 1:len(label) + 2].isdigit())
        for old in mine[:-keep] if keep > 0 else []:
            try:
                old.unlink()
            except OSError:
                pass
        return f"  (previous version saved to backups/files/{dest.name})"
    except Exception:
        return ""
