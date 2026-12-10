# SPDX-License-Identifier: CC0-1.0
"""find_text: Find, as in a word processor, for kin (1 Dec 2026).

A kin handed a file could read it but not search it, so a kin asked to check
whether another kin had said something turned on exec, which searched far
wider than asked and came back with noise. Pinned, through the same
load_tools a kin's turn uses:

  * it finds a phrase in a file handed to the kin by absolute path, with the
    line number, and says how many matches there were;
  * whole_word finds "age" and not "message"; match_case works;
  * in a conversation file it says who said each match, and when;
  * a folder search covers text files inside it and skips the rest;
  * the cap shows a few and still reports the true total;
  * on a fenced surface (Telegram, wake-ups) it reaches what read_file
    reaches: its own folder and the kin inbox, never an absolute path
    elsewhere; and the model can't switch the fence off;
  * it never changes a file.

Run: python tests/test_find_text.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="findtext-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import tools as kin_tools  # noqa: E402
from tools import _buckets  # noqa: E402
import hearthkin_cron as hc  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + detail.replace("\n", "\n     "))
        _fails.append(label)


KIN = "Sorrel"
d = kin_dir(KIN)
(d / "memory").mkdir(parents=True, exist_ok=True)
(d / "memory" / "letters.md").write_text(
    "First line.\n## 2026-12-01 14:01, Kimi to Aethelred\n"
    "You're three days old and you already know.\n"
    "A message about the page.\n", encoding="utf-8")
(d / "picture.png").write_bytes(b"\x89PNG three days old \x00\x01")
rows = [
    {"role": "user", "content": "How old is he?", "ts": "2026-11-30T20:00:00"},
    {"role": "assistant", "content": "He's three days old.", "ts": "2026-11-30T20:01:00"},
    {"role": "user", "content": [{"type": "text", "text": "And you are nine days old."}],
     "sender_name": "Morgan", "ts": "2026-11-30T20:02:00"},
]
(d / "conversation.jsonl").write_text(
    "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
(d.parent / "inbox.md").write_text("## From Kimi\nThree days old.\n", encoding="utf-8")

outside = Path(tempfile.mkdtemp(prefix="handed-")) / "handed.txt"
lines = [f"line {i}" for i in range(1, 101)]
lines[41] = "The phrase we want is here."
for i in range(60, 100):
    lines[i] = f"age {i} and more age"
outside.write_text("\n".join(lines), encoding="utf-8")
before = outside.read_bytes()


def tool(confine=False):
    schemas, ex = kin_tools.load_tools(
        ["find_text"], context={"agent_name": KIN, "confine_paths": confine})
    return schemas, ex["find_text"]


schemas, find = tool()
props = schemas[0]["function"]["parameters"]["properties"]
check("the kin sees text, path and the two options, not the fence",
      {"text", "path", "whole_word", "match_case"} <= set(props)
      and "confine_paths" not in props and "agent_name" not in props,
      str(sorted(props)))
check("it's in the read-only group, and not kept off wake-ups or heartbeats",
      "find_text" in _buckets._READ and "find_text" not in hc._CRON_TOOL_DENYLIST)

r = find({"text": "phrase we want", "path": str(outside)})
check("finds a phrase in a file handed over by its full path, with its line",
      "handed.txt:42: The phrase we want is here." in r and "1 match" in r, r)

r = find({"text": "age", "path": str(outside), "whole_word": True})
check("the cap shows 30 lines and still says how many there were in all",
      r.count("\nhanded.txt:") == 30 and "80 matches on 40 lines" in r
      and "showing the first 30 of 40 lines" in r, r[:300] + "..." + r[-300:])
check("a line that matches twice is shown once, saying so",
      "handed.txt:61: age 60 and more age [2 times on this line]" in r, r[:400])

r = find({"text": "age", "path": "memory/letters.md", "whole_word": True})
check("whole_word finds 'age' but not 'message' or 'page'",
      "not found" in r, r)
r = find({"text": "age", "path": "memory/letters.md"})
check("...and without it, 'age' inside 'message' and 'page' counts",
      "2 matches" in r, r)
r = find({"text": "first LINE", "path": "memory/letters.md", "match_case": True})
check("match_case keeps upper and lower case apart", "not found" in r, r)

r = find({"text": "days old", "path": "conversation.jsonl"})
check("in a conversation it says who said it, and when",
      "(you, 2026-11-30 20:01)" in r and "(Morgan, 2026-11-30 20:02)" in r
      and "\"role\"" not in r, r)

r = find({"text": "three days old"})
check("a folder search covers its text files and skips the picture",
      "memory/letters.md:3" in r and "conversation.jsonl:2" in r
      and "picture.png" not in r, r)

_s, fenced = tool(confine=True)
r = fenced({"text": "phrase", "path": str(outside)})
check("fenced: a file outside the kin's folder is refused", "phrase we want" not in r
      and r.startswith("find_text:"), r)
r = fenced({"text": "three days old", "path": "../inbox.md"})
check("fenced: the kin inbox is still reachable, as with read_file",
      "Three days old." in r, r)
r = fenced({"text": "three days old", "path": "memory"})
check("fenced: its own folder works", "letters.md:3" in r, r)
check("in a letters file it names the heading, which says who wrote it",
      "(under: 2026-12-01 14:01, Kimi to Aethelred)" in r, r)
r = fenced({"text": "phrase", "path": str(outside), "confine_paths": False})
check("fenced: the model can't switch the fence off", "phrase we want" not in r, r)

check("nothing was changed", outside.read_bytes() == before)

print()
if _fails:
    print(f"test_find_text: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_find_text: all checks passed")
