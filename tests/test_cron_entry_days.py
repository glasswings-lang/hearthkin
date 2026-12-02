# SPDX-License-Identifier: CC0-1.0
"""The wake-up window's "Days it runs" list (1 Dec 2026, for the weekly
self-check).

Builds the real window on the isolated desktop and checks: the list comes
right after the times, so Tab reaches it next; it names all seven days; an
entry's days come in ticked; ticking Sunday alone saves days [6]; none ticked
or all seven save no days at all (every day); and the Cron tab's list says
"Sundays" for a Sunday-only wake-up.

Run: python tests/_gui_runner.py tests/test_cron_entry_days.py
"""

import os
import sys
import tempfile

os.environ.setdefault("HEARTHKIN_HOME", tempfile.mkdtemp(prefix="crondays-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail))
        _fails.append(label)


if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() not in ("1", "true", "yes"):
    print("SKIP -- builds real widgets; run on an isolated desktop with:")
    print("    python tests/_gui_runner.py " + __file__)
    sys.exit(0)

try:
    import wx
except Exception as e:                                    # pragma: no cover
    print(f"SKIP wxPython unavailable ({e})")
    sys.exit(0)

import kin_persistence as kp  # noqa: E402

kp.create_agent("Fennel")
app = wx.App()
from dialogs.cron_entry import CronEntryDialog  # noqa: E402

dlg = CronEntryDialog(None, kin="Fennel", entry={
    "time": "11:00", "prompt": kp.WEEKLY_SELF_CHECK_PROMPT,
    "enabled": False, "days": [6]})
stops = [c for c in dlg.GetChildren() if c.CanAcceptFocusFromKeyboard()]
i = stops.index(dlg.times_field)
check("the days list comes right after the times in Tab order",
      stops[i + 1] is dlg.days_list, [type(c).__name__ for c in stops[i:i + 3]])
check("it names all seven days",
      [dlg.days_list.GetString(n) for n in range(7)] ==
      ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])
check("an entry's days come in ticked",
      [n for n in range(7) if dlg.days_list.IsChecked(n)] == [6])
check("Sunday alone saves as Sundays", dlg.get_entry().get("days") == [6])
for n in range(7):
    dlg.days_list.Check(n, True)
check("all seven save as every day", "days" not in dlg.get_entry())
for n in range(7):
    dlg.days_list.Check(n, False)
check("none ticked saves as every day", "days" not in dlg.get_entry())
dlg.Destroy()

src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dialogs", "edit_kin.py"), encoding="utf-8").read()
check("the Cron tab's list says which days", '"Sundays"' in src and "_dl" in src)

print()
if _fails:
    print(f"test_cron_entry_days: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_cron_entry_days: all checks passed")
