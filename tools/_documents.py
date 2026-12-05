# SPDX-License-Identifier: CC0-1.0

"""Documents: reading their words, writing new ones, and changing words
inside them, for every file tool and every surface (4 Dec 2026).

Before this, only plain text and Word's .docx gave a kin real words. An EPUB
came back as binary garbage, a spreadsheet or a PDF the same, and writing
"letter.docx" made a plain text file Word called damaged. The person asked for
books, spreadsheets, slides, PDFs and their own braille notetaker writing.

What a file IS is decided by its first bytes, not its name. A braille notetaker
saves RTF and calls it ".doc" (all 89 in the person's 2013-2015 folder were),
so a name can't be trusted.

    read:  .docx .xlsx .pptx .odt .ods .odp .epub .rtf .pdf .html, and text
    write: .docx .xlsx .pptx .odt .rtf .epub
    edit:  .docx .xlsx .pptx .odt .odp .ods .epub .rtf

Everything but PDF is done with Python's own zipfile and text tools: most of
these formats are a zip of XML files, the same as .docx. PDF uses pypdf
(BSD licence, pure Python). Legacy binary Office files (pre-2007 .doc, .xls,
.ppt) are refused with a clear reason, never decoded into garbage.

The words a kin reads are written the way it writes notes: "# " for a
heading, "- " for a list item. Writing takes the same shape back, plus
**bold** and *italics*, and every line is its own paragraph, so a poem's line
breaks and the blank lines between stanzas come out as written.

Editing changes words and keeps everything else. The XML is changed as text,
only inside the runs of words that change; nothing is parsed and written back
out, so styles, pictures, tables and anything this module doesn't understand
are left exactly as they were.
"""

import csv
import html
import io
import re
import uuid
import zipfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

# ── What a file is ───────────────────────────────────────────────────────────

# Names a document can have. Used only to decide what a folder search opens
# and what an upload is worth downloading; reading itself goes by the bytes.
DOCUMENT_EXTS = frozenset((
    ".docx", ".docm", ".dotx", ".xlsx", ".xlsm", ".pptx", ".odt", ".ods",
    ".odp", ".epub", ".rtf", ".pdf", ".doc",
))
WRITABLE_EXTS = frozenset((".docx", ".xlsx", ".pptx", ".odt", ".rtf", ".epub"))
EDITABLE_KINDS = frozenset(("docx", "xlsx", "pptx", "odt", "ods", "odp",
                            "epub", "rtf"))

KIND_NAMES = {
    "docx": "Word document", "xlsx": "Excel spreadsheet",
    "pptx": "PowerPoint presentation", "odt": "LibreOffice document",
    "ods": "LibreOffice spreadsheet", "odp": "LibreOffice presentation",
    "epub": "EPUB book", "rtf": "RTF document", "pdf": "PDF",
    "html": "web page",
}


class DocumentError(Exception):
    """A document that can't be read, written or changed. The message is
    written for the kin to read, and says what to do instead."""


def _zip_kind(zf):
    names = set(zf.namelist())
    if "mimetype" in names:
        try:
            mt = zf.read("mimetype").decode("ascii", "replace").strip()
        except Exception:
            mt = ""
        if mt == "application/epub+zip":
            return "epub"
        for suffix, kind in (("opendocument.text", "odt"),
                             ("opendocument.spreadsheet", "ods"),
                             ("opendocument.presentation", "odp")):
            if mt.endswith(suffix):
                return kind
    if "word/document.xml" in names:
        return "docx"
    if "xl/workbook.xml" in names:
        return "xlsx"
    if "ppt/presentation.xml" in names:
        return "pptx"
    if "META-INF/container.xml" in names:
        return "epub"
    if "content.xml" in names:
        return "odt"
    return "zip"


def kind_of(data, name=""):
    """What `data` (the file's bytes) really is: "docx", "xlsx", "pptx",
    "odt", "ods", "odp", "epub", "rtf", "pdf", "html", "legacy-office",
    "zip", "text" or "binary"."""
    head = bytes(data[:8])
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                return _zip_kind(zf)
        except zipfile.BadZipFile:
            return "binary"
    if bytes(data[:16]).lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"{\\rtf"):
        return "rtf"
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return "legacy-office"
    ext = Path(name).suffix.lower()
    if ext in _CONTAINER_EXTS:
        # Named as a kind that's never plain text inside, but it isn't one:
        # damaged, cut short, or renamed. Said so, never read as text.
        return "damaged"
    if ext in (".html", ".htm", ".xhtml"):
        return "html"
    sample = bytes(data[:4096])
    if b"\x00" in sample and not (sample.startswith(b"\xff\xfe")
                                  or sample.startswith(b"\xfe\xff")):
        return "binary"
    return "text"


# Endings whose files are never plain text inside. (Not .doc or .rtf: a
# braille notetaker's ".doc" is RTF, and an RTF is text with codes in it.)
_CONTAINER_EXTS = frozenset((".docx", ".docm", ".dotx", ".xlsx", ".xlsm",
                             ".pptx", ".odt", ".ods", ".odp", ".epub", ".pdf"))


def is_document(kind):
    return kind in KIND_NAMES


def describe(kind):
    return KIND_NAMES.get(kind, kind)


def _legacy_message():
    return ("this is an old-style Microsoft Office file (from before 2007: "
            ".doc, .xls or .ppt), and Hearthkin can't read those. Ask your "
            "person to open it and save it again as a modern file (Word "
            "Document .docx, Excel Workbook .xlsx, or PowerPoint .pptx), or "
            "as RTF or plain text; then you can read it.")


# ── Small helpers ────────────────────────────────────────────────────────────

def _x(text):
    """Text made safe to sit inside XML."""
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def _unx(text):
    return html.unescape(text)


_TAG_RE = re.compile(r"<[^>]+>")
_BLANKS_RE = re.compile(r"\n{3,}")


def _tidy(text):
    text = "\n".join(line.rstrip() for line in text.splitlines())
    return _BLANKS_RE.sub("\n\n", text).strip()


def _attr(tag, name):
    m = re.search(r'\b' + re.escape(name) + r'="([^"]*)"', tag)
    return m.group(1) if m else ""


# ── Reading: Word ────────────────────────────────────────────────────────────

