# SPDX-License-Identifier: CC0-1.0
"""The tick lists for wake-ups, heartbeats and parks, in the real windows
(29 Dec 2026). Builds windows, so it runs on the isolated desktop:

Run: python tests/_gui_runner.py tests/test_shared_kin_windows.py
"""

import os
import sys
import tempfile

os.environ.setdefault("HEARTHKIN_HOME", tempfile.mkdtemp(prefix="sharedwin-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() not in ("1", "true", "yes"):
    print("SKIP -- builds real widgets; run on an isolated desktop with:")
    print("    python tests/_gui_runner.py " + __file__)
    sys.exit(0)

import wx  # noqa: E402
import cron_helpers  # noqa: E402
import kin_persistence as kp  # noqa: E402
import shared_kin as S  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        print("     " + repr(detail))
        _fails.append(label)


KIN = ["Bracken", "Fennel", "Sorrel"]
for k in KIN:
    kp.create_agent(k)
    c = kp.load_agent_config(k)
    c["cron_entries"] = [{"times": ["22:00"], "prompt": "Write the day down.",
                          "enabled": False}]
    kp.save_agent_config(k, c)

app = wx.App()
said = []
wx.MessageBox = lambda *a, **k: said.append(a[0]) or wx.OK
from dialogs.cron_entry import CronEntryDialog  # noqa: E402
from dialogs.heartbeat_settings import HeartbeatSettingsDialog  # noqa: E402
from dialogs.park_settings import ParkSettingsDialog  # noqa: E402
from dialogs import parks as P  # noqa: E402
from dialogs import edit_kin as EK  # noqa: E402


class Ok(wx.CommandEvent):
    went = False

    def Skip(self, *a):
        self.went = True


def press_ok(dlg):
    e = Ok(wx.EVT_BUTTON.typeId, wx.ID_OK)
    dlg._on_ok(e)
    return e.went


def stops(dlg):
    return [c for c in dlg.GetChildren() if c.CanAcceptFocusFromKeyboard()]


entry = kp.load_agent_config("Fennel")["cron_entries"][0]
dlg = CronEntryDialog(None, kin="Fennel", entry=entry)
rows = dlg.kin_ticks.list.GetItems()
check("the wake-up window lists every kin, this one first and ticked",
      rows == ["Fennel", "Bracken (has one with the same words)",
               "Sorrel (has one with the same words)"]
      and dlg.get_kin() == (True, []), rows)
i = stops(dlg).index(dlg.prompt_field)
check("Tab reaches it right after the words",
      stops(dlg)[i + 1] is dlg.kin_ticks.list)
dlg.kin_ticks._on_all(None)
check("one button ticks them all", dlg.get_kin() == (True, ["Bracken", "Sorrel"]))
dlg.enabled_check.SetValue(True)
check("sharing one that's switched on says they'll wake together, once",
      not press_ok(dlg)
      and "Fennel, Bracken and Sorrel will wake at the same time"
      in dlg.overlap_warning.GetValue() and press_ok(dlg),
      dlg.overlap_warning.GetValue())
for n in range(3):
    dlg.kin_ticks.list.Check(n, False)
check("with nobody ticked it isn't saved", not press_ok(dlg)
      and "at least one kin" in said[-1])
dlg.Destroy()

# The kin window's own saving, with Windows' task list stood in for.
synced = []
cron_helpers.schtasks_supported = lambda: True
cron_helpers.schtasks_sync_kin = lambda kin, e: (synced.append((kin, len(e))), (True, []))[1]


class Frame:
    def _set_status(self, *_a):
        pass


class Window:
    """Just enough of the kin window to save a wake-up."""
    kin, frame, _cron_sync_inflight = "Fennel", Frame(), False
    _cron_sync_latest = None
    for _n in ("_save_wake_up", "_wake_ups_now", "_sync_cron_schtasks", "_start_cron_sync_worker",
               "_refresh_cron_listbox"):
        locals()[_n] = getattr(EK.EditKinDialog, _n)

    def _on_cron_sync_done(self, *_a):
        self._cron_sync_inflight = False

    def _save_param(self, key, val):
        c = kp.load_agent_config(self.kin)
        c[key] = val
        kp.save_agent_config(self.kin, c)
        self.cfg = c


win = Window()
win.cfg = kp.load_agent_config("Fennel")
holder = wx.Frame(None)
win.cron_listbox = wx.ListBox(holder)
dlg = CronEntryDialog(None, kin="Fennel", entry=entry)
dlg.kin_ticks.list.Check(1, True)
dlg.enabled_check.SetValue(True)
win._save_wake_up(0, dlg)
dlg.Destroy()
import time  # noqa: E402
for _ in range(50):
    if len(synced) >= 2:
        break
    time.sleep(0.05)
check("saving switches it on for both, and tells Windows about both",
      sorted(synced) == [("Bracken", 1), ("Fennel", 1)]
      and kp.load_agent_config("Bracken")["cron_entries"][0]["enabled"]
      and not kp.load_agent_config("Sorrel")["cron_entries"][0]["enabled"],
      synced)
check("the list of wake-ups says who it's shared with",
      "(shared with Bracken)" in win.cron_listbox.GetString(0),
      win.cron_listbox.GetString(0))

# ---- a kin's own, and one day
import datetime  # noqa: E402
c = kp.load_agent_config("Fennel")
theirs = {"times": ["09:00"], "prompt": "Ask how it went.", "enabled": True,
          "made_by": "Fennel", "once": (datetime.date.today()
                                        + datetime.timedelta(days=1)).isoformat()}
c["cron_entries"].append(theirs)             # while the window is open
kp.save_agent_config("Fennel", c)
dlg = CronEntryDialog(None, kin="Fennel", entry=win.cfg["cron_entries"][0])
s = stops(dlg)
check("Tab goes from the days to the one day", s.index(dlg.once_field)
      == s.index(dlg.days_list) + 1 and dlg.once_field.GetValue() == "")
dlg.prompt_field.SetValue("Changed by its person.")
win._save_wake_up(0, dlg)
dlg.Destroy()
now = kp.load_agent_config("Fennel")["cron_entries"]
check("saving doesn't undo what the kin did meanwhile",
      [e["prompt"] for e in now] == ["Changed by its person.", "Ask how it went."],
      now)
line = win.cron_listbox.GetString(1)
check("the list says it's just once, and whose idea it was",
      "just once (made by Fennel)" in line, line)
dlg = CronEntryDialog(None, kin="Fennel", entry=now[1])
check("the window shows the day, and keeps it", dlg.once_field.GetValue() != ""
      and dlg.get_entry()["once"] == theirs["once"]
      and dlg.get_entry()["made_by"] == "Fennel", dlg.once_field.GetValue())
dlg.once_field.SetValue("someday")
check("a day it can't read isn't saved", not press_ok(dlg)
      and "Couldn't read the day" in said[-1])
dlg.Destroy()

from dialogs.tool_kin import ToolKinDialog  # noqa: E402
kp.save_kin_tools("Bracken", ["read_file"])
kp.save_kin_tools("Fennel", ["read_file", "set_wakeup"])
dlg = ToolKinDialog(None, "set_wakeup")
had = dlg.kin_ticks.ticked()
check("the window says which tool it's about", "set_wakeup" in dlg.GetTitle()
      and "set_wakeup" in dlg.kin_ticks.label.GetLabel())
dlg.kin_ticks._on_all(None)
line = dlg.said(dlg.save())
dlg.Destroy()
check("saving says which tool, and who got it",
      line == "set_wakeup is on for Bracken and Sorrel now.", line)
dlg = ToolKinDialog(None, "set_wakeup")
check("saving with nothing changed says that",
      dlg.said(dlg.save()) == "Nothing changed for set_wakeup.")
dlg.Destroy()


class ToolTab:
    _name_tool_btn = EK.EditKinDialog._name_tool_btn


tab = ToolTab()
from dialogs._shared import TickList  # noqa: E402
tab._tool_names = ["read_file", "set_wakeup"]
tab.tool_list = TickList(holder, "Tools", tab._tool_names)
tab.tool_kin_btn = wx.Button(holder, label="")
tab.tool_list.Bind(wx.EVT_LIST_ITEM_SELECTED, tab._name_tool_btn)
tab.tool_list.SetSelection(1)
check("the button names the tool you're on",
      tab.tool_kin_btn.GetLabel() == "&Which kin have set_wakeup…",
      tab.tool_kin_btn.GetLabel())
check("one tool, given to every kin at once, their others left alone",
      had == ["Fennel"] and all("set_wakeup" in kp.load_kin_tools(k) for k in KIN)
      and "read_file" in kp.load_kin_tools("Bracken"))

# ---- heartbeat
dlg = HeartbeatSettingsDialog(None, "Fennel",
                              kp.load_agent_config("Fennel")["heartbeat"])
check("the heartbeat window lists the other kin, none ticked",
      dlg.kin_ticks.list.GetItems() == [
          "Bracken (set the same as this one)",
          "Sorrel (set the same as this one)"] and dlg.get_kin() == [],
      dlg.kin_ticks.list.GetItems())
s = stops(dlg)
check("Tab reaches it before the settings about places",
      s.index(dlg.news_check) < s.index(dlg.kin_ticks.list)
      < s.index(dlg.dest_choice))
dlg.Destroy()

# ---- parks
S.save_parks([("The big park", "https://example.com:443/park")])
check("an address is shown in one piece", [P.say_address(u) for u in (
    "https://example.com:443/park", "http://127.0.0.1:8765",
    "http://127.0.0.1:9000", "https://box:9000")] == [
    "example.com/park", "127.0.0.1", "127.0.0.1:9000", "https://box:9000"])
from dialogs.park_settings import _join_server_url  # noqa: E402
check("...and read back as the same one", all(
    _join_server_url(P.say_address(u), "") == u for u in (
        "https://example.com:443/park", "http://127.0.0.1:8765",
        "http://127.0.0.1:9000", "https://box:9000",
        "http://example.com:9000/park")))
doors = {"good": "in"}
S.can_get_in = lambda kin, url, password=None: (
    doors.get(password if password is not None else
              kp.load_agent_config(kin).get("park_password"), "password"),
    "It didn't take that password.")
asked = []


class Asks(P._KinPasswordDialog):
    answers = {"Bracken": ["bad", "good"], "Fennel": [None]}

    def __init__(self, parent, kin, park, player):
        super().__init__(parent, kin, park, player)
        self.kin = kin

    def ShowModal(self):
        a = self.answers[self.kin].pop(0)
        asked.append(self.kin)
        if a is None:
            return wx.ID_CANCEL
        self.pw_field.SetValue(a)
        return wx.ID_OK


P._KinPasswordDialog = Asks
c = kp.load_agent_config("Sorrel")
c["park_password"] = "good"
kp.save_agent_config("Sorrel", c)
box = P.ParksDialog(None)
url = "https://example.com:443/park"
box._send("The big park", url, url, [], KIN)
check("a kin whose password works isn't asked for one; a wrong one is asked again",
      asked == ["Bracken", "Bracken", "Fennel"], asked)
check("those who got in go there; the one who didn't isn't changed",
      S.who_goes(url) == ["Bracken", "Sorrel"]
      and not kp.load_agent_config("Fennel").get("park_server")
      and "Fennel still needs a password" in said[-1], (S.who_goes(url), said[-1]))
box._refresh()
check("the list says where each park is and who goes",
      box.parks_list.GetString(0)
      == "The big park, at example.com/park: Bracken and Sorrel",
      box.parks_list.GetString(0))
one = P._ParkDialog(None, "The big park", url)
check("a park's window has the kin who go there ticked",
      one.kin_ticks.ticked() == ["Bracken", "Sorrel"])
one.Destroy()
box._send("The big park", url, "https://example.org:443", ["Bracken", "Sorrel"],
          ["Bracken"])
check("unticked goes home, and the rest follow a new address",
      S.who_goes("https://example.org:443") == ["Bracken"]
      and not kp.load_agent_config("Sorrel")["park_server"])
S.can_get_in = lambda *a, **k: ("away", "Couldn't reach it.")
box._send("X", "", "http://nowhere:8765", [], ["Fennel", "Sorrel"])
check("a park that doesn't answer: the kin are set to go, and it says so once",
      S.who_goes("http://nowhere:8765") == ["Fennel", "Sorrel"]
      and "haven't been tried" in said[-1])
box.Destroy()

keep = {}
dlg = ParkSettingsDialog(None, kp.load_agent_config("Fennel"),
                         keep.__setitem__, "Fennel")
dlg.saved_choice.SetSelection(1)
dlg._on_saved(None)
check("a saved park can be picked in one kin's own settings",
      dlg.server_field.GetValue() == "example.com/park"
      and dlg.saved_choice.IsShown())
dlg.Destroy()

print()
print(f"{len(_fails)} FAILED" if _fails else "ALL PASS")
sys.exit(1 if _fails else 0)
