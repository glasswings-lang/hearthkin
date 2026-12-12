# SPDX-License-Identifier: CC0-1.0

"""Write text to a file atomically, creating it if missing."""

from ._documents import (DOCUMENT_EXTS, WRITABLE_EXTS, DocumentError,
                         build_document, describe, is_document, kind_of)
from ._io import (atomic_write_bytes, atomic_write_text, backup_file_before_change,
                  backup_identity_file, heal_parent_dirs,
                  identity_misplacement_note, path_within_kin,
                  resolve_kin_path)
from ._read_ledger import overwrite_refusal


def write_file(path: str, content: str, agent_name: str = "",
               confine_paths: bool = False, read_ledger=None) -> str:
    """Write `content` to the file at `path`. Creates the file (and any
    missing parent directories) if it doesn't exist. Overwrites the file
    completely if it does — there is no "append" mode here; use `note`
    for timestamped appends, or `edit_file` for surgical changes.

    Paths: a relative path like `notes.md` or `drafts/poem.txt` lands
    inside your own kin directory (`~/.hearthkin/kin/<your name>/`).
    Absolute paths (`C:\\Users\\...` on Windows, `/home/...` or `~/...`
    on POSIX) go wherever they point. You cannot traverse out of your
    folder with `..` in a relative path — use an absolute path if that's
    really what you want.

    Replacing a file that already has something in it: you must have read
    ALL of it with read_file earlier in this same turn, and it must not have
    changed since. Otherwise the call is refused and nothing is changed --
    a whole-file write over a file you haven't seen erases whatever you
    didn't know was there. Creating a new file, or writing a file you
    already wrote this turn, needs no read. The previous version of any
    file you replace is kept in your backups folder.

    Documents: a path ending in .docx (Word), .odt (LibreOffice), .rtf,
    .epub (a book), .pptx (slides) or .xlsx (a spreadsheet) makes a real
    document of that kind from what you write. Write it the way you write
    notes, and every line becomes its own paragraph, so a poem keeps its
    line breaks and blank lines:
      - "# Title", "## Smaller heading" (up to ######) make real headings
        a screen reader can jump between.
      - "- item" makes a bulleted list, "1. item" a numbered one.
      - **bold** and *italics* work inside a line.
      - .pptx: each "# " heading starts a new slide; the lines under it
        are that slide's points.
      - .epub: each "# " heading starts a new chapter.
      - .xlsx: write rows as CSV ("Name,Amount" then "Rent,359"); a line
        "# Sheet: Name" starts another sheet. Numbers become real
        numbers; quote a cell that has a comma in it.
    An existing document can't be replaced whole: it may hold formatting,
    pictures or tables you never saw as words. Change parts of it with
    edit_file, or write to a new name. PDF and old .doc/.xls/.ppt can't be
    written; make a .docx or .epub instead.

    The write is atomic: it goes to a temp file first, then renames over
    the destination. If anything fails partway through, the original
    file is unchanged. Returns a confirmation including the byte count
    so you can verify what actually landed.
    """
    if not isinstance(content, str):
        return "write_file: content must be a string."
    p, err = resolve_kin_path(path, agent_name, confine=confine_paths,
                              for_write=True)
    if err:
        return f"write_file: {err}"
    # Forgiving fallback for the PARENT directory only. If the target folder
    # doesn't exist as typed but a whitespace/case-fuzzy sibling does (the
    # `notes ( drafts, misc)` vs `notes (drafts, misc)` fumble), redirect
    # the write into the real folder — otherwise atomic_write_text would
    # silently create a mis-spelled duplicate directory next to it. The
    # filename itself is never fuzzed: a new-file write must not be
    # redirected onto some pre-existing file with a similar name.
    path_heal_note = ""
    if not p.parent.exists():
        healed = heal_parent_dirs(p)
        if healed is not None:
            # Re-assert containment after healing on a confined surface
            # (audit J1) — a healed parent must not point outside the kin dir.
            if confine_paths and not path_within_kin(healed, agent_name, for_write=True, confine=confine_paths):
                return "write_file: that path resolves outside your kin folder."
            p = healed
            path_heal_note = (
                f" (into existing folder {p.parent}, matched "
                f"ignoring whitespace/case)"
            )
    # Refuse to "overwrite" a directory with a file. The atomic-write helper
    # would rename a temp file over the destination, which on Windows fails
    # with a cryptic WinError 5 ("Access is denied") when the destination is
    # a directory. Catch it up-front with a message that steers the model
    # toward a real file path (typical mistake: passing the kin's folder
    # instead of a filename inside it).
    if p.exists() and p.is_dir():
        return (f"write_file: {p} is a directory, not a file. "
                f"Pass a file path that includes a filename, "
                f"e.g. {p / 'note.md'}.")
    # Documents (4 Dec 2026). A name this tool can't make a real document
    # of is refused rather than filled with plain text under that name:
    # "letter.docx" used to be a text file Word called damaged.
    ext = p.suffix.lower()
    as_document = ext in WRITABLE_EXTS
    if ext in DOCUMENT_EXTS and not as_document:
        return (f"write_file: Hearthkin can't make a {ext} file. Write a .docx "
                f"(Word) or .epub (a book) or .rtf instead -- each opens in "
                f"the usual programs. Nothing was written.")
    # An existing document is never replaced whole by a kin: reading one
    # shows its words, never all of it (formatting, pictures, tables), so
    # there is no "read it all first" that would make this safe. A document
    # the kin wrote itself this turn can be written again.
    if read_ledger is not None and p.is_file():
        try:
            existing_kind = kind_of(p.read_bytes(), p.name)
        except OSError:
            existing_kind = "text"
        mine = read_ledger.entry(p)
        if (is_document(existing_kind) and existing_kind != "html"
                and not (mine and mine["whole"]
                         and not read_ledger.changed_since_seen(p))):
            return (f"write_file: refused -- {p.name} is a "
                    f"{describe(existing_kind)} that's already there, and "
                    f"replacing it whole would lose anything in it that isn't "
                    f"words (formatting, pictures, tables). Change parts of it "
                    f"with edit_file, or write your version to a new file "
                    f"name. Nothing was changed.")
    # Refuse to replace what the kin hasn't seen. See tools/_read_ledger.py
    # for the incident this exists for. `read_ledger` is None outside a kin's
    # turn (scripts, tests, the app), which leaves those callers unguarded.
    refusal = overwrite_refusal(read_ledger, p)
    if refusal:
        return refusal
    # Shared places (the inbox, the house folder): marked when this turn read
    # the web, like letters between kin. tools/_places.py.
    from ._places import web_mark
    mark = web_mark(agent_name, read_ledger, p)
    if mark:
        content = mark + content
    # This tool replaces a file whole, so one call can end a kin's identity
    # with no error and no undo. Copy the soul / memory index aside first --
    # and any other file too, into a short rolling backup.
    import logbook
    _refused = logbook.tools_file_refusal(p, agent_name) if agent_name else None
    if not _refused and agent_name:
        _refused = logbook.config_text_refusal(p, agent_name, content)
    if _refused:
        return f"write_file: {_refused} Nothing was written."
    _existed = p.is_file()
    _own = logbook.own_settings_kind(p, agent_name) if agent_name else None
    _before = logbook.snapshot(p) if _own else None
    backup_note = (backup_identity_file(p, agent_name)
                   or backup_file_before_change(p, agent_name))
    if as_document:
        try:
            data = build_document(p, content)
            atomic_write_bytes(p, data)
        except DocumentError as e:
            return f"write_file: {e} Nothing was written."
        except Exception as e:
            return f"write_file: could not write {p}: {e}"
        if read_ledger is not None:
            read_ledger.record_write(p, whole=True)
        if _existed and agent_name:
            logbook.file_replaced(agent_name, p, bool(backup_note))
        return (f"write_file: made a {describe(ext.lstrip('.'))} "
                f"({len(data):,} bytes) at {p}{path_heal_note}{backup_note}")
    try:
        atomic_write_text(p, content)
    except Exception as e:
        return f"write_file: could not write {p}: {e}"
    if read_ledger is not None:
        read_ledger.record_write(p, whole=True)
    _note = ""
    if _own:
        _note = logbook.after_own_settings_write(agent_name, _own, _before, p) or ""
    elif _existed and agent_name:
        logbook.file_replaced(agent_name, p, bool(backup_note))
    return (f"write_file: wrote {len(content.encode('utf-8'))} bytes to "
            f"{p}{path_heal_note}{backup_note}"
            f"{identity_misplacement_note(p, agent_name)}{_note}")