_W_PARA_RE = re.compile(r"<w:p\b(?:\s[^>]*)?(?<!/)>(?:(?!<w:p\b).)*?</w:p>", re.S)
_W_TEXT_RE = re.compile(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>|<w:tab/>|<w:br/>|<w:cr/>", re.S)


def _docx_heading_levels(zf):
    """Style id -> heading level, from styles.xml, so a heading reads as
    "# ". Word's own ids are "Heading1".."Heading9", but a document written
    in another language or program names them differently; the outline
    level in the style is what makes it a heading."""
    levels = {}
    try:
        styles = zf.read("word/styles.xml").decode("utf-8", "replace")
    except KeyError:
        styles = ""
    for m in re.finditer(r"<w:style\b([^>]*)>(.*?)</w:style>", styles, re.S):
        sid = _attr(m.group(1), "w:styleId")
        body = m.group(2)
        lvl = re.search(r'<w:outlineLvl w:val="(\d)"', body)
        named = re.match(r"(?i)heading\s*(\d)$", sid or "")
        if lvl:
            levels[sid] = int(lvl.group(1)) + 1
        elif named:
            levels[sid] = int(named.group(1))
        elif (sid or "").lower() == "title":
            levels[sid] = 1
    return levels


def _docx_para_text(p_xml):
    out = []
    for m in _W_TEXT_RE.finditer(p_xml):
        tok = m.group(0)
        if tok == "<w:tab/>":
            out.append("\t")
        elif tok in ("<w:br/>", "<w:cr/>"):
            out.append("\n")
        else:
            out.append(_unx(m.group(1)))
    return "".join(out)


def _docx_body_text(xml, levels):
    lines = []
    pos = 0
    pieces = []
    for t in re.finditer(r"<w:tbl>.*?</w:tbl>", xml, re.S):
        pieces.append(("body", xml[pos:t.start()]))
        pieces.append(("table", t.group(0)))
        pos = t.end()
    pieces.append(("body", xml[pos:]))
    for kind, chunk in pieces:
        if kind == "table":
            # Each row's cells joined with " | ", so a row reads as a row.
            for row in re.finditer(r"<w:tr\b.*?</w:tr>", chunk, re.S):
                cells = []
                for cell in re.finditer(r"<w:tc\b.*?</w:tc>", row.group(0), re.S):
                    cells.append(" ".join(
                        _docx_para_text(p.group(0)).strip()
                        for p in _W_PARA_RE.finditer(cell.group(0))).strip())
                lines.append("| " + " | ".join(cells) + " |")
            lines.append("")
            continue
        for p in _W_PARA_RE.finditer(chunk):
            p_xml = p.group(0)
            text = _docx_para_text(p_xml)
            style = re.search(r'<w:pStyle w:val="([^"]*)"', p_xml)
            level = levels.get(style.group(1)) if style else None
            if level and text.strip():
                text = "#" * min(level, 6) + " " + text.strip()
            elif "<w:numPr>" in p_xml and text.strip():
                text = "- " + text.strip()
            lines.append(text)
    return "\n".join(lines)


def _read_docx(zf):
    try:
        xml = zf.read("word/document.xml").decode("utf-8", "replace")
    except KeyError:
        raise DocumentError("this Word file has no document inside it; it "
                            "may be damaged.")
    text = _docx_body_text(xml, _docx_heading_levels(zf))
    # Footnotes, endnotes and comments are words a reader would hear too.
    extra = []
    for part, label in (("word/footnotes.xml", "Footnotes"),
                        ("word/endnotes.xml", "Endnotes"),
                        ("word/comments.xml", "Comments")):
        try:
            px = zf.read(part).decode("utf-8", "replace")
        except KeyError:
            continue
        words = [_docx_para_text(p.group(0)).strip()
                 for p in _W_PARA_RE.finditer(px)]
        words = [w for w in words if w]
        if words:
            extra.append(f"\n\n# {label}\n" + "\n".join(words))
    return _tidy(text + "".join(extra))


# ── Reading: Excel ───────────────────────────────────────────────────────────

def _col_index(ref):
    letters = re.match(r"[A-Z]+", ref or "")
    if not letters:
        return None
    n = 0
    for ch in letters.group(0):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _xlsx_shared(zf):
    try:
        xml = zf.read("xl/sharedStrings.xml").decode("utf-8", "replace")
    except KeyError:
        return []
    out = []
    for si in re.finditer(r"<si>(.*?)</si>", xml, re.S):
        out.append("".join(_unx(t) for t in
                           re.findall(r"<t(?:\s[^>]*)?>(.*?)</t>", si.group(1), re.S)))
    return out


def _xlsx_sheets(zf):
    """[(name, path inside the zip)] in the workbook's own order."""
    wb = zf.read("xl/workbook.xml").decode("utf-8", "replace")
    try:
        rels = zf.read("xl/_rels/workbook.xml.rels").decode("utf-8", "replace")
    except KeyError:
        rels = ""
    targets = {}
    for r in re.finditer(r"<Relationship\b[^>]*>", rels):
        targets[_attr(r.group(0), "Id")] = _attr(r.group(0), "Target")
    out = []
    for s in re.finditer(r"<sheet\b[^>]*>", wb):
        tag = s.group(0)
        target = targets.get(_attr(tag, "r:id"), "")
        if not target:
            continue
        target = target.lstrip("/")
        path = target if target.startswith("xl/") else "xl/" + target
        out.append((_unx(_attr(tag, "name")), path))
    return out


def _read_xlsx(zf):
    shared = _xlsx_shared(zf)
    parts = []
    for name, path in _xlsx_sheets(zf):
        try:
            xml = zf.read(path).decode("utf-8", "replace")
        except KeyError:
            continue
        rows = []
        for row in re.finditer(r"<row\b[^>]*>(.*?)</row>", xml, re.S):
            cells = {}
            for c in re.finditer(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", row.group(1), re.S):
                attrs, body = c.group(1), c.group(2) or ""
                idx = _col_index(_attr(attrs, "r"))
                if idx is None:
                    idx = len(cells)
                ctype = _attr(attrs, "t")
                v = re.search(r"<v>(.*?)</v>", body, re.S)
                if ctype == "s" and v:
                    try:
                        val = shared[int(v.group(1))]
                    except (ValueError, IndexError):
                        val = ""
                elif ctype == "inlineStr":
                    val = "".join(_unx(t) for t in
                                  re.findall(r"<t(?:\s[^>]*)?>(.*?)</t>", body, re.S))
                elif ctype == "b" and v:
                    val = "TRUE" if v.group(1) == "1" else "FALSE"
                elif v:
                    val = _unx(v.group(1))
                    if re.fullmatch(r"-?\d+\.0", val):
                        val = val[:-2]
                else:
                    val = ""
                cells[idx] = val
            if cells:
                width = max(cells) + 1
                rows.append([cells.get(i, "") for i in range(width)])
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\n").writerows(rows)
        parts.append(f"# Sheet: {name}\n" + buf.getvalue().rstrip("\n"))
    return "\n\n".join(parts).strip()


# ── Reading: PowerPoint ──────────────────────────────────────────────────────

_A_PARA_RE = re.compile(r"<a:p\b(?:\s[^>]*)?(?<!/)>.*?</a:p>", re.S)
_A_TEXT_RE = re.compile(r"<a:t(?:\s[^>]*)?>(.*?)</a:t>|<a:br\b[^>]*/>", re.S)


def _a_para_text(p_xml):
    out = []
    for m in _A_TEXT_RE.finditer(p_xml):
        if m.group(0).startswith("<a:br"):
            out.append("\n")
        else:
            out.append(_unx(m.group(1)))
    return "".join(out)


def _pptx_slide_paths(zf):
    try:
        pres = zf.read("ppt/presentation.xml").decode("utf-8", "replace")
        rels = zf.read("ppt/_rels/presentation.xml.rels").decode("utf-8", "replace")
    except KeyError:
        return sorted((n for n in zf.namelist()
                       if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                      key=lambda n: int(re.search(r"(\d+)", n).group(1)))
    targets = {}
    for r in re.finditer(r"<Relationship\b[^>]*>", rels):
        targets[_attr(r.group(0), "Id")] = _attr(r.group(0), "Target")
    out = []
    for s in re.finditer(r"<p:sldId\b[^>]*>", pres):
        t = targets.get(_attr(s.group(0), "r:id"), "")
        if t:
            t = t.lstrip("/")
            out.append(t if t.startswith("ppt/") else "ppt/" + t)
    return out


def _read_pptx(zf):
    parts = []
    for n, path in enumerate(_pptx_slide_paths(zf), 1):
        try:
            xml = zf.read(path).decode("utf-8", "replace")
        except KeyError:
            continue
        lines = []
        for shape in re.finditer(r"<p:sp\b.*?</p:sp>", xml, re.S):
            is_title = re.search(r'<p:ph\b[^>]*type="(?:title|ctrTitle)"', shape.group(0))
            for p in _A_PARA_RE.finditer(shape.group(0)):
                t = _a_para_text(p.group(0)).strip()
                if t:
                    lines.append(("## " + t) if is_title else ("- " + t))
        # Speaker notes, if the slide has any.
        notes = []
        notes_rel = path.replace("slides/", "slides/_rels/") + ".rels"
        try:
            rels = zf.read(notes_rel).decode("utf-8", "replace")
            m = re.search(r'Target="([^"]*notesSlide[^"]*)"', rels)
            if m:
                nx = zf.read("ppt/" + m.group(1).replace("../", "")).decode("utf-8", "replace")
                for shape in re.finditer(r"<p:sp\b.*?</p:sp>", nx, re.S):
                    if re.search(r'<p:ph\b[^>]*type="body"', shape.group(0)):
                        notes += [_a_para_text(p.group(0)).strip()
                                  for p in _A_PARA_RE.finditer(shape.group(0))]
        except KeyError:
            pass
        notes = [x for x in notes if x]
        body = f"# Slide {n}\n" + "\n".join(lines)
        if notes:
            body += "\nSpeaker notes: " + " ".join(notes)
        parts.append(body)
    return _tidy("\n\n".join(parts))


# ── Reading: LibreOffice ─────────────────────────────────────────────────────

def _odf_inline(xml):
    xml = re.sub(r'<text:s\s+text:c="(\d+)"\s*/>', lambda m: " " * int(m.group(1)), xml)
    xml = re.sub(r"<text:s\s*/>", " ", xml)
    xml = re.sub(r"<text:tab\s*/>", "\t", xml)
    xml = re.sub(r"<text:line-break\s*/>", "\n", xml)
    xml = re.sub(r"<text:note-citation\b.*?</text:note-citation>", "", xml, flags=re.S)
    return _unx(_TAG_RE.sub("", xml))


def _read_odf(zf, kind):
    try:
        xml = zf.read("content.xml").decode("utf-8", "replace")
    except KeyError:
        raise DocumentError("this LibreOffice file has no content inside it; "
                            "it may be damaged.")
    body = re.search(r"<office:body>(.*)</office:body>", xml, re.S)
    xml = body.group(1) if body else xml
    if kind == "ods":
        parts = []
        for t in re.finditer(r"<table:table\b([^>]*)>(.*?)</table:table>", xml, re.S):
            rows = []
            for r in re.finditer(r"<table:table-row\b[^>]*?(?:/>|>(.*?)</table:table-row>)",
                                 t.group(2), re.S):
                cells = []
                for c in re.finditer(
                        r"<table:(?:covered-)?table-cell\b([^>]*?)(?:/>|>(.*?)"
                        r"</table:(?:covered-)?table-cell>)", r.group(1) or "", re.S):
                    rep = _attr(c.group(1), "table:number-columns-repeated")
                    val = "\n".join(_odf_inline(p.group(0)) for p in
                                    re.finditer(r"<text:p\b.*?</text:p>", c.group(2) or "", re.S))
                    n = int(rep) if rep.isdigit() else 1
                    # A blank cell "repeated 1000 times" is how a sheet says
                    # "the rest of the row is empty"; don't spell it out.
                    cells.extend([val] * (n if val else min(n, 1)))
                while cells and not cells[-1]:
                    cells.pop()
                rows.append(cells)
            while rows and not rows[-1]:
                rows.pop()
            buf = io.StringIO()
            csv.writer(buf, lineterminator="\n").writerows(rows)
            parts.append(f"# Sheet: {_unx(_attr(t.group(1), 'table:name'))}\n"
                         + buf.getvalue().rstrip("\n"))
        return "\n\n".join(parts).strip()
    if kind == "odp":
        parts = []
        for n, page in enumerate(re.finditer(r"<draw:page\b.*?</draw:page>", xml, re.S), 1):
            lines = [_odf_inline(p.group(0)).strip() for p in
                     re.finditer(r"<text:(p|h)\b.*?</text:\1>", page.group(0), re.S)]
            parts.append(f"# Slide {n}\n" + "\n".join(x for x in lines if x))
        return _tidy("\n\n".join(parts))
    lines = []
    bullet = False
    for m in re.finditer(r"<text:(h|p)\b([^>]*?)(?:/>|>(.*?)</text:\1>)|<text:list-item\b",
                         xml, re.S):
        if m.group(0).startswith("<text:list-item"):
            bullet = True
            continue
        text = _odf_inline(m.group(3) or "")
        if m.group(1) == "h":
            lvl = _attr(m.group(2), "text:outline-level")
            lvl = int(lvl) if lvl.isdigit() else 1
            text = "#" * min(lvl, 6) + " " + text.strip()
        elif bullet and text.strip():
            text = "- " + text.strip()
        bullet = False
        lines.append(text)
    return _tidy("\n".join(lines))


# ── Reading: web pages and EPUB ──────────────────────────────────────────────

class _HtmlText(HTMLParser):
    BLOCK = {"p", "div", "section", "article", "header", "footer", "blockquote",
             "pre", "table", "ul", "ol", "dl", "figure", "figcaption", "aside",
             "nav", "main", "hr", "address", "body"}
    SKIP = {"script", "style", "head", "title", "noscript", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag == "br":
            self.out.append("\n")
        elif tag == "tr":
            self.out.append("\n|")
        elif tag in ("td", "th"):
            self.out.append(" ")
        elif tag in self.BLOCK:
            self.out.append("\n\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6") or tag in self.BLOCK:
            self.out.append("\n\n")
        elif tag in ("td", "th"):
            self.out.append(" |")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(re.sub(r"[ \t\r\n]+", " ", data))


def html_to_text(markup):
    parser = _HtmlText()
    try:
        parser.feed(markup)
        parser.close()
    except Exception:
        return _tidy(_unx(_TAG_RE.sub(" ", markup)))
    text = "".join(parser.out)
    text = "\n".join(line.strip() for line in text.splitlines())
    return _tidy(text)


def _unquote(href):
    from urllib.parse import unquote
    return unquote(href.split("#", 1)[0])


def _norm_zip_path(path):
    parts = []
    for p in path.split("/"):
        if p == "..":
            if parts:
                parts.pop()
        elif p and p != ".":
            parts.append(p)
    return "/".join(parts)


def _epub_opf(zf):
    cont = zf.read("META-INF/container.xml").decode("utf-8", "replace")
    root = re.search(r"<rootfile\b[^>]*>", cont)
    if not root:
        raise KeyError("rootfile")
    opf_path = _attr(root.group(0), "full-path")
    return opf_path, zf.read(opf_path).decode("utf-8", "replace")


def _epub_files(zf):
    """The book's chapter files, in reading order (its spine)."""
    try:
        opf_path, opf = _epub_opf(zf)
    except KeyError:
        return sorted(n for n in zf.namelist()
                      if n.lower().endswith((".xhtml", ".html", ".htm")))
    base = opf_path.rsplit("/", 1)[0] + "/" if "/" in opf_path else ""
    manifest = {}
    for item in re.finditer(r"<(?:\w+:)?item\b[^>]*>", opf):
        tag = item.group(0)
        manifest[_attr(tag, "id")] = (_attr(tag, "href"), _attr(tag, "media-type"))
    out = []
    for ref in re.finditer(r"<(?:\w+:)?itemref\b[^>]*>", opf):
        href, mt = manifest.get(_attr(ref.group(0), "idref"), ("", ""))
        if href and "html" in mt:
            out.append(_norm_zip_path(base + _unquote(href)))
    return out


def _read_epub(zf):
    head = []
    try:
        _p, opf = _epub_opf(zf)
        title = re.search(r"<dc:title[^>]*>(.*?)</dc:title>", opf, re.S)
        author = re.search(r"<dc:creator[^>]*>(.*?)</dc:creator>", opf, re.S)
        if title:
            head.append("Title: " + _unx(title.group(1)).strip())
        if author:
            head.append("By: " + _unx(author.group(1)).strip())
    except KeyError:
        pass
    if "META-INF/encryption.xml" in zf.namelist():
        enc = zf.read("META-INF/encryption.xml").decode("utf-8", "replace")
        # Font obfuscation is harmless; anything else means the book is
        # locked (DRM) and its chapters are scrambled.
        if re.search(r"<(?:\w+:)?EncryptedData\b", enc) and not re.search(
                r"obfuscation|font", enc, re.I):
            raise DocumentError("this EPUB is locked (copy-protected, like many "
                                "bought books), so its words can't be read.")
    chapters = []
    for path in _epub_files(zf):
        try:
            markup = zf.read(path).decode("utf-8", "replace")
        except KeyError:
            continue
        text = html_to_text(markup)
        if text:
            chapters.append(text)
    if not chapters:
        raise DocumentError("this EPUB has no readable chapters inside it. It "
                            "may be locked (bought books often are), or "
                            "damaged.")
    return _tidy("\n".join(head) + "\n\n" + "\n\n".join(chapters))


# ── Reading: RTF ─────────────────────────────────────────────────────────────

# Groups whose contents are never words on the page.
_RTF_SKIP = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "object",
             "header", "footer", "headerl", "headerr", "headerf", "footerl",
             "footerr", "footerf", "listtable", "listoverridetable",
             "revtbl", "rsidtbl", "generator", "xmlnstbl", "themedata",
             "colorschememapping", "latentstyles", "datastore", "fldinst",
             "filetbl", "pgdsctbl", "mmathPr", "operator", "creatim",
             "revtim", "printim", "buptim", "bkmkstart", "bkmkend"}
_RTF_TOKEN = re.compile(
    r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\(.)|([{}])|(\r\n|\n|\r)"
    r"|([^\\{}\r\n]+)", re.S)
_RTF_WORD_CHARS = {
    "par": "\n", "line": "\n", "sect": "\n", "page": "\n", "row": "\n",
    "tab": "\t", "cell": " | ", "emdash": "\u2014", "endash": "\u2013",
    "bullet": "\u2022", "lquote": "\u2018", "rquote": "\u2019",
    "ldblquote": "\u201c", "rdblquote": "\u201d",
}


def _rtf_chars_raw(raw):
    """Walk an RTF file and yield (char, raw_start, raw_end) for every
    character a reader would see, with where it sits in the file. Reading
    joins the chars; editing uses the positions to change the file in
    place."""
    m = re.search(r"\\ansicpg(\d+)", raw)
    codepage = "cp" + (m.group(1) if m else "1252")
    try:
        "".encode(codepage)
    except LookupError:
        codepage = "cp1252"
    stack = []
    skip = False
    uc = 1
    pending_skip = 0
    star = False
    for tok in _RTF_TOKEN.finditer(raw):
        word, param, hexbyte, sym, brace, nl, text = tok.groups()
        s, e = tok.span()
        if brace == "{":
            stack.append((skip, uc))
            star = False
            continue
        if brace == "}":
            if stack:
                skip, uc = stack.pop()
            star = False
            continue
        if nl:
            continue
        if pending_skip and (text or hexbyte or sym):
            # The stand-in characters after a \u, which a reader never sees.
            if text:
                n = min(pending_skip, len(text))
                pending_skip -= n
                text = text[n:]
                s += n
                if not text:
                    continue
            else:
                pending_skip -= 1
                continue
        if word:
            if word in _RTF_SKIP or star:
                skip = True
                star = False
                continue
            if word == "uc":
                uc = int(param or 1)
                continue
            if skip:
                continue
            if word == "u":
                n = int(param or 0)
                if n < 0:
                    n += 65536
                yield chr(n), s, e
                pending_skip = uc
                continue
            if word in _RTF_WORD_CHARS:
                yield _RTF_WORD_CHARS[word], s, e
            continue
        if sym:
            if sym == "*":
                star = True
                continue
            if skip:
                continue
            if sym in "\\{}":
                yield sym, s, e
            elif sym == "~":
                yield "\u00a0", s, e
            elif sym == "_":
                yield "-", s, e
            elif sym in "\n\r":
                yield "\n", s, e
            continue
        if skip:
            continue
        if hexbyte:
            yield bytes([int(hexbyte, 16)]).decode(codepage, "replace"), s, e
            continue
        if text:
            for i, ch in enumerate(text):
                yield ch, s + i, s + i + 1


def _rtf_chars(raw):
    """Like _rtf_chars_raw, with a character past U+FFFF (written in RTF as
    two halves) joined back into one."""
    held = None
    for ch, s, e in _rtf_chars_raw(raw):
        if held is not None:
            hc, hs, he = held
            held = None
            if "\udc00" <= ch <= "\udfff":
                pair = (hc + ch).encode("utf-16-le", "surrogatepass")
                yield pair.decode("utf-16-le", "replace"), hs, e
                continue
            yield "\ufffd", hs, he
        if "\ud800" <= ch <= "\udbff":
            held = (ch, s, e)
            continue
        if "\udc00" <= ch <= "\udfff":
            ch = "\ufffd"
        yield ch, s, e
    if held is not None:
        yield "\ufffd", held[1], held[2]


def _rtf_raw(data):
    return bytes(data).decode("latin-1")


def _read_rtf(data):
    return _tidy("".join(ch for ch, _s, _e in _rtf_chars(_rtf_raw(data))))


# ── Reading: PDF ─────────────────────────────────────────────────────────────

def _read_pdf(data):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise DocumentError("reading PDFs needs the pypdf package, which isn't "
                            "installed in this copy of Hearthkin.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
                _ = reader.pages[0]
            except Exception:
                raise DocumentError("this PDF is locked with a password, so its "
                                    "words can't be read.")
        pages = []
        for n, page in enumerate(reader.pages, 1):
            try:
                t = page.extract_text() or ""
            except Exception:
                t = ""
            pages.append((n, t.strip()))
    except DocumentError:
        raise
    except Exception as e:
        raise DocumentError(f"this PDF couldn't be read ({e}); it may be damaged.")
    if not any(t for _n, t in pages):
        raise DocumentError(
            f"this PDF has {len(pages)} page(s) but no words in it to read: "
            "it's most likely a scan, where each page is a picture of paper. "
            "Reading it would need the pages looked at as pictures.")
    return _tidy("\n\n".join(f"# Page {n}\n{t}" for n, t in pages))


# ── Reading: the one door ────────────────────────────────────────────────────

def extract_text(data, name=""):
    """(kind, text) for a file's bytes. Text files come back decoded as they
    are; documents come back as their words. Raises DocumentError for
    anything that can't be read, with a reason the kin can act on."""
    from ._io import robust_decode
    kind = kind_of(data, name)
    if kind == "text":
        return kind, robust_decode(bytes(data))
    if kind == "legacy-office":
        raise DocumentError(_legacy_message())
    if kind == "damaged":
        ext = Path(name).suffix.lower()
        raise DocumentError(f"not a valid {ext} file: what's inside it isn't "
                            f"one. It may be damaged or cut short, or it's "
                            f"another kind of file renamed {ext}.")
    if kind == "binary":
        raise DocumentError("this isn't a text file or a document Hearthkin "
                            "knows (it looks like a picture, sound, program or "
                            "other binary file), so it has no words to read.")
    if kind == "zip":
        raise DocumentError("this is a zip archive, not a document; its files "
                            "would need unpacking first.")
    if kind == "rtf":
        return kind, _read_rtf(data)
    if kind == "pdf":
        return kind, _read_pdf(data)
    if kind == "html":
        return kind, html_to_text(robust_decode(bytes(data)))
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if kind == "docx":
                return kind, _read_docx(zf)
            if kind == "xlsx":
                return kind, _read_xlsx(zf)
            if kind == "pptx":
                return kind, _read_pptx(zf)
            if kind in ("odt", "ods", "odp"):
                return kind, _read_odf(zf, kind)
            if kind == "epub":
                return kind, _read_epub(zf)
    except DocumentError:
        raise
    except Exception as e:
        raise DocumentError(f"this {describe(kind)} couldn't be read ({e}); it "
                            "may be damaged.")
    raise DocumentError("this file couldn't be read.")


def extract_file_text(path):
    """(kind, text) for a file on disk."""
    return extract_text(Path(path).read_bytes(), str(path))


# ── Writing: the shared shape ────────────────────────────────────────────────

_INLINE_RE = re.compile(r"\*\*(.+?)\*\*|__(.+?)__|\*(?!\s)(.+?)(?<!\s)\*"
                        r"|(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)")


def _inline(text):
    """[(text, bold, italic)] from **bold** and *italic* marks."""
    out = []
    pos = 0
    for m in _INLINE_RE.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], False, False))
        if m.group(1) is not None or m.group(2) is not None:
            out.append((m.group(1) or m.group(2), True, False))
        else:
            out.append((m.group(3) or m.group(4), False, True))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], False, False))
    return [o for o in out if o[0]]


