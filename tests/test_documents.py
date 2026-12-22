# SPDX-License-Identifier: CC0-1.0
"""Documents: reading, writing and changing them (4 Dec 2026).

The person asked for kin to read their books, spreadsheets, slides, PDFs and
their own braille notetaker writing, and to write and change documents too. Before,
only plain text and .docx gave real words; an EPUB came back as binary
garbage, and writing "letter.docx" made a plain text file Word called damaged.

Pinned here, through the real tools (read_file, write_file, edit_file,
find_text) and the upload path, on pretend files in a scratch folder:

  * every kind the tools write reads back as the words written;
  * a file is what its bytes say: RTF named ".doc" (a braille notetaker's habit)
    reads, searches and edits; a real pre-2007 .doc, a damaged .docx and a
    scanned PDF each get a clear reason, never garbage;
  * PDF, EPUB (in reading order), Excel (shared strings, numbers, sheets) and
    PowerPoint read as their words;
  * editing changes the words and NOTHING ELSE: every other part of the file
    comes out byte for byte, bold stays bold, a change across runs works,
    new lines become new paragraphs that look like the old one, and a miss
    or a double match changes nothing;
  * an existing document is never replaced whole by a kin, a PDF is never
    written, and a copy goes to backups before an edit;
  * a book sent as an upload is saved so the kin can read on.

Run: python tests/test_documents.py
"""

import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="documents-")

from tools import _documents as D  # noqa: E402
from tools._read_ledger import ReadLedger  # noqa: E402
from tools.read_file import read_file  # noqa: E402
from tools.write_file import write_file  # noqa: E402
from tools.edit_file import edit_file  # noqa: E402
from tools.find_text import find_text  # noqa: E402
import reading_bridge  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:600])
        _fails.append(label)


def words(result):
    """read_file's words, without its footer."""
    return result.split("\n\n[read_file:")[0]


KIN = "doc-kin"
work = Path(tempfile.mkdtemp(prefix="docs-work-"))

# ── Writing, and reading back ───────────────────────────────────────────────
POEM = ("# Morning\n\nThe light came early,\n  softer than I thought.\n\n"
        "- **bread** on the sill\n- *tea* going cold\n1. first\n2. second\n"
        "Café, an em dash — and a heart ❤.")
for ext in (".docx", ".odt", ".rtf", ".epub"):
    p = work / ("poem" + ext)
    led = ReadLedger()
    r = write_file(str(p), POEM, agent_name=KIN, read_ledger=led)
    check(f"{ext}: write_file makes a document", r.startswith("write_file: made a"), r)
    got = words(read_file(str(p)))
    for piece in ("Morning", "The light came early,", "softer than I thought.",
                  "bread on the sill", "tea going cold", "first", "second",
                  "Café, an em dash — and a heart ❤."):
        if piece not in got:
            check(f"{ext}: reads back every line ({piece!r})", False, got)
            break
    else:
        check(f"{ext}: reads back every line, accents and symbols too", True)
    check(f"{ext}: no ** or * marks left in the words",
          "**" not in got and "*tea*" not in got, got)

got = words(read_file(str(work / "poem.docx")))
check(".docx: the heading reads as a heading and the bullets as a list",
      "# Morning" in got and "- bread on the sill" in got, got)
check(".docx: the poem's indent and blank line are kept",
      "  softer than I thought." in got and "\n\n" in got, got)
check(".odt: indent kept through LibreOffice's space marks",
      "  softer than I thought." in words(read_file(str(work / "poem.odt"))))
with zipfile.ZipFile(work / "poem.epub") as z:
    first = z.infolist()[0]
    check(".epub: 'mimetype' comes first and uncompressed, as readers need",
          first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED)

SLIDES = "# Plan\n- one\n- two\n# Next\nA line"
r = write_file(str(work / "talk.pptx"), SLIDES, agent_name=KIN, read_ledger=ReadLedger())
got = words(read_file(str(work / "talk.pptx")))
check(".pptx: a slide for each heading, its points under it",
      "# Slide 1\n## Plan\n- one\n- two" in got and "# Slide 2\n## Next" in got, got)

