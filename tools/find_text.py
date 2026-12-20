# SPDX-License-Identifier: CC0-1.0

"""Find a word or phrase in a file, or in every text file in a folder.

The find function every word processor has (1 Dec 2026). Until this, a kin
handed a file could read it but not search it: memory_search only covers the
kin's own notes and conversations, so finding a phrase in anything else meant
reading the whole file or turning on exec, which searches far wider than
asked and comes back with noise. This reaches exactly what read_file reaches,
through the same path rules and the same fence on remote surfaces and
wake-ups, and only ever reads.
"""

import json
import os
import re

from ._documents import DOCUMENT_EXTS, DocumentError, extract_text, kind_of
from ._io import (find_existing_path, path_within_kin, resolve_kin_path,
                  robust_decode)
from ._places import WEB_MARK_WORDS, exec_reminder, is_person_only
from . import _conversation_view as _conv

# What a folder search opens. Anything else (pictures, sound, programs) is
# skipped, because a byte match inside it means nothing to a reader.
#
# The same list of text kinds a shared or uploaded file is read as
# (reading_bridge.TEXT_ATTACHMENT_EXTS), plus documents, which are searched
# by their words (4 Dec 2026). Before, search knew fewer text kinds than
# reading did, and skipped every document but Word's.
_TEXT_EXTS = {".md", ".txt", ".jsonl", ".json", ".csv", ".log", ".py",
              ".html", ".htm", ".xml", ".yaml", ".yml", ".ini", ".cfg",
              ".toml", ".js", ".css", ".srt", ".vtt", ".rtf", ".tsv",
              ".markdown", ".rst", ".conf", ".pyw", ".ts", ".sh", ".bat",
              ".ps1", ".sql", ".c", ".h", ".cpp", ".rs", ".go", ".java",
              ".rb", ".lua", ".jsx", ".tsx", ".xhtml"}
_TEXT_EXTS |= set(DOCUMENT_EXTS)

_DEFAULT_RESULTS = 30
_MAX_RESULTS = 200
_MAX_FILES = 3000          # files opened in one folder search
_MAX_FILE_BYTES = 50 * 1024 * 1024
_SNIPPET = 240             # characters shown around each match


