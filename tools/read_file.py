# SPDX-License-Identifier: CC0-1.0

"""Read a text file from disk and return its contents."""

from ._documents import DocumentError, describe, extract_text, kind_of
from ._io import (find_existing_path, path_within_kin, resolve_kin_path,
                  robust_decode)


# Hard cap so a single whole-file read can't blow the context window. The
# 64K limit is generous (~16K tokens) but bounded — bigger files get
# truncated with an explicit marker so the model knows there's more.
# This cap only applies to whole-file reads; when the kin passes
# start_line / line_count they're being explicit about what they want
# and we don't second-guess them.
_MAX_BYTES = 65536


def _room(read_ledger, agent_name, text, heal_note):
    """How many characters of the file fit in one answer, or None for no
    limit: the kin's "Tool result cap" less the notes around the text."""
    cap = int(getattr(read_ledger, "result_cap", 0) or 0)
    if cap <= 0:
        return None
    from ._places import exec_reminder
    return max(200, cap - 400 - len(heal_note)
               - len(exec_reminder(agent_name, text)))


def _fit(lines, start, end, room, max_bytes=None):
    """The furthest line (exclusive) such that lines[start:that] fits, always
    whole lines. `start` itself when even the first one doesn't fit."""
    chars = size = 0
    for i in range(start, end):
        chars += len(lines[i])
        if max_bytes is not None:
            size += len(lines[i].encode("utf-8"))
        if (room is not None and chars > room) or (
                max_bytes is not None and size > max_bytes):
            return i
    return end


def _sliced_result(text, total_bytes, start_line, line_count,
                    on_disk_note, heal_note, room=None):
    """Shared tail of read_file: `text` as the lines asked for, as many as fit
    in one answer, with a footer that says how to go on. Returns (result,
    first, last, total); first is 0 when no whole line was shown.
    `on_disk_note` names what `total_bytes` measures: the file's own bytes for
    a plain text file, or the EXTRACTED text's for a .docx, since those are
    nowhere near the same number and the footer would mislead otherwise.

    Pages end on a whole line, and fit the kin's own answer limit, since
    22 Dec 2026. Before, the limit cut the page afterwards, taking the footer
    with it, and the kin wasn't told there was more or how to ask."""
    lines = text.splitlines(keepends=True)
    total = len(lines)
    line_mode = start_line > 0 or line_count > 0
    start = max(0, (start_line or 1) - 1)
    if line_mode and start >= total:
        return ((
            f"read_file: start_line={start_line} is past the end of "
            f"this file ({total:,} lines total, ~{total_bytes:,} "
            f"{on_disk_note})." + heal_note), 0, 0, total)
    want = total if line_count <= 0 else min(total, start + int(line_count))
    end = _fit(lines, start, want, room,
               None if line_mode else _MAX_BYTES)
    if end == start and want > start:
        # One line longer than a whole answer. Show what fits of it, and be
        # plain that it's a part.
        shown = lines[start]
        if room is not None:
            shown = shown[:room]
        if not line_mode:
            shown = shown.encode("utf-8")[:_MAX_BYTES].decode("utf-8", "ignore")
        more = (f" Read on with start_line={start + 2}." if start + 1 < total
                else "")
        return ((
            f"{shown}\n\n[read_file: only the first {len(shown):,} characters "
            f"of line {start + 1} of {total:,}; that one line is "
            f"{len(lines[start]):,} characters, more than you can be shown at "
            f"once. find_text can find words further along in it.{more}]"
            + heal_note), 0, 0, total)
    body = "".join(lines[start:end])
    if start == 0 and end >= total:
        footer = (f"\n\n[read_file: whole file ({total:,} lines, "
                  f"~{total_bytes:,} {on_disk_note}).]")
    else:
        footer = (
            f"\n\n[read_file: returned lines {start + 1}-{end} of {total:,}"
            + (" (end of file)" if end >= total else "")
            + f"; full file is ~{total_bytes:,} {on_disk_note}."
            + (f" That's all that fits at once. Read on with "
               f"start_line={end + 1}." if end < want else "") + "]")
    return body + footer + heal_note, start + 1, end, total


