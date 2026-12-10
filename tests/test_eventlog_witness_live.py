# SPDX-License-Identifier: CC0-1.0
"""Windows' copy of the logbook, checked for real where it's set up.

eventlog_witness.py talks to the Windows event log through advapi32. The
comparison is tested with a stand-in (test_logbook_witness.py); this reads
the real "Hearthkin" log, ONLY when the installer has made it, and never
writes to it: a test line there would later read as one someone added.
Writing, reading back exactly (curly quotes, accents, a 9,000-letter line),
a hand-made entry being read too, a flood archiving instead of dropping, and
every way of erasing it being refused from an ordinary account were checked
by hand on 10 Dec 2026 against throwaway logs (eventlog_witness.py's top).

Always pinned, set up or not: a test's throwaway Hearthkin folder never
reaches Windows' copy (one event log per machine, many folders); and with
no source set up, nothing is written anywhere. Windows would otherwise put the entry in the Application log.

Run: python tests/test_eventlog_witness_live.py
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="witnesslive-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:400])
        _fails.append(label)


import eventlog_witness as ew  # noqa: E402

check("a test's throwaway folder never reaches Windows' copy",
      ew.available() is False and ew.write("test line") is False
      and ew.read_all() is None)

ew.REAL_HOME_ONLY = False            # reading only, from here on
real_key = ew._KEY
ew._KEY = r"SYSTEM\CurrentControlSet\Services\EventLog\Hearthkin\No such source here"
check("with no source set up, it isn't available", ew.available() is False)
check("...nothing is written", ew.write("must not land anywhere") is False)
check("...and nothing is read", ew.read_all() is None)
ew._KEY = real_key

if sys.platform == "win32" and ew.available():
    ew.write = None                  # this test never writes to the real log
    got = ew.read_all()
    check("the real log reads", isinstance(got, list), got)
    check("its archives can be listed", isinstance(ew.archives(), list))
else:
    print("SKIP the real log isn't set up here (portable, source run, or not "
          "Windows); the installer makes it")

if _fails:
    print(f"\ntest_eventlog_witness_live: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("\ntest_eventlog_witness_live: all checks passed")