def _blocks(content):
    """The kin's text as [(kind, level, text)], one per line: kind is
    "heading", "bullet", "number" or "para". Every line is its own
    paragraph, blank lines included, so a poem keeps its shape."""
    out = []
    for line in content.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        m = re.match(r"(#{1,6})\s+(.*)$", line)
        if m:
            out.append(("heading", len(m.group(1)), m.group(2).strip()))
            continue
        m = re.match(r"\s*[-*\u2022]\s+(.*)$", line)
        if m:
            out.append(("bullet", 0, m.group(1)))
            continue
        m = re.match(r"\s*\d+[.)]\s+(.*)$", line)
        if m:
            out.append(("number", 0, m.group(1)))
            continue
        out.append(("para", 0, line))
    while out and out[-1] == ("para", 0, ""):
        out.pop()
    return out


def _title_of(blocks, fallback):
    for kind, _lvl, text in blocks:
        if kind == "heading" and text:
            return text
    for _kind, _lvl, text in blocks:
        if text.strip():
            return text.strip()[:80]
    return fallback


def _zip_bytes(files, stored_first=None):
    """A zip from [(name, text_or_bytes)]. `stored_first` names a member
    that must come first and uncompressed (EPUB and ODF's "mimetype")."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if stored_first:
            name, body = stored_first
            zf.writestr(zipfile.ZipInfo(name), body, compress_type=zipfile.ZIP_STORED)
        for name, body in files:
            if isinstance(body, str):
                body = body.encode("utf-8")
            zf.writestr(name, body)
    return buf.getvalue()


_XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_XML_PLAIN = '<?xml version="1.0" encoding="UTF-8"?>\n'
_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_ODR = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"


# ── Writing: Word ────────────────────────────────────────────────────────────

def _w_runs(text):
    runs = []
    for piece, bold, italic in _inline(text):
        props = ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "")
        rpr = f"<w:rPr>{props}</w:rPr>" if props else ""
        inner = "<w:tab/>".join(
            f'<w:t xml:space="preserve">{_x(p)}</w:t>' for p in piece.split("\t"))
        runs.append(f"<w:r>{rpr}{inner}</w:r>")
    return "".join(runs)


def _write_docx(content, title):
    body = []
    for kind, level, text in _blocks(content):
        if kind == "heading":
            ppr = f'<w:pPr><w:pStyle w:val="Heading{level}"/></w:pPr>'
        elif kind in ("bullet", "number"):
            num = 1 if kind == "bullet" else 2
            ppr = ('<w:pPr><w:pStyle w:val="ListParagraph"/><w:numPr>'
                   f'<w:ilvl w:val="0"/><w:numId w:val="{num}"/></w:numPr></w:pPr>')
        else:
            ppr = ""
        body.append(f"<w:p>{ppr}{_w_runs(text)}</w:p>")
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    R = f'xmlns:r="{_ODR}"'
    document = (_XML_HEAD + f"<w:document {W} {R}><w:body>" + "".join(body)
                + '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
                  '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" '
                  'w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>'
                  "</w:sectPr></w:body></w:document>")
    sizes = {1: 32, 2: 26, 3: 24, 4: 22, 5: 22, 6: 22}
    heading_styles = "".join(
        f'<w:style w:type="paragraph" w:styleId="Heading{n}">'
        f'<w:name w:val="heading {n}"/><w:basedOn w:val="Normal"/>'
        f'<w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:qFormat/>'
        f'<w:pPr><w:keepNext/><w:spacing w:before="240" w:after="80"/>'
        f'<w:outlineLvl w:val="{n - 1}"/></w:pPr>'
        f'<w:rPr><w:b/><w:sz w:val="{sizes[n]}"/></w:rPr></w:style>'
        for n in range(1, 7))
    styles = (_XML_HEAD + f"<w:styles {W}>"
              '<w:docDefaults><w:rPrDefault><w:rPr>'
              '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri" '
              'w:eastAsia="Calibri"/><w:sz w:val="22"/><w:lang w:val="en-US"/>'
              '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
              '<w:spacing w:after="0" w:line="259" w:lineRule="auto"/>'
              '</w:pPr></w:pPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
              '<w:name w:val="Normal"/><w:qFormat/></w:style>'
              + heading_styles +
              '<w:style w:type="paragraph" w:styleId="ListParagraph">'
              '<w:name w:val="List Paragraph"/><w:basedOn w:val="Normal"/>'
              '<w:pPr><w:ind w:left="720"/></w:pPr></w:style>'
              "</w:styles>")

    def _abstract(n, fmt, text):
        return (f'<w:abstractNum w:abstractNumId="{n}"><w:multiLevelType '
                f'w:val="singleLevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/>'
                f'<w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/>'
                f'<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="720" '
                f'w:hanging="360"/></w:pPr></w:lvl></w:abstractNum>')
    numbering = (_XML_HEAD + f"<w:numbering {W}>"
                 + _abstract(0, "bullet", "\u2022") + _abstract(1, "decimal", "%1.")
                 + '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
                   '<w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>'
                   "</w:numbering>")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    core = (_XML_HEAD +
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/'
            'package/2006/metadata/core-properties" xmlns:dc="http://purl.org/'
            'dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f"<dc:title>{_x(title)}</dc:title>"
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>'
            f'<dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified>'
            "</cp:coreProperties>")
    OD = "application/vnd.openxmlformats-officedocument"
    types = (_XML_HEAD + f'<Types xmlns="{_CT}">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             f'<Override PartName="/word/document.xml" ContentType="{OD}.wordprocessingml.document.main+xml"/>'
             f'<Override PartName="/word/styles.xml" ContentType="{OD}.wordprocessingml.styles+xml"/>'
             f'<Override PartName="/word/numbering.xml" ContentType="{OD}.wordprocessingml.numbering+xml"/>'
             '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
             "</Types>")
    rels = (_XML_HEAD + f'<Relationships xmlns="{_REL}">'
            f'<Relationship Id="rId1" Type="{_ODR}/officeDocument" Target="word/document.xml"/>'
            f'<Relationship Id="rId2" Type="{_REL}/metadata/core-properties" Target="docProps/core.xml"/>'
            "</Relationships>")
    doc_rels = (_XML_HEAD + f'<Relationships xmlns="{_REL}">'
                f'<Relationship Id="rId1" Type="{_ODR}/styles" Target="styles.xml"/>'
                f'<Relationship Id="rId2" Type="{_ODR}/numbering" Target="numbering.xml"/>'
                "</Relationships>")
    return _zip_bytes([
        ("[Content_Types].xml", types), ("_rels/.rels", rels),
        ("docProps/core.xml", core), ("word/document.xml", document),
        ("word/styles.xml", styles), ("word/numbering.xml", numbering),
        ("word/_rels/document.xml.rels", doc_rels),
    ])


# ── Writing: Excel ───────────────────────────────────────────────────────────

def _sheets_from_text(content):
    """[(name, rows)] from CSV text; a line "# Sheet: Name" (or "# Name")
    starts a new sheet."""
    sheets = []
    name, lines = None, []

    def flush():
        if name is not None or any(l.strip() for l in lines):
            text = "\n".join(lines).strip("\n")
            delim = "\t" if "\t" in text and "," not in text else ","
            rows = list(csv.reader(io.StringIO(text), delimiter=delim)) if text else []
            sheets.append((name or "Sheet1", rows))

    for line in content.replace("\r\n", "\n").split("\n"):
        m = re.match(r"#+\s*(?:sheet\s*:?\s*)?(.+?)\s*$", line, re.I)
        if m and not line.startswith("#,"):
            flush()
            name, lines = m.group(1), []
        else:
            lines.append(line)
    flush()
    if not sheets:
        sheets = [("Sheet1", [])]
    seen, out = set(), []
    for n, (nm, rows) in enumerate(sheets, 1):
        nm = re.sub(r"[\[\]:*?/\\]", " ", nm).strip()[:31] or f"Sheet{n}"
        base, k = nm, 2
        while nm.lower() in seen:
            nm = f"{base[:28]} {k}"
            k += 1
        seen.add(nm.lower())
        out.append((nm, rows))
    return out


def _col_letters(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


_NUMBER_RE = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _is_number(v):
    # "007" and "0123" stay words: a leading zero is part of a code or a
    # phone number, and a number would lose it.
    bare = v.lstrip("-")
    return bool(_NUMBER_RE.fullmatch(v)) and not (
        len(bare) > 1 and bare.startswith("0") and not bare.startswith("0."))


def _write_xlsx(content, title):
    sheets = _sheets_from_text(content)
    S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    R = f'xmlns:r="{_ODR}"'
    files = []
    for n, (_name, rows) in enumerate(sheets, 1):
        xml_rows = []
        for r, row in enumerate(rows, 1):
            cells = []
            for c, val in enumerate(row):
                if val == "":
                    continue
                ref = f"{_col_letters(c)}{r}"
                v = val.strip()
                if _is_number(v):
                    cells.append(f'<c r="{ref}"><v>{v}</v></c>')
                else:
                    cells.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">'
                                 f"{_x(val)}</t></is></c>")
            xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
        files.append((f"xl/worksheets/sheet{n}.xml",
                      _XML_HEAD + f"<worksheet {S} {R}><sheetData>"
                      + "".join(xml_rows) + "</sheetData></worksheet>"))
    wb = (_XML_HEAD + f"<workbook {S} {R}><sheets>"
          + "".join(f'<sheet name="{_x(nm).replace(chr(34), "&quot;")}" '
                    f'sheetId="{n}" r:id="rId{n}"/>'
                    for n, (nm, _r) in enumerate(sheets, 1))
          + "</sheets></workbook>")
    wb_rels = (_XML_HEAD + f'<Relationships xmlns="{_REL}">'
               + "".join(f'<Relationship Id="rId{n}" Type="{_ODR}/worksheet" '
                         f'Target="worksheets/sheet{n}.xml"/>'
                         for n in range(1, len(sheets) + 1))
               + f'<Relationship Id="rId{len(sheets) + 1}" Type="{_ODR}/styles" '
                 'Target="styles.xml"/></Relationships>')
    styles = (_XML_HEAD + f"<styleSheet {S}>"
              '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill>'
              '<fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
              "</styleSheet>")
    OD = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    types = (_XML_HEAD + f'<Types xmlns="{_CT}">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             f'<Override PartName="/xl/workbook.xml" ContentType="{OD}.sheet.main+xml"/>'
             f'<Override PartName="/xl/styles.xml" ContentType="{OD}.styles+xml"/>'
             + "".join(f'<Override PartName="/xl/worksheets/sheet{n}.xml" '
                       f'ContentType="{OD}.worksheet+xml"/>'
                       for n in range(1, len(sheets) + 1))
             + "</Types>")
    rels = (_XML_HEAD + f'<Relationships xmlns="{_REL}">'
            f'<Relationship Id="rId1" Type="{_ODR}/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>")
    return _zip_bytes([("[Content_Types].xml", types), ("_rels/.rels", rels),
                       ("xl/workbook.xml", wb), ("xl/_rels/workbook.xml.rels", wb_rels),
                       ("xl/styles.xml", styles)] + files)


# ── Writing: PowerPoint ──────────────────────────────────────────────────────

def _slides_from_text(content):
    """[(title, [(kind, text)])]: a "# " heading starts each slide, and the
    lines under it are its bullets."""
    slides = []
    for kind, _lvl, text in _blocks(content):
        if kind == "heading":
            slides.append((text, []))
        elif text.strip():
            if not slides:
                slides.append(("", []))
            slides[-1][1].append((kind, text))
    return slides or [("", [])]


def _write_pptx(content, title):
    slides = _slides_from_text(content)
    A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    R = f'xmlns:r="{_ODR}"'
    P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    NS = f"{A} {R} {P}"
    PML = "application/vnd.openxmlformats-officedocument.presentationml"
    empty_p = '<a:p><a:endParaRPr lang="en-US" dirty="0"/></a:p>'

    def runs(text, size):
        out = []
        for piece, bold, italic in _inline(text):
            attrs = (f' lang="en-US" sz="{size}"' + (' b="1"' if bold else "")
                     + (' i="1"' if italic else ""))
            out.append(f'<a:r><a:rPr{attrs} dirty="0"/><a:t>{_x(piece)}</a:t></a:r>')
        return "".join(out)

    grp = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
           '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
           '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')

    def shape(sid, name, ph, x, y, cx, cy, paras):
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvSpPr>'
                f'<a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr>{ph}</p:nvPr></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/>'
                f'</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr><a:normAutofit/></a:bodyPr><a:lstStyle/>'
                + "".join(paras) + "</p:txBody></p:sp>")

    files = []
    for n, (stitle, items) in enumerate(slides, 1):
        title_ps = [f"<a:p>{runs(stitle, 3600)}</a:p>" if stitle else empty_p]
        body_ps = []
        for kind, text in items:
            if kind == "bullet":
                ppr = ('<a:pPr marL="342900" indent="-342900"><a:buFont typeface="Arial"/>'
                       '<a:buChar char="\u2022"/></a:pPr>')
            elif kind == "number":
                ppr = ('<a:pPr marL="342900" indent="-342900">'
                       '<a:buAutoNum type="arabicPeriod"/></a:pPr>')
            else:
                ppr = '<a:pPr marL="0" indent="0"><a:buNone/></a:pPr>'
            body_ps.append(f"<a:p>{ppr}{runs(text, 2400)}</a:p>")
        sp_title = shape(2, "Title 1", '<p:ph type="title"/>', 457200, 274638,
                         8229600, 1143000, title_ps)
        sp_body = shape(3, "Content 2", '<p:ph idx="1"/>', 457200, 1600200,
                        8229600, 4525963, body_ps or [empty_p])
        files.append((f"ppt/slides/slide{n}.xml",
                       _XML_HEAD + f"<p:sld {NS}><p:cSld><p:spTree>{grp}{sp_title}"
                       f"{sp_body}</p:spTree></p:cSld><p:clrMapOvr>"
                       "<a:masterClrMapping/></p:clrMapOvr></p:sld>"))
        files.append((f"ppt/slides/_rels/slide{n}.xml.rels",
                      _XML_HEAD + f'<Relationships xmlns="{_REL}"><Relationship '
                      f'Id="rId1" Type="{_ODR}/slideLayout" '
                      'Target="../slideLayouts/slideLayout1.xml"/></Relationships>'))
    solid = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    theme = (_XML_HEAD + f'<a:theme {A} name="Office Theme"><a:themeElements>'
             '<a:clrScheme name="Office"><a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
             '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>'
             '<a:dk2><a:srgbClr val="1F497D"/></a:dk2><a:lt2><a:srgbClr val="EEECE1"/></a:lt2>'
             '<a:accent1><a:srgbClr val="4F81BD"/></a:accent1><a:accent2><a:srgbClr val="C0504D"/></a:accent2>'
             '<a:accent3><a:srgbClr val="9BBB59"/></a:accent3><a:accent4><a:srgbClr val="8064A2"/></a:accent4>'
             '<a:accent5><a:srgbClr val="4BACC6"/></a:accent5><a:accent6><a:srgbClr val="F79646"/></a:accent6>'
             '<a:hlink><a:srgbClr val="0000FF"/></a:hlink><a:folHlink><a:srgbClr val="800080"/></a:folHlink>'
             '</a:clrScheme><a:fontScheme name="Office"><a:majorFont><a:latin typeface="Calibri"/>'
             '<a:ea typeface=""/><a:cs typeface=""/></a:majorFont><a:minorFont><a:latin typeface="Calibri"/>'
             '<a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
             f'<a:fmtScheme name="Office"><a:fillStyleLst>{solid * 3}</a:fillStyleLst>'
             f'<a:lnStyleLst><a:ln w="9525">{solid}</a:ln><a:ln w="25400">{solid}</a:ln>'
             f'<a:ln w="38100">{solid}</a:ln></a:lnStyleLst>'
             '<a:effectStyleLst>' + '<a:effectStyle><a:effectLst/></a:effectStyle>' * 3
             + f'</a:effectStyleLst><a:bgFillStyleLst>{solid * 3}</a:bgFillStyleLst>'
             '</a:fmtScheme></a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>')
    master = (_XML_HEAD + f'<p:sldMaster {NS}><p:cSld><p:bg><p:bgRef idx="1001">'
              '<a:schemeClr val="bg1"/></p:bgRef></p:bg><p:spTree>' + grp + "</p:spTree></p:cSld>"
              '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" '
              'accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" '
              'accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
              '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
              '<p:txStyles><p:titleStyle><a:lvl1pPr><a:defRPr sz="3600"/></a:lvl1pPr></p:titleStyle>'
              '<p:bodyStyle><a:lvl1pPr><a:defRPr sz="2400"/></a:lvl1pPr></p:bodyStyle>'
              '<p:otherStyle><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr></p:otherStyle>'
              "</p:txStyles></p:sldMaster>")
    master_rels = (_XML_HEAD + f'<Relationships xmlns="{_REL}">'
                   f'<Relationship Id="rId1" Type="{_ODR}/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
                   f'<Relationship Id="rId2" Type="{_ODR}/theme" Target="../theme/theme1.xml"/>'
                   "</Relationships>")
    layout = (_XML_HEAD + f'<p:sldLayout {NS} type="obj" preserve="1"><p:cSld name="Title and Content">'
              "<p:spTree>" + grp + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/>"
              "</p:clrMapOvr></p:sldLayout>")
    layout_rels = (_XML_HEAD + f'<Relationships xmlns="{_REL}">'
                   f'<Relationship Id="rId1" Type="{_ODR}/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
                   "</Relationships>")
    n_s = len(slides)
    pres = (_XML_HEAD + f'<p:presentation {NS} saveSubsetFonts="1">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            "<p:sldIdLst>" + "".join(f'<p:sldId id="{255 + n}" r:id="rId{n + 1}"/>'
                                     for n in range(1, n_s + 1))
            + '</p:sldIdLst><p:sldSz cx="9144000" cy="6858000" type="screen4x3"/>'
              '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
    pres_rels = (_XML_HEAD + f'<Relationships xmlns="{_REL}">'
                 f'<Relationship Id="rId1" Type="{_ODR}/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
                 + "".join(f'<Relationship Id="rId{n + 1}" Type="{_ODR}/slide" Target="slides/slide{n}.xml"/>'
                           for n in range(1, n_s + 1))
                 + f'<Relationship Id="rId{n_s + 2}" Type="{_ODR}/theme" Target="theme/theme1.xml"/>'
                 "</Relationships>")
    types = (_XML_HEAD + f'<Types xmlns="{_CT}">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             f'<Override PartName="/ppt/presentation.xml" ContentType="{PML}.presentation.main+xml"/>'
             f'<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="{PML}.slideMaster+xml"/>'
             f'<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="{PML}.slideLayout+xml"/>'
             '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
             + "".join(f'<Override PartName="/ppt/slides/slide{n}.xml" ContentType="{PML}.slide+xml"/>'
                       for n in range(1, n_s + 1))
             + "</Types>")
    rels = (_XML_HEAD + f'<Relationships xmlns="{_REL}">'
            f'<Relationship Id="rId1" Type="{_ODR}/officeDocument" Target="ppt/presentation.xml"/>'
            "</Relationships>")
    return _zip_bytes([("[Content_Types].xml", types), ("_rels/.rels", rels),
                       ("ppt/presentation.xml", pres),
                       ("ppt/_rels/presentation.xml.rels", pres_rels),
                       ("ppt/slideMasters/slideMaster1.xml", master),
                       ("ppt/slideMasters/_rels/slideMaster1.xml.rels", master_rels),
                       ("ppt/slideLayouts/slideLayout1.xml", layout),
                       ("ppt/slideLayouts/_rels/slideLayout1.xml.rels", layout_rels),
                       ("ppt/theme/theme1.xml", theme)] + files)


# ── Writing: LibreOffice text ────────────────────────────────────────────────

def _odf_spaces(t):
    # LibreOffice folds a run of spaces into one, so the extra ones are
    # written as <text:s/> marks.
    return re.sub(r"  +", lambda m: " " + (
        "<text:s/>" if len(m.group(0)) == 2
        else f'<text:s text:c="{len(m.group(0)) - 1}"/>'), t)


def _odf_escape(text):
    return _odf_spaces(_x(text)).replace("\t", "<text:tab/>")


def _odf_spans(text):
    lead = len(text) - len(text.lstrip(" "))
    out = []
    if lead:
        # Spaces at the very start of a paragraph would be dropped too.
        out.append("<text:s/>" if lead == 1 else f'<text:s text:c="{lead}"/>')
        text = text[lead:]
    for piece, bold, italic in _inline(text):
        t = _x(piece).replace("\t", "<text:tab/>")
        t = _odf_spaces(t)
        if bold:
            out.append(f'<text:span text:style-name="Bold">{t}</text:span>')
        elif italic:
            out.append(f'<text:span text:style-name="Italic">{t}</text:span>')
        else:
            out.append(t)
    return "".join(out)


def _write_odt(content, title):
    body, in_list = [], None
    for kind, level, text in _blocks(content):
        list_kind = kind if kind in ("bullet", "number") else None
        if in_list and list_kind != in_list:
            body.append("</text:list>")
            in_list = None
        if list_kind and not in_list:
            style = "BulletList" if list_kind == "bullet" else "NumberList"
            body.append(f'<text:list text:style-name="{style}">')
            in_list = list_kind
        if kind == "heading":
            body.append(f'<text:h text:style-name="Heading_20_{level}" '
                        f'text:outline-level="{level}">{_odf_spans(text)}</text:h>')
        elif list_kind:
            body.append(f"<text:list-item><text:p>{_odf_spans(text)}</text:p></text:list-item>")
        else:
            body.append(f"<text:p>{_odf_spans(text)}</text:p>")
    if in_list:
        body.append("</text:list>")
    NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
          'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
          'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
          'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
          'xmlns:dc="http://purl.org/dc/elements/1.1/" '
          'xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0"')
    sizes = {1: "16pt", 2: "14pt", 3: "13pt", 4: "12pt", 5: "12pt", 6: "12pt"}
    heading_styles = "".join(
        f'<style:style style:name="Heading_20_{n}" style:display-name="Heading {n}" '
        f'style:family="paragraph" style:default-outline-level="{n}">'
        f'<style:text-properties fo:font-size="{sizes[n]}" fo:font-weight="bold"/>'
        f"</style:style>" for n in range(1, 7))
    styles = (_XML_PLAIN + f'<office:document-styles {NS} office:version="1.2"><office:styles>'
              + heading_styles +
              '<style:style style:name="Bold" style:family="text"><style:text-properties fo:font-weight="bold"/></style:style>'
              '<style:style style:name="Italic" style:family="text"><style:text-properties fo:font-style="italic"/></style:style>'
              '<text:list-style style:name="BulletList"><text:list-level-style-bullet text:level="1" text:bullet-char="\u2022">'
              '<style:list-level-properties text:space-before="0.25in" text:min-label-width="0.25in"/>'
              '</text:list-level-style-bullet></text:list-style>'
              '<text:list-style style:name="NumberList"><text:list-level-style-number text:level="1" style:num-suffix="." style:num-format="1">'
              '<style:list-level-properties text:space-before="0.25in" text:min-label-width="0.25in"/>'
              '</text:list-level-style-number></text:list-style>'
              "</office:styles></office:document-styles>")
    content_xml = (_XML_PLAIN + f'<office:document-content {NS} office:version="1.2">'
                   "<office:body><office:text>" + "".join(body)
                   + "</office:text></office:body></office:document-content>")
    meta = (_XML_PLAIN + f'<office:document-meta {NS} office:version="1.2"><office:meta>'
            f"<dc:title>{_x(title)}</dc:title></office:meta></office:document-meta>")
    manifest = (_XML_PLAIN +
                '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">'
                '<manifest:file-entry manifest:full-path="/" manifest:version="1.2" manifest:media-type="application/vnd.oasis.opendocument.text"/>'
                '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
                '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>'
                '<manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>'
                "</manifest:manifest>")
    return _zip_bytes([("content.xml", content_xml), ("styles.xml", styles),
                       ("meta.xml", meta), ("META-INF/manifest.xml", manifest)],
                      stored_first=("mimetype", b"application/vnd.oasis.opendocument.text"))


# ── Writing: RTF ─────────────────────────────────────────────────────────────

def _rtf_escape(text):
    out = []
    for ch in text:
        o = ord(ch)
        if ch in "\\{}":
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\par\n")
        elif ch == "\t":
            out.append("\\tab ")
        elif o < 128:
            out.append(ch)
        else:
            # RTF counts in UTF-16 units, signed; a character past U+FFFF
            # is written as its two halves.
            b = ch.encode("utf-16-le")
            for i in range(0, len(b), 2):
                u = int.from_bytes(b[i:i + 2], "little")
                out.append("\\u%d?" % (u - 65536 if u > 32767 else u))
    return "".join(out)


def _write_rtf(content, title):
    sizes = {1: 32, 2: 28, 3: 26, 4: 24, 5: 24, 6: 24}
    paras = []
    number = 0
    for kind, level, text in _blocks(content):
        number = number + 1 if kind == "number" else 0
        runs = []
        for piece, bold, italic in _inline(text):
            r = _rtf_escape(piece)
            if bold:
                r = "{\\b " + r + "}"
            if italic:
                r = "{\\i " + r + "}"
            runs.append(r)
        body = "".join(runs)
        if kind == "heading":
            paras.append(f"{{\\pard\\outlinelevel{level - 1}\\sb240\\sa80\\b"
                         f"\\fs{sizes[level]} {body}\\par}}")
        elif kind == "bullet":
            paras.append(f"{{\\pard\\fi-360\\li720 \\bullet\\tab {body}\\par}}")
        elif kind == "number":
            paras.append(f"{{\\pard\\fi-360\\li720 {number}.\\tab {body}\\par}}")
        else:
            paras.append(f"{{\\pard {body}\\par}}")
    doc = ("{\\rtf1\\ansi\\ansicpg1252\\deff0\\uc1"
           "{\\fonttbl{\\f0\\fswiss Calibri;}}"
           "{\\info{\\title " + _rtf_escape(title) + "}}"
           "\\fs22\n" + "\n".join(paras) + "\n}")
    return doc.encode("ascii")


# ── Writing: EPUB ────────────────────────────────────────────────────────────

def _xhtml_inline(text):
    out = []
    for piece, bold, italic in _inline(text):
        t = _x(piece)
        if bold:
            t = f"<strong>{t}</strong>"
        if italic:
            t = f"<em>{t}</em>"
        out.append(t)
    return "".join(out)


def _xhtml_body(blocks):
    out, in_list = [], None
    for kind, level, text in blocks:
        list_kind = {"bullet": "ul", "number": "ol"}.get(kind)
        if in_list and list_kind != in_list:
            out.append(f"</{in_list}>")
            in_list = None
        if list_kind and not in_list:
            out.append(f"<{list_kind}>")
            in_list = list_kind
        if kind == "heading":
            out.append(f"<h{level}>{_xhtml_inline(text)}</h{level}>")
        elif list_kind:
            out.append(f"<li>{_xhtml_inline(text)}</li>")
        elif text.strip():
            out.append(f"<p>{_xhtml_inline(text)}</p>")
        else:
            out.append('<p class="gap">&#160;</p>')
    if in_list:
        out.append(f"</{in_list}>")
    return "\n".join(out)


def _write_epub(content, title):
    blocks = _blocks(content)
    # A new chapter starts at each top-level heading.
    chapters, cur = [], []
    for b in blocks:
        if b[0] == "heading" and b[1] == 1 and any(x[2].strip() for x in cur):
            chapters.append(cur)
            cur = []
        cur.append(b)
    if cur:
        chapters.append(cur)
    if not chapters:
        chapters = [[("para", 0, "")]]
    book_title = _title_of(blocks, title)
    ident = "urn:uuid:" + str(uuid.uuid4())
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    files, items, spine, nav = [], [], [], []
    for n, ch in enumerate(chapters, 1):
        ch_title = _title_of(ch, f"Part {n}")
        name = f"chapter{n}.xhtml"
        files.append((f"OEBPS/{name}",
                      _XML_PLAIN + "<!DOCTYPE html>\n"
                      '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">'
                      f"<head><title>{_x(ch_title)}</title>"
                      '<link rel="stylesheet" type="text/css" href="style.css"/></head>'
                      f"<body>\n{_xhtml_body(ch)}\n</body></html>"))
        items.append(f'<item id="c{n}" href="{name}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="c{n}"/>')
        nav.append(f'<li><a href="{name}">{_x(ch_title)}</a></li>')
    files.append(("OEBPS/nav.xhtml",
                  _XML_PLAIN + "<!DOCTYPE html>\n"
                  '<html xmlns="http://www.w3.org/1999/xhtml" '
                  'xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="en" lang="en">'
                  "<head><title>Contents</title></head><body>"
                  '<nav epub:type="toc" id="toc"><h1>Contents</h1><ol>'
                  + "".join(nav) + "</ol></nav></body></html>"))
    files.append(("OEBPS/style.css", "p { margin: 0; }\n"))
    opf = (_XML_PLAIN +
           '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
           f'<dc:identifier id="id">{ident}</dc:identifier>'
           f"<dc:title>{_x(book_title)}</dc:title><dc:language>en</dc:language>"
           f'<meta property="dcterms:modified">{now}</meta></metadata><manifest>'
           '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
           '<item id="css" href="style.css" media-type="text/css"/>'
           + "".join(items) + "</manifest><spine>" + "".join(spine) + "</spine></package>")
    files.append(("OEBPS/content.opf", opf))
    container = (_XML_PLAIN +
                 '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                 '<rootfiles><rootfile full-path="OEBPS/content.opf" '
                 'media-type="application/oebps-package+xml"/></rootfiles></container>')
    return _zip_bytes([("META-INF/container.xml", container)] + files,
                      stored_first=("mimetype", b"application/epub+zip"))


_WRITERS = {".docx": _write_docx, ".xlsx": _write_xlsx, ".pptx": _write_pptx,
            ".odt": _write_odt, ".rtf": _write_rtf, ".epub": _write_epub}


def build_document(path, content):
    """The bytes of a new document at `path` (chosen by its ending), made
    from the kin's text. Raises DocumentError for an ending that can't be
    written."""
    ext = Path(path).suffix.lower()
    writer = _WRITERS.get(ext)
    if writer is None:
        raise DocumentError(f"Hearthkin can't write {ext} files.")
    return writer(content, Path(path).stem)


# ── Editing: changing words in place ─────────────────────────────────────────
#
# Each format has "paragraphs" (a Word <w:p>, a slide's <a:p>, a LibreOffice
# <text:p>, a spreadsheet's text cell, a book's <p>), and inside each, the
# runs of words a reader sees. An edit finds old_string inside ONE paragraph's
# words, then changes only those runs' text in the XML. Everything around
# them -- tags, styles, pictures -- stays byte for byte.

class _Para:
    """One paragraph: where its words sit in the XML, and the words."""

    def __init__(self, start, end, segs):
        self.start, self.end = start, end
        self.segs = segs        # [(raw_start, raw_end, text)]
        self.text = "".join(t for _s, _e, t in segs)


_PART_SPECS = {
    # kind: (which parts, paragraph pattern, words pattern)
    "docx": (r"word/(document|footnotes|endnotes|comments|header\d*|footer\d*)\.xml$",
             _W_PARA_RE, re.compile(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", re.S)),
    "pptx": (r"ppt/(slides/slide|notesSlides/notesSlide)\d+\.xml$",
             _A_PARA_RE, re.compile(r"<a:t(?:\s[^>]*)?>(.*?)</a:t>", re.S)),
    "xlsx": (r"xl/(sharedStrings|worksheets/sheet\d+)\.xml$",
             re.compile(r"<si>.*?</si>|<is>.*?</is>", re.S),
             re.compile(r"<t(?:\s[^>]*)?>(.*?)</t>", re.S)),
    # In LibreOffice files a space can be a <text:s/> mark and a tab a
    # <text:tab/>; those count as words too (see _ODF_MARKS).
    "odt": (r"content\.xml$",
            re.compile(r"<text:(p|h)\b(?:\s[^>]*)?(?<!/)>(?:(?!<text:(?:p|h)\b).)*?</text:\1>", re.S),
            re.compile(r"(?<=>)([^<]+)(?=<)|(<text:s(?:\s+text:c=\"(\d+)\")?\s*/>)"
                       r"|(<text:tab\s*/>)|(<text:line-break\s*/>)", re.S)),
    "epub": (r"\.x?html?$",
             re.compile(r"<(p|h[1-6]|li|td|th|dt|dd|pre|figcaption)\b[^>]*>"
                        r"(?:(?!<(?:p|h[1-6]|li)\b).)*?</\1>", re.S),
             re.compile(r"(?<=>)([^<]+)(?=<)", re.S)),
}
_PART_SPECS["ods"] = _PART_SPECS["odt"]
_PART_SPECS["odp"] = _PART_SPECS["odt"]


def _paragraphs(xml, para_re, text_re):
    out = []
    for p in para_re.finditer(xml):
        segs = []
        for m in text_re.finditer(xml, p.start(), p.end()):
            if m.group(1) is not None:
                s, e = m.span(1)
                segs.append((s, e, _unx(m.group(1))))
            elif m.lastindex and m.lastindex >= 2:
                # A LibreOffice space, tab or line-break mark: one or more
                # characters a reader sees, held as a tag. Changing it
                # replaces the tag with the new words.
                s, e = m.span()
                if m.group(2):
                    segs.append((s, e, " " * int(m.group(3) or 1)))
                elif m.group(4):
                    segs.append((s, e, "\t"))
                else:
                    segs.append((s, e, "\n"))
        out.append(_Para(p.start(), p.end(), segs))
    return out


def _replace_range(segs, a, b, new_text, escape):
    """Raw edits [(raw_start, raw_end, replacement)] that turn characters
    a..b of a paragraph's words into `new_text`. The new words go into the
    run where the first changed character sits (so they take its look);
    the rest of the changed characters are cut from their runs. None when
    there's no run to put words in."""
    spans = []
    pos = 0
    for s, e, text in segs:
        spans.append((pos, pos + len(text), s, e, text))
        pos += len(text)
    home = next((i for i, sp in enumerate(spans) if sp[0] <= a < sp[1]), None)
    if home is None:
        home = next((i for i in range(len(spans) - 1, -1, -1)
                     if spans[i][1] == a), None)
    if home is None:
        return None
    edits = []
    for i, (sa, sb, s, e, text) in enumerate(spans):
        lo, hi = max(a, sa), min(b, sb)
        if i == home:
            new = text[:a - sa] + new_text + text[max(hi, a) - sa:]
        elif lo < hi:
            new = text[:lo - sa] + text[hi - sa:]
        else:
            continue
        if new != text:
            edits.append((s, e, escape(new)))
    return edits