def _conversation_result(p, text, total_bytes, start_line, line_count,
                         agent_name, heal_note, room=None):
    from . import _conversation_view as cv
    lines = text.splitlines(keepends=True)
    total = len(lines)
    lab = cv.Labeller(p, agent_name)
    whose = ("your conversation" if lab.own
             else f"{lab.owner}'s conversation" if lab.owner
             else "this conversation")
    start = max(0, (start_line or 1) - 1)
    if start >= total:
        return (f"read_file: start_line={start_line} is past the end of "
                f"{whose} ({total:,} lines).") + heal_note
    want = total if line_count <= 0 else min(total, start + int(line_count))
    if want - start == 1 and line_count > 0:
        end = want
        body = cv.render(lines, start, end, lab, whole_single=True)
    else:
        # The lines asked for, as far as fits in one answer.
        end, parts, size, chars = start, [], 0, 0
        while end < want:
            part = cv.render(lines, end, end + 1, lab)
            if parts and (
                    (line_count <= 0
                     and size + len(part.encode("utf-8")) > _MAX_BYTES)
                    or (room is not None
                        and chars + len(part) + 2 > room - 300)):
                break
            parts.append(part)
            size += len(part.encode("utf-8")) + 2
            chars += len(part) + 2
            end += 1
        body = "\n\n".join(parts)
    more = "" if end >= total else f" Read on with start_line={end + 1}."
    footer = (
        f"\n\n[read_file: lines {start + 1}-{end} of {total:,} in {whose}"
        + (" (end of file)" if end >= total else "")
        + ", shown as who said what and when. The line numbers are the "
          "file's own, the same ones your notes from the summarizer give. "
          "A long line is cut; read it alone (line_count=1) to see all "
          "of it." + more + "]")
    return body + footer + heal_note


def _remind(kin, result):
    """The reminder for a kin that can run commands, before anything marked
    as written after a web read (tools/_places.exec_reminder)."""
    from ._places import exec_reminder
    return exec_reminder(kin, result) + result


