# SPDX-License-Identifier: CC0-1.0

"""Word .docx text, kept for code that still asks for it by this name.

Every document kind is read by tools/_documents.py now (4 Dec 2026): Word,
Excel, PowerPoint, LibreOffice, EPUB, RTF and PDF, recognised by what's inside
the file rather than its name. This module only forwards to it.
"""

import io
import zipfile
from pathlib import Path

from ._documents import DocumentError, _read_docx

DOCX_EXTS = frozenset((".docx",))


class DocxExtractionError(DocumentError):
    """Raised when input can't be parsed as a valid .docx. The message is
    written to be shown directly to a kin/operator, not just logged."""


def extract_docx_text(path_or_bytes):
    """Return the text of a .docx file (a path, or the file's bytes)."""
    source = (io.BytesIO(path_or_bytes)
              if isinstance(path_or_bytes, (bytes, bytearray))
              else Path(path_or_bytes))
    try:
        zf = zipfile.ZipFile(source)
    except zipfile.BadZipFile as e:
        raise DocxExtractionError(
            f"not a valid .docx (not a zip archive): {e}") from e
    except FileNotFoundError as e:
        raise DocxExtractionError(f"file not found: {e}") from e
    with zf:
        if "word/document.xml" not in zf.namelist():
            raise DocxExtractionError(
                "not a valid .docx (missing word/document.xml — this may "
                "be a legacy .doc file renamed with a .docx extension, or "
                "a different zip-based format entirely)")
        try:
            return _read_docx(zf)
        except DocumentError as e:
            raise DocxExtractionError(str(e)) from e
