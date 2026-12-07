# SPDX-License-Identifier: CC0-1.0
"""The heartbeat and wake-up windows, filled in the way the person would
(6 Dec 2026).

The kins asked for heartbeats at fixed times, four a day. The person asked to
see, and choose, how much recent conversation a heartbeat or a wake-up
brings: "the less I can see, the shittier it is." Through the real windows:

  * the heartbeat window shows the saved times and the conversation size;
  * typing "9 am, 1 pm, 5 pm, 9 pm" saves four clock times;
  * a time it can't read is refused, with the window kept open;
  * emptying the times goes back to every-so-many-minutes;
  * the wake-up window's size box saves a size, and All that fits saves none
    (as wake-ups always did);
  * both size boxes are the context window's combo box (7 Dec 2026): the
    list points at the size shown, even one typed earlier that isn't a
    doubling, and arrowing to a size sets it.

Builds real widgets, so it runs only on an isolated desktop:
    python tests/_gui_runner.py tests/test_heartbeat_times_windows.py
"""

import os
import sys
import tempfile

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="hbtimes-")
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

import wx  # noqa: E402

app = wx.App(False)
frame = wx.Frame(None)

from dialogs.heartbeat_settings import HeartbeatSettingsDialog  # noqa: E402
from dialogs.cron_entry import CronEntryDialog  # noqa: E402

d = HeartbeatSettingsDialog(frame, "Thistle", {
    "enabled": True, "every_minutes": 120, "active_start": "06:00",
    "active_end": "00:00", "times": ["21:00", "09:00"], "history_tokens": 4000})
check("the window shows the saved times, in order",
      d.times_field.GetValue() == "09:00, 21:00", d.times_field.GetValue())
check("...and the conversation size", d.hist_field.GetValue() == "4000")
check("the size box is a combo box, like the context window's",
      isinstance(d.hist_field, wx.ComboBox))
check("...its list points at the size shown, even one that isn't a doubling",
      d.hist_field.GetSelection() != wx.NOT_FOUND
      and d.hist_field.GetString(d.hist_field.GetSelection()) == "4000",
      d.hist_field.GetSelection())
check("...and offers All that fits first", d.hist_field.GetString(0) == "All that fits")
_i = d.hist_field.FindString("8K (8,192)")
d.hist_field.SetSelection(_i)
d.hist_field.ProcessEvent(wx.CommandEvent(wx.wxEVT_COMBOBOX, d.hist_field.GetId()))
check("arrowing to 8K sets 8K", d.get_heartbeat()["history_tokens"] == 8192)
check("both are named for the screen reader",
      "instead" in d.times_field.GetName() and "tokens" in d.hist_field.GetName())

d.times_field.SetValue("9 am, 1 pm, 5 pm, 9 pm")
d.hist_field.SetValue("2,500")
hb = d.get_heartbeat()
check("typing four times saves four clock times",
      hb["times"] == ["09:00", "13:00", "17:00", "21:00"], hb.get("times"))
check("...and the size", hb["history_tokens"] == 2500)
check("...and keeps the minutes for if the times are emptied",
      hb["every_minutes"] == 120)

shown = []
_real_box = wx.MessageBox
wx.MessageBox = lambda *a, **k: shown.append(a[0])
d.times_field.SetValue("9 am, teatime")
evt = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
skipped = []
evt.Skip = lambda *a: skipped.append(1)
d._on_ok(evt)
wx.MessageBox = _real_box
check("a time it can't read is refused, and the window stays open",
      shown and "teatime" in shown[0] and not skipped, shown)

d.times_field.SetValue("")
check("emptied, it goes back to every so many minutes",
      d.get_heartbeat()["times"] == [])
d.Destroy()

w = CronEntryDialog(frame, "Thistle", {"times": ["09:00"], "prompt": "Tend.",
                                       "enabled": True})
check("a wake-up starts at All that fits, as always",
      w.hist_field.GetValue() == "All that fits", w.hist_field.GetValue())
check("...and saves no size", "history_tokens" not in w.get_entry())
w.hist_field.SetValue("6000")
check("a size typed in is saved", w.get_entry().get("history_tokens") == 6000)
check("...and is in the list after", w.hist_field.FindString("6000") != wx.NOT_FOUND)
w.hist_field.SetValue("all")
check("typing all goes back to all that fits",
      "history_tokens" not in w.get_entry())
w.Destroy()

frame.Destroy()
print()
if _fails:
    print(f"{len(_fails)} FAILED")
    sys.exit(1)
print("test_heartbeat_times_windows: all checks passed")
