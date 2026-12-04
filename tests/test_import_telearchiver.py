# SPDX-License-Identifier: CC0-1.0
"""Importing a Telegram conversation saved by telearchiver (4 Dec 2026).

Neither of its files could be imported: both failed with "No messages
parsed... Detected format: plain". Pinned, through parse_history (the same
dispatcher the import window uses), with files shaped exactly as telearchiver
writes them:

  * the record (messages.jsonl) is recognised, every message keeps its
    sender's name, and the time is turned from Telegram's UTC into local;
  * the speaker chosen as the kin becomes the kin, everyone else keeps
    their own name; a deleted account comes through as "Deleted Account";
  * files come in as short notes, like the readable copy writes them;
  * picking the readable copy (messages.txt) reads the record beside it;
  * the readable copy alone is still read, long messages included;
  * the format has a name a person would recognise.

Run: python tests/test_import_telearchiver.py
"""

import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="telearch-imp-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from importers import parse_history  # noqa: E402
from dialogs.import_history import _format_label  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail))
        _fails.append(label)


folder = Path(tempfile.mkdtemp()) / "Sorrel_User_123"
folder.mkdir()
rows = [
    {"id": 1, "date": "2026-12-01T20:01:00+00:00", "text": "hey, you there?",
     "sender_id": "999", "sender_name": "Morgan"},
    {"id": 2, "date": "2026-12-01T20:02:00+00:00", "text": "Always.\nWhat's up?",
     "sender_id": "123", "sender_name": "Sorrel"},
    {"id": 3, "date": "2026-12-01T20:03:00+00:00", "text": "",
     "sender_id": "999", "sender_name": "Morgan",
     "media": {"kind": "photo", "saved_as": "msg_3.jpg"}},
    {"id": 4, "date": "2026-12-01T20:04:00+00:00", "text": "old message",
     "sender_id": "555", "sender_name": None},
]
(folder / "messages.jsonl").write_text(
    "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
(folder / "messages.txt").write_text(
    "# Sorrel\n# 4 messages\n\n"
    "[2026-12-01 20:01] Morgan: hey, you there?\n"
    "[2026-12-01 20:02] Sorrel: Always.\n    What's up?\n"
    "[2026-12-01 20:03] Morgan:  [photo: msg_3.jpg]\n"
    "[2026-12-01 20:04] 555: old message\n", encoding="utf-8")

msgs, label, fmt = parse_history(str(folder / "messages.jsonl"), "Sorrel")
check("the record is recognised", fmt == "telearchiver", fmt)
check("every message comes through", len(msgs) == 4, len(msgs))
check("the chosen speaker is the kin, the others keep their names",
      [(m["role"], m["speaker"]) for m in msgs] ==
      [("user", "Morgan"), ("assistant", "Sorrel"), ("user", "Morgan"),
       ("user", "Deleted Account")], [(m["role"], m["speaker"]) for m in msgs])
want = datetime.datetime(2026, 12, 1, 20, 1, tzinfo=datetime.timezone.utc
                         ).astimezone().replace(tzinfo=None).isoformat(
                             timespec="seconds")
check("Telegram's UTC time becomes local time", msgs[0]["ts"] == want,
      (msgs[0]["ts"], want))
check("a long message keeps its lines", msgs[1]["content"] == "Always.\nWhat's up?")
check("a photo comes in as a short note", msgs[2]["content"] == "[photo: msg_3.jpg]",
      msgs[2]["content"])

msgs2, _l, fmt2 = parse_history(str(folder / "messages.txt"), "Sorrel")
check("picking the readable copy reads the record beside it",
      fmt2 == "telearchiver" and [m["content"] for m in msgs2]
      == [m["content"] for m in msgs], fmt2)

(folder / "messages.jsonl").unlink()
msgs3, _l, fmt3 = parse_history(str(folder / "messages.txt"), "Sorrel")
check("the readable copy alone is read too", fmt3 == "telearchiver-text"
      and len(msgs3) == 4, (fmt3, len(msgs3)))
check("...with the kin and the others as before",
      [m["role"] for m in msgs3] == ["user", "assistant", "user", "user"])
check("...and a long message's lines, without the indent",
      msgs3[1]["content"] == "Always.\nWhat's up?", msgs3[1]["content"])

check("both formats have names a person would recognise",
      "telearchiver" in _format_label("telearchiver")
      and "readable copy" in _format_label("telearchiver-text"))

print()
if _fails:
    print(f"test_import_telearchiver: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_import_telearchiver: all checks passed")
