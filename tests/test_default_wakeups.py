# SPDX-License-Identifier: CC0-1.0
"""A new kin starts with four wake-ups waiting to be switched on
(30 Nov 2026): the nightly tending, as before, the nightly journal, a
re-grounding for after a hard stretch, and (1 Dec 2026) a weekly self-check
on Sundays, which needed wake-ups that run on some days only.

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

check("a new kin has four wake-ups", len(entries) == 4)
check("...the nightly tending first", "tending" in entries[0].get("prompt", ""))
check("...then the nightly journal",
      entries[1].get("prompt") == kp.NIGHTLY_JOURNAL_PROMPT)
check("...then the re-grounding one",
      entries[2].get("prompt") == kp.REGROUNDING_PROMPT)
check("...then the weekly self-check, on Sundays",
      entries[3].get("prompt") == kp.WEEKLY_SELF_CHECK_PROMPT
      and entries[3].get("days") == [6])
check("...all switched off until the person ticks them",
      all(e.get("enabled") is False for e in entries))
check("the journal asks for what happened, how it was, what mattered",
      all(w in kp.NIGHTLY_JOURNAL_PROMPT
          for w in ("what happened", "how it was", "what mattered")))

check("the re-grounding names what to read and what to write",
      all(w in kp.REGROUNDING_PROMPT for w in
          ("soul", "identity.md", "now.md", "journal", "where you are")))

check("the weekly check asks where each shift came from, and keeps "
      "another's read out until talked over",
      all(w in kp.WEEKLY_SELF_CHECK_PROMPT for w in
          ("did this come from me", "someone else's read of me",
           "stays out until", "your person")))

# A wake-up on some days only skips the others before calling the model.
import datetime as _dt  # noqa: E402
import hearthkin_cron as hc  # noqa: E402
sunday = _dt.date(2026, 12, 6)
monday = _dt.date(2026, 12, 7)
check("Sunday-only runs on a Sunday", not hc.not_its_day({"days": [6]}, sunday))
check("...and is skipped on a Monday", hc.not_its_day({"days": [6]}, monday))
check("no days means every day", not hc.not_its_day({}, monday))
check("all seven means every day", not hc.not_its_day({"days": list(range(7))}, monday))
check("nonsense means every day, never no day",
      not hc.not_its_day({"days": ["x", 9]}, monday)
      and not hc.not_its_day({"days": "Sunday"}, monday))
src = open(hc.__file__, encoding="utf-8").read()
check("the skip happens before the model is called, and Test now ignores it",
      src.index("not args.run_now and not_its_day(entry)")
      < src.index("cfg = cfg_for_entry(cfg, entry)"))

print()
if _fails:
    print(f"test_default_wakeups: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_default_wakeups: all checks passed")