SHEET = '# Sheet: Money\nName,Amount\nRent,359\nCode,007\nNote,"has, a comma"\n# Sheet: Two\nx,1.5'
r = write_file(str(work / "money.xlsx"), SHEET, agent_name=KIN, read_ledger=ReadLedger())
got = words(read_file(str(work / "money.xlsx")))
check(".xlsx: sheets, rows and a quoted comma come back",
      "# Sheet: Money\nName,Amount\nRent,359" in got and '"has, a comma"' in got
      and "# Sheet: Two\nx,1.5" in got, got)
with zipfile.ZipFile(work / "money.xlsx") as z:
    sheet1 = z.read("xl/worksheets/sheet1.xml").decode()
check(".xlsx: 359 is a real number, 007 keeps its zeros as words",
      '<c r="B2"><v>359</v></c>' in sheet1 and "007</t>" in sheet1, sheet1[:400])

r = write_file(str(work / "nope.pdf"), "hi", agent_name=KIN, read_ledger=ReadLedger())
check("a PDF is never written; it says what to make instead",
      "can't make a .pdf" in r and not (work / "nope.pdf").exists(), r)

# ── An existing document is never replaced whole ─────────────────────────────
led = ReadLedger()
before = (work / "poem.docx").read_bytes()
read_file(str(work / "poem.docx"), read_ledger=led)
r = write_file(str(work / "poem.docx"), "just this", agent_name=KIN, read_ledger=led)
check("an existing document read this turn still can't be replaced whole",
      "refused" in r and (work / "poem.docx").read_bytes() == before, r)
led = ReadLedger()
write_file(str(work / "fresh.docx"), "one", agent_name=KIN, read_ledger=led)
r = write_file(str(work / "fresh.docx"), "two", agent_name=KIN, read_ledger=led)
check("a document the kin made this turn can be written again",
      r.startswith("write_file: made a") and "two" in words(read_file(str(work / "fresh.docx"))), r)

# ── What a file is comes from its bytes ──────────────────────────────────────
BN = (b"{\\rtf1\\ansi\\ansicpg1252\\deff0\\deftab720 \\margl1440\\margr1440 "
      b"Snowfall, made-up test words. 3 stanzas\\par\\ql \\par\\ql 1.  "
      b"The kettle sings, the window\\'92s pale.\\par\\ql \\par\\ql the "
      b"porch light waits for no one.}")
bn = work / "writings" / "snow.doc"
bn.parent.mkdir()
bn.write_bytes(BN)
got = words(read_file(str(bn)))
check("a braille notetaker's RTF named .doc reads as its words, apostrophe and all",
      got.startswith("Snowfall, made-up test words.")
      and "The kettle sings, the window’s pale." in got and "\\par" not in got, got)
found = find_text("porch light", path=str(work / "writings"))
check("search finds words inside it", "snow.doc" in found and "porch light" in found, found)

legacy = work / "old.doc"
legacy.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600)
r = read_file(str(legacy))
check("a real pre-2007 .doc gets a clear reason", "before 2007" in r and "\x00" not in r, r)
bad = work / "broken.docx"
bad.write_bytes(b"this was never a Word document")
r = read_file(str(bad))
check("a damaged .docx says so instead of reading as text",
      "not a valid .docx" in r and "never a Word" not in r, r)
pic = work / "photo.jpg"
pic.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF" + bytes(range(256)) * 4)
r = read_file(str(pic))
check("a picture gets 'no words here', not garbage", "no words to read" in r, r)


