# SPDX-License-Identifier: CC0-1.0
"""find_text searches big conversation files, and never calls an unsearched
file "not found".

WHY. 19 Dec 2026: a kin's conversation.jsonl reached 55 MB after a history
import, over find_text's size limit. Every search of it came back
'"..." was not found', with "1 file was too big" on a second line. The kin
was checking its own record before quoting its person, as it had just been
asked to, and the first line told it the words weren't there.

WHAT IT CHECKS (with the size limit shrunk, so no test file has to be big):
  * a conversation over the limit is searched, a line at a time, and its
    matches come back newest first, with who said them;
  * a notes file over the limit is searched too;
  * a document over the limit, which can't be read in pieces, says it
    couldn't be searched and why, and never says "not found";
  * searching a folder says how many files were searched and names the ones
    that couldn't be, so "not found" there is honest about what it covers.

No pytest. Plain checks, a summary line, exit 1 on any failure.
Run:  python tests/test_find_text_big_files.py
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="hearthkin-findbig-")

import importlib  # noqa: E402
importlib.import_module("tools.find_text")  # noqa: E402
ft = sys.modules["tools.find_text"]  # the file, not the function of the same name

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label
          + ((" — " + detail) if detail and not cond else ""))
    if not cond:
        _fails.append(label)


folder = tempfile.mkdtemp(prefix="hearthkin-findbig-files-")
conv = os.path.join(folder, "conversation.jsonl")
with open(conv, "w", encoding="utf-8") as f:
    for i in range(400):
        f.write(json.dumps({"role": "user" if i % 2 == 0 else "assistant",
                            "content": f"line number {i} about nothing much",
                            "ts": f"2026-06-{1 + i % 28:02d}T10:00:00"}) + "\n")
    f.write(json.dumps({"role": "user", "ts": "2026-06-10T07:32:00",
                        "content": "a multiplier is a dyscalculia accessibility problem"}) + "\n")
    f.write(json.dumps({"role": "user", "ts": "2026-12-19T09:00:00",
                        "content": "and dyscalculia again, later"}) + "\n")
notes = os.path.join(folder, "notes.md")
with open(notes, "w", encoding="utf-8") as f:
    f.write("# Notes\n\n" + "filler line\n" * 500 + "the ramp across the suite\n")
doc = os.path.join(folder, "big.docx")
with open(doc, "wb") as f:
    f.write(b"PK\x03\x04" + b"\0" * 5000)

ft._MAX_FILE_BYTES = 2000        # every file above is over it now
for path in (conv, notes, doc):
    assert os.path.getsize(path) > ft._MAX_FILE_BYTES, path

out = ft.find_text("dyscalculia", conv, agent_name="Wren")
check("a conversation over the limit is searched", "2 match" in out, out)
check("...newest first", out.find("later") < out.find("multiplier"), out)
check("...and never reported as not found", "not found" not in out, out)

out = ft.find_text("ramp across", notes, agent_name="Wren")
check("a notes file over the limit is searched", "1 match" in out, out)

out = ft.find_text("anything", doc, agent_name="Wren")
check("a document too big to read says it couldn't be searched",
      "couldn't search" in out and "too big" in out, out)
check("...and never says \"not found\" as if it had looked",
      "was not found" not in out, out)

out = ft.find_text("nowhere at all", folder, agent_name="Wren")
check("a folder search says how many files it searched",
      "2 text files searched" in out, out)
check("...and names the one it couldn't, and why",
      "big.docx (too big to search)" in out, out)
check("...so 'not found' is honest about what it covers",
      "may be in one of those" in out, out)

if _fails:
    print(f"\ntest_find_text_big_files: {len(_fails)} FAILED")
    sys.exit(1)
print("\ntest_find_text_big_files: all checks passed")