def _apply(xml, edits, fix_open=None):
    out = []
    pos = 0
    for s, e, rep in sorted(edits):
        before = xml[pos:s]
        if fix_open:
            before = fix_open(before, rep)
        out.append(before)
        out.append(rep)
        pos = e
    out.append(xml[pos:])
    return "".join(out)


def _w_fix_open(prefix, rep):
    # Words with a space at either end need Word's xml:space="preserve" on
    # their <w:t>, or Word drops the space.
    if prefix.endswith("<w:t>") and (rep[:1].isspace() or rep[-1:].isspace()):
        return prefix[:-5] + '<w:t xml:space="preserve">'
    return prefix


_MD_MARK_RE = re.compile(r"^(?:#{1,6}\s+|[-*\u2022]\s+|\d+[.)]\s+|\|\s*)", re.M)


def _strip_marks(s):
    """old_string without the marks a kin writes but a document doesn't hold
    as words: "# " on a heading, "- " on a list item, and **bold** /
    *italic*. Only tried after the text as given wasn't found, so a document
    with a real asterisk in it is matched as written first."""
    s = _MD_MARK_RE.sub("", s)
    return "".join(piece for piece, _b, _i in _inline(s))


def _edit_zip(data, kind, old, new):
    parts_re, para_re, text_re = _PART_SPECS[kind]
    with zipfile.ZipFile(io.BytesIO(data)) as zin:
        infos = zin.infolist()
        bodies = {info.filename: zin.read(info.filename) for info in infos}
    names = [i.filename for i in infos if re.search(parts_re, i.filename)]
    xmls = {n: bodies[n].decode("utf-8") for n in names}

    def matches(target):
        hits = []
        for n in names:
            for para in _paragraphs(xmls[n], para_re, text_re):
                i = para.text.find(target)
                while i != -1:
                    hits.append((n, para, i))
                    i = para.text.find(target, i + 1)
        return hits

    hits = matches(old)
    if not hits:
        bare = _strip_marks(old)
        if bare and bare != old:
            hits = matches(bare)
            if hits:
                old, new = bare, _strip_marks(new)
    if not hits:
        if "\n" in old:
            raise DocumentError(
                "that text wasn't found inside a single paragraph. In a "
                "document, change one paragraph at a time: old_string has to "
                "sit within one paragraph (no line breaks in it), though "
                "new_string may have line breaks to make new paragraphs. "
                "Nothing was changed.")
        return None, 0
    if len(hits) > 1:
        return None, len(hits)
    name, para, i = hits[0]
    xml = xmls[name]
    fix = _w_fix_open if kind == "docx" else None
    esc = _odf_escape if kind in ("odt", "ods", "odp") else _x
    lines = new.split("\n")
    if len(lines) == 1:
        edits = _replace_range(para.segs, i, i + len(old), new, esc)
        if edits is None:
            raise DocumentError("couldn't place the new words. Nothing was changed.")
        new_xml = _apply(xml, edits, fix)
    else:
        if kind == "xlsx":
            raise DocumentError("a spreadsheet cell's words can't be split into "
                                "new paragraphs; keep new_string on one line. "
                                "Nothing was changed.")
        # New lines become new paragraphs, each a copy of this one (same
        # style, same look) carrying its own words.
        p_xml = xml[para.start:para.end]
        local = [(s - para.start, e - para.start, t) for s, e, t in para.segs]
        whole = len(para.text)
        built = [_apply(p_xml, _replace_range(local, i, whole, lines[0], esc), fix)]
        for mid in lines[1:-1]:
            built.append(_apply(p_xml, _replace_range(local, 0, whole, mid, esc), fix))
        built.append(_apply(p_xml, _replace_range(local, 0, i + len(old), lines[-1], esc), fix))
        new_xml = xml[:para.start] + "".join(built) + xml[para.end:]
    # Rebuild the zip: every member copied exactly, only the changed part
    # rewritten, in the same order with the same compression.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zout:
        for info in infos:
            body = new_xml.encode("utf-8") if info.filename == name else bodies[info.filename]
            zout.writestr(info, body, compress_type=info.compress_type)
    return buf.getvalue(), 1


