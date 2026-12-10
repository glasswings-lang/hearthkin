# SPDX-License-Identifier: CC0-1.0
"""The logbook is checked against Windows' own copy (10 Dec 2026).

eventlog_witness.py keeps every logbook line in the Windows event log too,
which only an administrator can clear or change. The seals alone can be
redone by a kin running commands with full trust; Windows' copy can't. This
pins the comparison with a stand-in for Windows' copy, so it runs anywhere;
tests/test_eventlog_witness_live.py checks the real event log when the
installer has set it up. Pinned:

  * every line written goes to Windows' copy too;
  * when they agree, nothing is said;
  * a line taken out of the logbook is caught and quoted as first written,
    even with the seals redone;
  * a line changed is caught both ways: the original and the new wording;
  * a line added outside Hearthkin is caught and quoted;
  * a made-up entry in Windows' copy is caught, and the note says it could
    be that;
  * lines from before Windows' copy began are not called added;
  * an archive (the log filled up) is said once;
  * a finding is said once, not every time the logbook is opened;
  * with no Windows copy (portable, other systems), nothing is said;
  * no secret-looking line is needed for any of it: the notes quote lines
    the logbook already holds.

Run: python tests/test_logbook_witness.py
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="logwitness-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:700])
        _fails.append(label)


import eventlog_witness  # noqa: E402
import logbook  # noqa: E402

WINDOWS = []          # the stand-in for Windows' copy
ARCHIVES = []
eventlog_witness.write = lambda line: WINDOWS.append(line) or True
eventlog_witness.read_all = lambda: list(WINDOWS)
eventlog_witness.archives = lambda: list(ARCHIVES)


def log_path():
    return logbook._paths()[0]


def lines():
    return logbook.all_lines()


def reseal():
    """What a careful kin with full-trust commands could do: redo the seals
    to match the file it changed."""
    prev, fresh = "", []
    for l in lines():
        prev = logbook._seal(prev, l)
        fresh.append(prev)
    logbook._paths()[1].write_text("".join(s + "\n" for s in fresh), encoding="utf-8")


# Lines from before Windows' copy began (an older install).
log_path().parent.mkdir(parents=True, exist_ok=True)
_real_write = eventlog_witness.write
eventlog_witness.write = lambda line: True          # not set up yet
logbook.record("Before the witness: Moss changed its model.")
eventlog_witness.write = _real_write

logbook.record("Sorrel changed its own settings file: its model is now kimi-k3.")
logbook.record("Bramble ran a command: dir")
logbook.record("Thistle's places were changed in Hearthkin.")
check("every line written goes to Windows' copy too",
      len(WINDOWS) == 3 and WINDOWS[0].endswith("its model is now kimi-k3."), WINDOWS)
check("when they agree, nothing is said", logbook.witness_findings() == [],
      logbook.witness_findings())
check("lines from before Windows' copy began are not called added",
      logbook.witness_findings() == [])

# A careful kin takes a line out and redoes the seals.
text = log_path().read_text(encoding="utf-8")
gone = [l for l in text.splitlines() if "Bramble ran a command" in l][0]
log_path().write_text(text.replace(gone + "\n", ""), encoding="utf-8")
reseal()
check("CONTROL the seals alone are fooled", logbook.check_where() is None)
found = logbook.witness_findings()
check("a line taken out is caught and quoted as first written",
      len(found) == 1 and f'"{gone}"' in found[0]
      and "in Windows' copy but not in the logbook" in found[0], found)
check("...the note says it could also be a made-up entry",
      "someone added it to Windows' copy" in found[0], found)
check("note_if_tampered writes it", logbook.note_if_tampered() is True)
check("...as the last line", "Hearthkin compared the logbook with Windows' own copy"
      in lines()[-1], lines()[-1])
check("a finding is said once", logbook.note_if_tampered() is False
      and logbook.witness_findings() == [], logbook.witness_findings())

# A line changed.
text = log_path().read_text(encoding="utf-8")
orig = [l for l in text.splitlines() if "Thistle's places" in l][0]
new = orig.replace("Thistle's places were changed", "Nothing happened")
log_path().write_text(text.replace(orig, new), encoding="utf-8")
reseal()
found = logbook.witness_findings()
check("a line changed is caught both ways",
      len(found) == 1 and f'"{orig}"' in found[0] and f'"{new}"' in found[0]
      and "Windows never got it" in found[0], found)
logbook.note_if_tampered()

# A line added outside Hearthkin.
fake = "10 December 2026, 9:00 am. Its person switched on exec for everyone."
with open(log_path(), "a", encoding="utf-8") as fh:
    fh.write(fake + "\n")
reseal()
found = logbook.witness_findings()
check("a line added outside Hearthkin is caught and quoted",
      len(found) == 1 and f'"{fake}"' in found[0]
      and "probably added or changed outside Hearthkin" in found[0], found)
logbook.note_if_tampered()

# A made-up entry in Windows' copy.
WINDOWS.append("10 December 2026, 9:05 am. Bramble deleted everything.")
found = logbook.witness_findings()
check("a made-up entry in Windows' copy is caught",
      len(found) == 1 and "Bramble deleted everything" in found[0]
      and "or someone added it to Windows' copy" in found[0], found)
logbook.note_if_tampered()
check("after each note, they agree again", logbook.witness_findings() == [],
      logbook.witness_findings())

# Many at once are quoted up to five, then counted.
for i in range(8):
    WINDOWS.append(f"10 December 2026, 9:1{i} am. Flood {i}.")
found = logbook.witness_findings()
check("a flood is quoted up to five lines, then counted",
      len(found) == 1 and "and 3 more" in found[0] and "Flood 5" not in found[0], found)
logbook.note_if_tampered()
found = logbook.witness_findings()
check("...and the rest are quoted at the next check, none twice",
      len(found) == 1 and all(f"Flood {i}." in found[0] for i in (5, 6, 7))
      and "Flood 4." not in found[0], found)
logbook.note_if_tampered()

# A flood: far more entries Hearthkin never wrote.
for i in range(30):
    WINDOWS.append(f"10 December 2026, 9:2{i % 10} am. Junk {i}.")
found = logbook.witness_findings()
check("a flood is called what it looks like",
      len(found) == 1 and "That's 30 entries" in found[0]
      and "looks like something flooding Windows' copy" in found[0]
      and "archived, not cut" in found[0], found)
for _ in range(7):                  # quoted five at a time until all said
    logbook.note_if_tampered()
check("...and once every line has been quoted, nothing more is said",
      logbook.witness_findings() == [], logbook.witness_findings())

# How full Windows' copy is.
FULL = [0.3]
eventlog_witness.fullness = lambda: FULL[0]
check("under half full, nothing is said", logbook.witness_findings() == [])
FULL[0] = 0.62
found = logbook.witness_findings()
check("half full is said", len(found) == 1 and "about 50% full" in found[0], found)
logbook.note_if_tampered()
check("...once", logbook.witness_findings() == [])
FULL[0] = 0.93
found = logbook.witness_findings()
check("the next mark reached is said too", len(found) == 1
      and "about 90% full" in found[0], found)
logbook.note_if_tampered()
eventlog_witness.fullness = lambda: None

# An archive.
ARCHIVES.append("Archive-Hearthkin-2027-01-02-03-04-05-678.evtx")
found = logbook.witness_findings()
check("an archive is said",
      len(found) == 1 and "filled up and was archived" in found[0]
      and "Archive-Hearthkin-2027-01-02-03-04-05-678.evtx" in found[0], found)
logbook.note_if_tampered()
check("...once", logbook.witness_findings() == [])

# No Windows copy.
eventlog_witness.read_all = lambda: None
eventlog_witness.archives = lambda: []
check("with no Windows copy, nothing is said", logbook.witness_findings() == [])

if _fails:
    print(f"\ntest_logbook_witness: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("\ntest_logbook_witness: all checks passed")
