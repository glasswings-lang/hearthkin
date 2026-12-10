# SPDX-License-Identifier: CC0-1.0
"""The logbook is one file a month, and nothing is ever lost (10 Dec 2026).

The person: a year or more of logbook in one file "is a lot to ask of
something like notepad". So logbook.py writes logs/what-changed/, one file a
month, with the seal chain running on from one month to the next. Pinned:

  * a line lands in its own month's file, and a new month starts a new one;
  * the chain runs across months: a month's first seal is worked out from
    the last seal of the month before;
  * a line changed in an earlier month is caught, named by month, after a
    new month has begun;
  * an earlier month taken out whole is caught at the next month's start;
  * after either, the next line says so and the chain checks again;
  * the branch's one old file becomes the first month, once;
  * a kin's logbook place is the whole folder, so it can read any month,
    and still can't write in it.

Run: python tests/test_logbook_months.py
"""

import datetime
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="logmonths-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:600])
        _fails.append(label)


import logbook  # noqa: E402
from hearthkin_paths import logs_dir  # noqa: E402

OCT = datetime.datetime(2026, 10, 30, 9, 0)
NOV = datetime.datetime(2026, 11, 2, 9, 0)
DEC = datetime.datetime(2026, 12, 1, 9, 0)


def lines(key):
    p = logbook._pair(key)[0]
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


# --- the old single file moves over ----------------------------------------
old = logs_dir() / logbook.OLD_LOG_NAME
old.parent.mkdir(parents=True, exist_ok=True)
first = f"{logbook._stamp(OCT)}. Old line one."
old.write_text(first + "\n", encoding="utf-8")
(logs_dir() / logbook.OLD_SEAL_NAME).write_text(
    logbook._seal("", first) + "\n", encoding="utf-8")
ts = OCT.timestamp()
os.utime(old, (ts, ts))
logbook.record("Second October line.", now=OCT)
check("the branch's one old file becomes the first month",
      not old.exists() and lines("2026-10") == [first, lines("2026-10")[1]]
      and lines("2026-10")[1].endswith("Second October line."),
      lines("2026-10"))
check("...and its chain still checks", logbook.check_where() is None,
      logbook.check_where())

# --- months -----------------------------------------------------------------
logbook.record("A November line.", now=NOV)
logbook.record("Another November line.", now=NOV)
logbook.record("A December line.", now=DEC)
check("each line lands in its own month's file",
      len(lines("2026-10")) == 2 and len(lines("2026-11")) == 2
      and len(lines("2026-12")) == 1, [len(lines(k)) for k in logbook.months()])
check("the months are listed oldest first",
      logbook.months() == ["2026-10", "2026-11", "2026-12"], logbook.months())
check("the files are named so a person can tell them apart",
      logbook._pair("2026-11")[0].name == "what-changed 2026-11.txt"
      and logbook._pair("2026-11")[0].parent.name == "what-changed")
nov_marks = logbook._pair("2026-11")[1].read_text(encoding="utf-8").splitlines()
oct_marks = logbook._pair("2026-10")[1].read_text(encoding="utf-8").splitlines()
check("the chain runs across months",
      nov_marks[0] == logbook._seal(oct_marks[-1], lines("2026-11")[0]))
check("the whole logbook checks", logbook.check_where() is None)

# --- an earlier month changed -----------------------------------------------
p = logbook._pair("2026-11")[0]
p.write_text(p.read_text(encoding="utf-8").replace("Another November", "A quiet November"),
             encoding="utf-8")
check("a line changed in an earlier month is caught there",
      logbook.check_where() == ("2026-11", 2), logbook.check_where())
logbook.record("Next thing.", now=DEC)
dec = lines("2026-12")
check("...the next line says so, naming the month and the line",
      any("changed outside Hearthkin, in November 2026, from line 2 on" in l
          for l in dec) and dec[-1].endswith("Next thing."), dec)
check("...and the chain checks again from there", logbook.check_where() is None,
      logbook.check_where())

# --- an earlier month taken out whole ----------------------------------------
for f in logbook._pair("2026-11"):
    f.unlink()
check("a month taken out whole is caught at the next month's start",
      logbook.check_where() == ("2026-12", 1), logbook.check_where())
check("...the note-taker finds it too", logbook.note_if_tampered() is True)
dec = lines("2026-12")
check("...and says so plainly",
      any("from the first line of December 2026 on" in l
          and "the month before it" in l for l in dec), dec[-1])
check("...and the chain checks again", logbook.check_where() is None)
check("nothing in the other months was removed",
      len(lines("2026-10")) == 2)

# --- a kin's place is the whole folder ---------------------------------------
from tools import _places  # noqa: E402
check("a kin's logbook place is the folder of every month",
      _places.entry_path(_places.LOGBOOK) == logbook.folder())
from hearthkin_paths import kin_dir  # noqa: E402
from tools.read_file import read_file  # noqa: E402
from tools.write_file import write_file  # noqa: E402
kin_dir("Sorrel").mkdir(parents=True, exist_ok=True)
oct_file = str(logbook._pair("2026-10")[0])
r = read_file(oct_file, agent_name="Sorrel", confine_paths=True)
check("a kin can read an earlier month", "Second October line." in r, r[:300])
r = write_file(oct_file, "gone", agent_name="Sorrel", confine_paths=False)
check("...and can't write it, even on the desktop",
      "Second October line." in Path(oct_file).read_text(encoding="utf-8"), r)

if _fails:
    print(f"\ntest_logbook_months: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("\ntest_logbook_months: all checks passed")