# ── PDF ─────────────────────────────────────────────────────────────────────
def make_pdf(pages):
    """A small real PDF with one line of text on each page (or none)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None,
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        stream = (f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET" if text else "").encode()
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream.decode()}\nendstream")
        content_no = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_no} 0 R >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out = b"%PDF-1.4\n"
    offsets = []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return out


(work / "notes.pdf").write_bytes(make_pdf(["Hello from page one", "And page two"]))
got = words(read_file(str(work / "notes.pdf")))
check("PDF: each page's words, under its page number",
      "# Page 1\nHello from page one" in got and "# Page 2\nAnd page two" in got, got)
(work / "scan.pdf").write_bytes(make_pdf(["", ""]))
r = read_file(str(work / "scan.pdf"))
check("a PDF with no words in it is called what it most likely is, a scan",
      "scan" in r and "2 page" in r, r)


# ── EPUB someone else made: reading order, locks ─────────────────────────────
def make_epub(chapters, order, locked=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<container><rootfiles><rootfile full-path="book/pkg.opf"/>'
                   '</rootfiles></container>')
        items = "".join(f'<item id="{k}" href="text/{k}.html" '
                        f'media-type="application/xhtml+xml"/>' for k in chapters)
        spine = "".join(f'<itemref idref="{k}"/>' for k in order)
        z.writestr("book/pkg.opf",
                   '<package><metadata><dc:title>Test Book</dc:title>'
                   '<dc:creator>Nobody</dc:creator></metadata>'
                   f'<manifest>{items}</manifest><spine>{spine}</spine></package>')
        for k, body in chapters.items():
            z.writestr(f"book/text/{k}.html", f"<html><body>{body}</body></html>")
        if locked:
            z.writestr("META-INF/encryption.xml",
                       '<encryption><EncryptedData><CipherData/></EncryptedData></encryption>')
    return buf.getvalue()


(work / "book.epub").write_bytes(make_epub(
    {"b": "<h1>Two</h1><p>Second chapter.</p>", "a": "<h1>One</h1><p>First &amp; best.</p>"},
    ["a", "b"]))
got = words(read_file(str(work / "book.epub")))
check("EPUB: title, author, then chapters in reading order, not file order",
      got.startswith("Title: Test Book\nBy: Nobody")
      and got.index("# One") < got.index("# Two") and "First & best." in got, got)
(work / "locked.epub").write_bytes(make_epub({"a": "<p>x</p>"}, ["a"], locked=True))
check("a copy-protected EPUB says it's locked",
      "locked" in read_file(str(work / "locked.epub")))


# ── A Word document someone else made: editing keeps everything else ────────
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
DOC_XML = (f'<?xml version="1.0"?><w:document {W}><w:body>'
           '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Letters home</w:t></w:r></w:p>'
           '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:t xml:space="preserve">Dear </w:t></w:r>'
           '<w:r><w:rPr><w:b/></w:rPr><w:t>Morgan</w:t></w:r><w:r><w:t>, the snow came.</w:t></w:r></w:p>'
           '<w:p><w:r><w:t>Same line twice.</w:t></w:r></w:p>'
           '<w:p><w:r><w:t>Same line twice.</w:t></w:r></w:p>'
           '<w:p><w:r><w:drawing>PICTURE-STAYS</w:drawing></w:r></w:p>'
           '</w:body></w:document>')
STYLES = (f'<w:styles {W}><w:style w:styleId="Heading1"><w:pPr><w:outlineLvl w:val="0"/>'
          '</w:pPr></w:style><w:style w:styleId="Odd">ODD-STYLE-STAYS</w:style></w:styles>')
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("[Content_Types].xml", "<Types/>")
    z.writestr("word/document.xml", DOC_XML)
    z.writestr("word/styles.xml", STYLES)
    z.writestr("word/media/image1.png", bytes(range(200)))
    z.writestr("customXml/item1.xml", "<anything-else/>")
letters = work / "letters.docx"
letters.write_bytes(buf.getvalue())

got = words(read_file(str(letters)))
check("someone else's .docx: heading from its style, words across runs joined",
      "# Letters home" in got and "Dear Morgan, the snow came." in got, got)


def parts(path):
    with zipfile.ZipFile(path) as z:
        return {i.filename: z.read(i.filename) for i in z.infolist()}


before = parts(letters)
r = edit_file(str(letters), "Morgan, the snow", "Sam, the first snow",
              agent_name=KIN, read_ledger=ReadLedger())
after = parts(letters)
check("edit across runs lands", r.startswith("edit_file: changed the words"), r)
check("every other part of the file is byte for byte the same",
      [n for n in before if n != "word/document.xml" and before[n] != after.get(n)] == []
      and list(before) == list(after))
doc = after["word/document.xml"].decode()
check("the words changed where they sat, in the bold run",
      "<w:b/></w:rPr><w:t>Sam, the first snow</w:t>" in doc
      and "> came.</w:t>" in doc, doc)
check("everything in the document part around the words is untouched",
      doc.replace("Sam, the first snow", "Morgan").replace("<w:t> came.</w:t>",
                                                           "<w:t>, the snow came.</w:t>")
      .replace('<w:t xml:space="preserve"> came.</w:t>', "<w:t>, the snow came.</w:t>")
      == DOC_XML, doc)
check("a space at the edge of a run keeps Word's preserve mark",
      '<w:t xml:space="preserve"> came.</w:t>' in doc, doc)
check("a copy of the original went to backups",
      "backup" in r.lower() or any((Path(os.environ["HEARTHKIN_HOME"]) / "kin" / KIN
                                    / "backups" / "files").glob("*.bak")), r)

before = letters.read_bytes()
r = edit_file(str(letters), "Same line twice.", "x", agent_name=KIN, read_ledger=ReadLedger())
check("a double match changes nothing and says how many",
      "appears 2x" in r and letters.read_bytes() == before, r)
r = edit_file(str(letters), "not in there at all", "x", agent_name=KIN, read_ledger=ReadLedger())
check("a miss changes nothing", "not found" in r and letters.read_bytes() == before, r)
r = edit_file(str(letters), "# Letters home", "## Letters from home",
              agent_name=KIN, read_ledger=ReadLedger())
check("the '# ' read_file shows on a heading can be left in old_string",
      "# Letters from home" in words(read_file(str(letters))), r)
r = edit_file(str(letters), "Letters from home", "Letters home\nA second line\nA third",
              agent_name=KIN, read_ledger=ReadLedger())
doc = parts(letters)["word/document.xml"].decode()
check("new lines become new paragraphs that look like the one changed",
      doc.count('<w:pStyle w:val="Heading1"/>') == 3
      and "# A second line" in words(read_file(str(letters))), doc[:500])
check("...and the picture is still there", "PICTURE-STAYS" in doc)

# ── Editing the other kinds ─────────────────────────────────────────────────
for name, old, new in (("poem.odt", "softer than", "gentler than"),
                       ("poem.rtf", "softer than", "gentler than"),
                       ("poem.epub", "softer than", "gentler than"),
                       ("talk.pptx", "two", "three"),
                       ("money.xlsx", "Rent", "Rent paid")):
    p = work / name
    r = edit_file(str(p), old, new, agent_name=KIN, read_ledger=ReadLedger())
    got = words(read_file(str(p)))
    check(f"{name}: edit lands and reads back", new in got and old + " " not in got.replace(new, ""), (r, got))
r = edit_file(str(bn), "porch light waits", "porch light still waits",
              agent_name=KIN, read_ledger=ReadLedger())
raw = bn.read_bytes()
check("the braille notetaker RTF edits in place, its codes kept",
      b"porch light still waits" in raw and raw.startswith(b"{\\rtf1\\ansi\\ansicpg1252")
      and b"\\'92" in raw, raw)
r = edit_file(str(work / "notes.pdf"), "Hello", "Hi", agent_name=KIN, read_ledger=ReadLedger())
check("a PDF's words can't be changed, and it says so", "can't be changed" in r, r)

# ── Search across documents ─────────────────────────────────────────────────
found = find_text("snow", path=str(work))
check("search looks inside Word, RTF-as-.doc and the rest",
      "letters.docx" in found and "snow.doc" in found, found)
found = find_text("page two", path=str(work))
check("search looks inside PDFs", "notes.pdf" in found, found)

# ── Uploads ─────────────────────────────────────────────────────────────────
big = D.build_document("long.epub", "# Long\n" + "\n".join(
    f"Line {n} of a long book." for n in range(20000)))
block = reading_bridge.build_attachment_context_block([("long.epub", big)], KIN)
saved = Path(os.environ["HEARTHKIN_HOME"]) / "kin" / KIN / "attachments" / "long.epub"
check("a book sent as an upload: the beginning, and where the whole is saved",
      "Line 1 of a long book." in block and str(saved) in block and saved.exists()
      and "Line 19999" not in block, block[-400:])
ok, txt = reading_bridge.decode_attachment((work / "poem.docx").read_bytes(), "poem.docx")
check("an uploaded document reads as its words", ok and "The light came early," in txt)
_long = b"A line of plain text.\n" * 20000
block = reading_bridge.build_attachment_context_block([("diary.txt", _long)], KIN)
kept = Path(os.environ["HEARTHKIN_HOME"]) / "kin" / KIN / "attachments" / "diary.txt"
check("a long plain text upload is kept and read on with, like a book",
      "A line of plain text." in block and str(kept) in block
      and kept.read_bytes() == _long and len(block) < 60000)

print()
if _fails:
    print(f"test_documents: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_documents: all checks passed")