def read_file(
    path: str,
    start_line: int = 0,
    line_count: int = 0,
    agent_name: str = "",
    confine_paths: bool = False,
    read_ledger=None,
) -> str:
    """Read the text file at `path` and return its contents. Use this
    when you need to see what's actually in a file before reasoning
    about it — don't claim a file's contents without reading them.

    Documents are read for their words: Word (.docx), Excel (.xlsx),
    PowerPoint (.pptx), LibreOffice (.odt, .ods, .odp), EPUB books, RTF,
    and PDF. Headings come back as "# ", list items as "- ", each
    spreadsheet sheet as "# Sheet: name" followed by its rows as CSV, each
    slide as "# Slide n", each PDF page as "# Page n". There's no need to
    unzip or convert anything first; pass the path straight to this tool.
    A file is recognised by what's inside it, not its name, so an RTF saved
    as ".doc" (braille notetakers do this) reads fine. What can't be read gets a
    clear reason, not garbage: an old pre-2007 Office file (a real .doc,
    .xls or .ppt), a scanned PDF with no words in it, a copy-protected
    book, a picture or a program. A long book is long: read it a part at a
    time with start_line and line_count.

    Paths: a relative path like `memory.md` or `notes/today.md` is read
    from inside your own kin directory (`~/.hearthkin/kin/<your
    name>/`). Absolute paths (`C:\\Users\\...` on Windows, `/home/...`
    or `~/...` on POSIX) read from wherever they point. You cannot use
    `..` in a relative path to escape your folder — use an absolute
    path if that's really what you want.

    A conversation file (`conversation.jsonl`) is shown as who said what
    and when, each under its own line number: the same numbers your notes
    from the summarizer give. "You" is you only in your own conversation;
    in another kin's, it's their name. A long line (a tool result, a big
    paste) is cut, saying how long it is; read it alone with
    `line_count=1` to see all of it.

    Line ranges (for big files like `conversation.jsonl`):

    - `start_line` — 1-indexed line to start reading from. Pass 0 (the
      default) to start from the beginning.
    - `line_count` — how many lines to read from `start_line`. Pass 0
      (the default) to read until end-of-file (or the byte cap, on a
      whole-file read).

    There is a limit to how much you can be shown at once. If what you
    asked for doesn't fit, you get as many whole lines as do, and the note
    at the end says which `start_line` to read on from. Pages add up: once
    you've read every line of a file this turn, it counts as read in full.
    Useful patterns:

    - First 50 lines of a file: `read_file("conversation.jsonl",
      line_count=50)`.
    - Lines 200-249: `read_file("conversation.jsonl", start_line=200,
      line_count=50)`.
    - Whole file (default): `read_file("memory.md")`. A long one comes
      a page at a time (64K bytes at most, or your own limit if smaller).

    The returned text includes a brief footer noting the file's total
    line count, the byte size on disk, and whether the slice you asked
    for hit the end of the file — so you can plan further reads
    without guessing.

    Returns a brief error message instead of raising on missing files
    or read failures, so the model gets actionable feedback.
    """
    p, err = resolve_kin_path(path, agent_name, confine=confine_paths)
    if err:
        return f"read_file: {err}"
    # Forgiving fallback: if the path isn't there exactly, the model may have
    # gotten it ALMOST right (a phantom space after a paren, a case slip).
    # find_existing_path fuzzy-matches each component against disk, but only
    # when the match is unambiguous — so we heal the common fumble without
    # ever silently reading a different file than intended.
    heal_note = ""
    if not p.exists():
        healed = find_existing_path(p)
        if healed is None:
            return f"read_file: no file at {p}"
        # On a confined surface, re-assert containment after healing — a
        # symlink inside the kin dir could otherwise redirect the healed path
        # back out (audit J1).
        if confine_paths and not path_within_kin(healed, agent_name, confine=confine_paths):
            return "read_file: that path resolves outside your kin folder."
        p = healed
        heal_note = (
            f"\n[read_file: note — the path you gave didn't exist exactly; "
            f"matched {p} (whitespace/case differences ignored). Use that "
            f"exact path next time.]"
        )
    if not p.is_file():
        return f"read_file: {p} is not a regular file."

    try:
        data = p.read_bytes()
    except Exception as e:
        return f"read_file: could not read {p}: {e}"

    # A document (Word, Excel, PowerPoint, LibreOffice, EPUB, RTF, PDF) is
    # not text: the plain-text decoder below would turn its bytes into
    # unreadable garbage that *looks* like a read rather than announcing
    # itself as one. What a file is comes from its bytes, not its name (a
    # braille notetaker saves RTF as ".doc"). Same reader as a shared or uploaded
    # file (tools/_documents.py). A picture, a program, an old pre-2007
    # Office file: a clear "no words here", not garbage.
    kind = kind_of(data, p.name)
    if kind not in ("text", "html"):
        try:
            kind, text = extract_text(data, p.name)
        except DocumentError as e:
            return f"read_file: {p.name}: {e}"
        total_bytes = len(text.encode("utf-8"))
        if read_ledger is not None:
            # What the kin saw is the document's words, not the file. It must
            # never count as having seen the file whole -- writing those words
            # back with write_file would lose everything else in it.
            read_ledger.record_read(p, whole=False)
        return _remind(agent_name, _sliced_result(
            text, total_bytes, start_line, line_count,
            f"bytes of extracted text, the words taken from this "
            f"{describe(kind)}", heal_note,
            _room(read_ledger, agent_name, text, heal_note))[0])

    total_bytes = len(data)

    # A conversation file is read as who said what and when, under the
    # file's own line numbers (tools/_conversation_view.py, 8 Dec 2026).
    if p.suffix.lower() == ".jsonl":
        text = robust_decode(data)
        from . import _conversation_view as cv
        if cv.looks_like_conversation(p, text):
            if read_ledger is not None:
                # What the kin saw is not the file as stored: it must never
                # count as having seen it whole.
                read_ledger.record_read(p, whole=False)
            return _remind(agent_name, _conversation_result(
                p, text, total_bytes, start_line, line_count, agent_name,
                heal_note, _room(read_ledger, agent_name, text, heal_note)))

    # Decoded once, whole. robust_decode handles UTF-8, cp1252 and
    # UTF-8-with-replacement.
    text = robust_decode(data)
    result, first, last, total = _sliced_result(
        text, total_bytes, start_line, line_count, "bytes", heal_note,
        _room(read_ledger, agent_name, text, heal_note))
    if read_ledger is not None:
        # Only the whole lines really shown count towards having seen it.
        read_ledger.record_read(p, whole=(total == 0),
                                lines=(first, last) if first else None,
                                total=total)
    return _remind(agent_name, result)