def _edit_rtf(data, old, new):
    raw = _rtf_raw(data)
    chars = list(_rtf_chars(raw))
    text = "".join(c for c, _s, _e in chars)
    # Where each character of the reader's text sits in the file.
    spans = []
    for c, s, e in chars:
        spans.extend([(s, e)] * len(c))

    def find(target):
        hits = []
        i = text.find(target)
        while i != -1:
            hits.append(i)
            i = text.find(target, i + 1)
        return hits

    hits = find(old)
    if not hits:
        bare = _strip_marks(old)
        if bare and bare != old:
            hits = find(bare)
            if hits:
                old, new = bare, _strip_marks(new)
    if not hits:
        return None, 0
    if len(hits) > 1:
        return None, len(hits)
    a = hits[0]
    b = a + len(old)
    insert_at = spans[a][0]
    cut = sorted({spans[k] for k in range(a, b)})
    rep = _rtf_escape(new).replace("\\par\n", "\\par ")
    # Words placed right after a control word like \ql need a space between,
    # or they'd be read as part of its name.
    if rep and re.search(r"\\[a-zA-Z]+-?\d*$", raw[:insert_at]) and (
            rep[0].isalnum() or rep[0] == "-"):
        rep = " " + rep
    out = []
    pos = 0
    for s, e in cut:
        out.append(raw[pos:s])
        if s == insert_at:
            out.append(rep)
        pos = e
    out.append(raw[pos:])
    return "".join(out).encode("latin-1"), 1


def edit_document(data, kind, old, new):
    """(new_bytes, count): count 1 means changed; 0 means not found; more
    than 1 means found that many times and nothing changed. Raises
    DocumentError when the change can't be made safely."""
    if kind == "rtf":
        return _edit_rtf(data, old, new)
    if kind in _PART_SPECS:
        return _edit_zip(data, kind, old, new)
    raise DocumentError(f"changing the words inside a {describe(kind)} isn't "
                        "something Hearthkin can do. Nothing was changed.")
