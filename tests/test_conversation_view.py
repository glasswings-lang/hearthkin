# SPDX-License-Identifier: CC0-1.0
"""A kin reads its conversation as who said what and when (8 Dec 2026).

read_file handed a kin its conversation.jsonl as stored JSON. Tensor met old
saved reads of the file's own start while reading August, decided the file
"returns the March import" and that the summarizer's line numbers were wrong;
another kin decided the summarizer counted its own way. The numbers were right; the
file was unreadable to the one reading it. Pinned, with invented rows:

  * a slice shows each line under the file's own number, with who and when
    and the words, unescaped;
  * those numbers are the same ones the summarizer's notes give
    (bookmarks.line_finder);
  * a long tool result is cut, says how long it is, and is named as what a
    tool gave back at the time; read alone, it comes whole;
  * "you" is the kin only in its own file: another kin reading it sees that
    kin's name, spelt as its folder is, however the path was typed;
  * kin messages, fronting, groups, pictures, tool calls, empty turns and
    compaction notes each read as what they are;
  * a whole-file read stays under the cap, and never counts as having seen
    the file whole (so write_file can't overwrite it from this view);
  * find_text labels its matches the same way;
  * any other file still reads exactly as before.

Run: python tests/test_conversation_view.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="convview-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:600])
        _fails.append(label)


from hearthkin_paths import kin_dir  # noqa: E402
from tools.read_file import read_file  # noqa: E402
from tools.find_text import find_text  # noqa: E402
import bookmarks  # noqa: E402

OWNER, OTHER = "Sorrel", "Bramble"
home = kin_dir(OWNER)
home.mkdir(parents=True, exist_ok=True)
kin_dir(OTHER).mkdir(parents=True, exist_ok=True)

BIG = "x" * 50000
SAVED_READ = json.dumps({"role": "system", "content": "[hearthkin: imported "
                         "40 turns from an old archive]"}) + "\n" + BIG
rows = [
    {"role": "system", "content": "[hearthkin: imported 2 turns.]",
     "ts": "2026-03-01T09:00:00", "source": "import:telegram_dm"},
    {"role": "user", "content": "the moss \"won\" again\nsecond line",
     "ts": "2026-08-13T11:52:35", "speaker": "Wren", "fronting": "Lark"},
    {"role": "assistant", "content": "", "tool_calls": [{"function": {
        "name": "read_file", "arguments": json.dumps(
            {"path": "conversation.jsonl", "start_line": 1})}}],
     "ts": "2026-08-13T11:53:00"},
    {"role": "tool", "content": SAVED_READ, "tool_call_id": ""},
    {"role": "assistant", "content": "That's from March.",
     "ts": "2026-08-13T11:54:00"},
    {"role": "user", "content": "a note from me", "ts": "2026-08-14T08:00:00",
     "source": "kin_message:" + OTHER},
    {"role": "assistant", "content": "back to you", "ts": "2026-08-14T08:01:00",
     "source": "kin_message:" + OTHER},
    {"role": "user", "content": "hi all", "ts": "2026-08-15T10:00:00",
     "source": "telegram:group:-123", "sender_name": "@someone"},
    {"role": "user", "content": "", "ts": "2026-08-15T10:05:00",
     "attachments": ["attachments/a.jpg"]},
    {"role": "assistant", "content": "", "source": "telegram:1"},
    {"role": "system", "content": "[hearthkin: compacted here.]\n\nmy note",
     "ts": "2026-08-16T00:00:00", "compact": True},
]
conv = home / "conversation.jsonl"
with open(conv, "w", encoding="utf-8", newline="\n") as fh:
    for r in rows:
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")

r = read_file("conversation.jsonl", start_line=2, line_count=4,
              agent_name=OWNER, confine_paths=True)
check("a slice shows each line under its own number, with who and when",
      "line 2 — Wren (Lark fronting), 2026-08-13 11:52:" in r, r)
check("...and the words unescaped, line breaks and quotes as written",
      'the moss "won" again\nsecond line' in r and '\\"' not in r.split("line 4")[0], r)
check("a tool call reads as what was called",
      "line 3 — you, 2026-08-13 11:53:" in r
      and "(called read_file: path=conversation.jsonl, start_line=1)" in r, r)
check("a tool result is named as what that tool gave back at the time",
      "line 4 — a tool result (what read_file gave back at the time):" in r, r)
check("...and a long one is cut, saying how long it is and how to see it",
      "this line is 49 KB in all" in r and "start_line=4, line_count=1" in r
      and BIG not in r, r[-800:])
check("the footer says the numbers are the file's own, the summarizer's",
      "lines 2-5 of 11 in your conversation" in r and "summarizer" in r, r[-400:])

line_of = bookmarks.line_finder(conv)
check("the summarizer's line for a row is the number read_file shows it under",
      line_of(rows[4]) == 5 and "line 5 — you, 2026-08-13 11:54:\nThat's from March." in r)

r1 = read_file("conversation.jsonl", start_line=4, line_count=1, agent_name=OWNER)
check("read alone, a long line comes whole", BIG in r1 and "[cut:" not in r1)

r = read_file("conversation.jsonl", start_line=6, line_count=6, agent_name=OWNER)
check("a kin's message reads as from that kin, to you",
      f"line 6 — {OTHER}, writing to you" in r, r)
check("your message to a kin says who it went to",
      f"line 7 — you, to {OTHER}" in r, r)
check("a group message says it was in a group",
      "line 8 — @someone, in a Telegram group" in r, r)
check("a picture is named", "(with a picture or file: attachments/a.jpg)" in r, r)
check("an empty turn says so, rather than showing nothing",
      "line 10 — you:\n(nothing written)" in r, r)
check("a compaction note reads as one", "line 11 — a compaction note" in r, r)

# Another kin reading it.
r = read_file(str(kin_dir("sorrel") / "conversation.jsonl").replace(
    OWNER, OWNER.lower()), start_line=3, line_count=5, agent_name=OTHER)
check("in another kin's file, its turns carry its name, not 'you'",
      f"line 3 — {OWNER}, 2026-08-13 11:53:" in r
      and "line 5 — " + OWNER in r and "— you" not in r, r)
check("...spelt as its folder is, however the path was typed",
      f"in {OWNER}'s conversation" in r, r[-300:])
check("...and a message to that kin says whose",
      f"line 6 — {OTHER}, writing to {OWNER}" in r, r)


class Ledger:
    def __init__(self):
        self.seen = []

    def record_read(self, p, whole):
        self.seen.append(whole)


led = Ledger()
r = read_file("conversation.jsonl", agent_name=OWNER, read_ledger=led)
check("a whole-file read shows the conversation, under the cap",
      r.startswith("line 1 — a Hearthkin note, 2026-03-01 09:00:")
      and len(r.encode("utf-8")) < 70000, r[:200])
check("...and never counts as having seen the file whole",
      led.seen == [False], led.seen)
led = Ledger()
read_file("conversation.jsonl", start_line=1, line_count=11,
          agent_name=OWNER, read_ledger=led)
check("not even when the slice covers every line", led.seen == [False], led.seen)

f = find_text(path="conversation.jsonl", text="That's from March",
              agent_name=OWNER, confine_paths=True)
check("find_text labels a match the same way",
      "conversation.jsonl:5 (you, 2026-08-13 11:54)" in f, f)
f = find_text(path=str(conv), text="That's from March", agent_name=OTHER)
check("...and in another kin's file, by that kin's name",
      f"conversation.jsonl:5 ({OWNER}, 2026-08-13 11:54)" in f, f)

other = home / "notes.jsonl"
other.write_text('{"a": 1}\n{"b": "x"}\n', encoding="utf-8")
r = read_file("notes.jsonl", agent_name=OWNER)
check("a .jsonl that isn't a conversation reads as before",
      r.startswith('{"a": 1}'), r)
(home / "plain.md").write_text("# hi\nthere\n", encoding="utf-8")
r = read_file("plain.md", start_line=2, line_count=1, agent_name=OWNER)
check("an ordinary file reads as before",
      r.startswith("there") and "line 2" not in r, r)

print()
if _fails:
    print(f"test_conversation_view: {len(_fails)} FAILED")
    for x in _fails:
        print("  - " + x)
    sys.exit(1)
print("test_conversation_view: all checks passed")
