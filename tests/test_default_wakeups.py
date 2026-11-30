# SPDX-License-Identifier: CC0-1.0
"""A new kin starts with two wake-ups waiting to be switched on
(30 Nov 2026): the nightly tending, as before, and the nightly journal.

Its person: "Just those two prompts need to be in there for the default
template for a kin." Both off, like the tending one always was: there for
the person to tick in Settings -> Wake-ups.

Run: python tests/test_default_wakeups.py
"""

import os
import sys
import tempfile

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="defaultwake-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import kin_persistence as kp  # noqa: E402

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


kp.create_agent("Fennel")
entries = kp.load_agent_config("Fennel").get("cron_entries") or []

check("a new kin has two wake-ups", len(entries) == 2)
check("...the nightly tending first", "tending" in entries[0].get("prompt", ""))
check("...then the nightly journal",
      entries[1].get("prompt") == kp.NIGHTLY_JOURNAL_PROMPT)
check("...both switched off until the person ticks them",
      all(e.get("enabled") is False for e in entries))
check("the journal asks for what happened, how it was, what mattered",
      all(w in kp.NIGHTLY_JOURNAL_PROMPT
          for w in ("what happened", "how it was", "what mattered")))

print()
if _fails:
    print(f"test_default_wakeups: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_default_wakeups: all checks passed")