def _snippet(text, start, end):
    half = max(0, (_SNIPPET - (end - start)) // 2)
    a = max(0, start - half)
    b = min(len(text), end + half)
    piece = text[a:b].replace("\r", " ").replace("\n", " ")
    return ("..." if a > 0 else "") + piece + ("..." if b < len(text) else "")


def _read_text(p):
    """A file's words: a document's (by what's inside it, so a braille notetaker's
    RTF named ".doc" is found), or a text file as it is."""
    data = p.read_bytes()
    if kind_of(data, p.name) in ("text", "html"):
        return robust_decode(data)
    return extract_text(data, p.name)[1]


# Plain text read a line at a time, however big. The size limit is for
# documents, whose words have to be pulled out of the whole file at once.
# 19 Dec 2026: a kin's conversation.jsonl reached 55 MB after an import, went
# over the old limit, and every search of it came back "not found" (with "1
# file was too big" on a second line) while the kin was trying to check its
# own record before quoting it.
_STREAMED_EXTS = {".jsonl", ".txt", ".log", ".csv", ".md"}


def _lines_of(p):
    """The file's lines. Big plain-text files are streamed rather than read
    whole; everything else is read as before. Raises what _read_text raises."""
    if (p.suffix.lower() in _STREAMED_EXTS
            and p.stat().st_size > _MAX_FILE_BYTES):
        def stream():
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    yield line.rstrip("\r\n")
        return stream()
    if p.stat().st_size > _MAX_FILE_BYTES:
        raise OSError("too big to read whole")
    return _read_text(p).splitlines()


def find_text(
    text: str,
    path: str = ".",
    whole_word: bool = False,
    match_case: bool = False,
    max_results: int = 0,
    agent_name: str = "",
    confine_paths: bool = False,
) -> str:
    """Find a word or phrase in a file, or in every text file in a folder, the way Find works in a word processor. Use this instead of reading a whole big file to look for something, and instead of a shell command.

    - `text`: the word or phrase to find, exactly as written (not a
      pattern; punctuation is matched as itself).
    - `path`: a file or a folder. Same rules as read_file: a relative
      path is inside your own kin folder, an absolute path goes where
      it points. "." (the default) searches your whole kin folder.
      A folder is searched with everything inside it: text files (notes,
      .txt, .jsonl and the like) and documents, by their words (Word,
      Excel, PowerPoint, LibreOffice, EPUB, RTF, PDF). Pictures and sound
      are skipped.
    - `whole_word`: True finds "age" but not "message" or "page".
    - `match_case`: True makes "Rose" and "rose" different. Off by
      default.
    - `max_results`: how many lines with a match to show (default 30,
      at most 200). A line that matches more than once is shown once,
      with how many times.

    Each match comes back as `file:line: the text around it`. In a
    conversation file (`.jsonl`) it also says who said it and when, and
    in a notes or letters file (`.md`) the heading it sits under (in
    letters between kin, that's who wrote it and when), so you can tell
    your own words from someone else's. In a conversation file the
    newest matches come first, so recent talk isn't hidden behind old.
    To see more around
    a match, read_file with `start_line` a few lines before it. The end
    says how many matches there were in all, so nothing is silently cut.

    This only reads; it never changes a file. To replace what you
    found, use edit_file.
    """
    if not text:
        return "find_text: give the word or phrase to find."
    p, err = resolve_kin_path(path or ".", agent_name, confine=confine_paths)
    if err:
        return f"find_text: {err}"
    heal_note = ""
    if not p.exists():
        healed = find_existing_path(p)
        if healed is None:
            return f"find_text: nothing at {p}"
        if confine_paths and not path_within_kin(healed, agent_name, confine=confine_paths):
            return "find_text: that path resolves outside your kin folder."
        p = healed
        heal_note = (f"\n[find_text: the path you gave didn't exist exactly; "
                     f"searched {p} instead. Use that exact path next time.]")

    try:
        cap = int(max_results) if max_results else _DEFAULT_RESULTS
    except (TypeError, ValueError):
        cap = _DEFAULT_RESULTS
    cap = max(1, min(cap, _MAX_RESULTS))

    body = re.escape(text)
    if whole_word:
        body = r"(?<!\w)" + body + r"(?!\w)"
    pat = re.compile(body, 0 if match_case else re.IGNORECASE)

    # Which files.
    skipped_files = 0
    if p.is_file():
        files = [p]
        base = p.parent
    elif p.is_dir():
        base = p
        files = []
        for root, dirs, names in os.walk(p):
            dirs.sort(key=str.casefold)
            for n in sorted(names, key=str.casefold):
                f = type(p)(root) / n
                if f.suffix.lower() not in _TEXT_EXTS:
                    continue
                if len(files) >= _MAX_FILES:
                    skipped_files += 1
                    continue
                files.append(f)
    else:
        return f"find_text: {p} is not a file or a folder."

    shown, total, files_hit, lines_hit = [], 0, 0, 0
    unreadable = 0
    unread_names = []
    marked_hit = False
    newest_first = []
    _labellers = {}
    for f in files:
        # On a fenced surface, a link inside the folder must not lead out;
        # and the person-only folder is never read, on any surface.
        if confine_paths and not path_within_kin(f.resolve(), agent_name, confine=confine_paths):
            continue
        if is_person_only(f):
            continue
        try:
            lines = _lines_of(f)
        except (OSError, DocumentError) as e:
            unreadable += 1
            unread_names.append(
                f"{f.name} ({'too big to search' if 'too big' in str(e) else 'could not be opened'})")
            continue
        try:
            rel = f.relative_to(base).as_posix() if f != p else f.name
        except ValueError:
            rel = str(f)
        is_conv = f.suffix.lower() == ".jsonl"
        if is_conv and f not in _labellers:
            _labellers[f] = _conv.Labeller(f, agent_name)
        # A document's words come back with "# " headings too, so a match in
        # one is labelled with the heading it sits under, like in notes.
        is_md = f.suffix.lower() == ".md" or f.suffix.lower() in DOCUMENT_EXTS
        hit_here = False
        heading = None
        mine = []      # (entry, carries_web_mark) for this file, in file order
        file_marked = False   # anywhere in a notes file: the mark's at its top
        for lineno, line in enumerate(lines, 1):
            if not file_marked and WEB_MARK_WORDS in line:
                file_marked = True
            label, hay = None, line
            if is_conv:
                said = _conv.match_label(line, _labellers[f])
                if said is not None:
                    label, hay = said
            elif is_md and line.startswith("#"):
                # In a letters file or a journal, who wrote it and when is
                # the heading above, not the line itself.
                heading = line.lstrip("#").strip()[:120]
            elif is_md and heading:
                label = "under: " + heading
            found = list(pat.finditer(hay))
            if not found:
                continue
            total += len(found)
            lines_hit += 1
            hit_here = True
            # One entry per line, however many times it matches there.
            m = found[0]
            who = f" ({label})" if label else ""
            more = (f" [{len(found)} times on this line]"
                    if len(found) > 1 else "")
            mine.append((f"{rel}:{lineno}{who}: "
                         + _snippet(hay, m.start(), m.end()) + more,
                         WEB_MARK_WORDS in line))
        if hit_here:
            files_hit += 1
        # A conversation is searched newest first (14 Dec 2026): with a
        # limit on what's shown, oldest first hid everything recent, and a
        # kin searching its own history concluded the recent rows weren't
        # there at all.
        if is_conv and mine:
            mine.reverse()
            newest_first.append(rel)
        room = cap - len(shown)
        took = mine[:max(0, room)]
        shown.extend(e for e, _m in took)
        # The reminder for a kin that runs commands: only when something
        # marked as written after a web read is among what it's shown. In a
        # conversation the mark is on the row itself; in a notes file it
        # sits at the top of what it marks, so the file counts.
        if took:
            if is_conv:
                if any(mk for _e, mk in took):
                    marked_hit = True
            elif file_marked:
                marked_hit = True

    where = f"{p}"
    if not total and p.is_file() and unreadable:
        # Nothing was searched at all, so say that, and only that. "Not
        # found" here read as "it isn't there", and a kin checking its own
        # record concluded its person never said it (19 Dec 2026).
        why = unread_names[0].rsplit(" (", 1)[-1].rstrip(")")
        out = (f"find_text: couldn't search {where}: {why}, so nothing in it "
               f"was looked at. This is not the same as \"not found\".")
        remind = exec_reminder(agent_name, out)
        return remind + out + heal_note
    if not total:
        out = f"find_text: \"{text}\" was not found in {where}."
        if p.is_dir():
            out += (f" ({len(files) - unreadable} text files searched"
                    + (f"; {unreadable} couldn't be searched, so it may be "
                       f"in one of those" if unreadable else "") + ".)")
    else:
        head = (f"find_text: \"{text}\" in {where}: {total} match"
                f"{'' if total == 1 else 'es'}"
                + (f" on {lines_hit} lines" if lines_hit != total else "")
                + (f" in {files_hit} file{'' if files_hit == 1 else 's'}"
                   if p.is_dir() else "") + ".")
        out = head + "\n" + "\n".join(shown)
        if lines_hit > len(shown):
            out += (f"\n\n[find_text: showing the first {len(shown)} of "
                    f"{lines_hit} lines with a match. Narrow the path, use "
                    f"whole_word, or pass a larger max_results (up to "
                    f"{_MAX_RESULTS}) to see more.]")
        if newest_first:
            out += (f"\n[find_text: in a conversation ("
                    + ", ".join(newest_first)
                    + "), matches are shown newest first.]")
    if skipped_files:
        out += (f"\n[find_text: this folder has more than {_MAX_FILES} text "
                f"files; {skipped_files} weren't searched. Search a smaller "
                f"folder.]")
    if unreadable:
        names = ", ".join(unread_names[:10]) + (
            f" and {len(unread_names) - 10} more" if len(unread_names) > 10
            else "")
        out += f"\n[find_text: not searched: {names}.]"
    remind = exec_reminder(agent_name, WEB_MARK_WORDS if marked_hit else out)
    return remind + out + heal_note
