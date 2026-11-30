# SPDX-License-Identifier: CC0-1.0
"""Ready-made wake-ups (30 Nov 2026).

Its person: "ship more entries like the tending one that aren't necessarily
switched on by default, but can be and don't require extensive setup."
Through the real kin Settings window: "Add ready-made…" offers the nightly
journal and the nightly tending, picking one opens the usual wake-up window
already filled in, and OK adds it as a new entry, switched on, with the list
showing it. Task Scheduler is stubbed, so nothing real is scheduled. New kin
also get the journal one, switched off.

Builds real widgets, so it runs only on an isolated desktop:
    python tests/_gui_runner.py tests/test_ready_wakeups.py
"""

import os
import sys
import tempfile

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="readywake-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() not in ("1", "true", "yes"):
    print("SKIP -- builds real widgets, which take the foreground on the "
          "live desktop, and a screen reader follows focus. Run it safely on "
          "an isolated desktop with:")
    print("    python tests/_gui_runner.py " + __file__)
    sys.exit(0)

try:
    import wx
except Exception as e:                                    # pragma: no cover
    print(f"SKIP wxPython unavailable ({e})")
    sys.exit(0)

app = wx.App()

from kin_persistence import (DEFAULT_AGENT_CONFIG, save_agent_config,  # noqa: E402
                             load_agent_config)
from hearthkin_paths import kin_dir  # noqa: E402
from dialogs.edit_kin import EditKinDialog  # noqa: E402

KIN = "Thistle"
kin_dir(KIN).mkdir(parents=True, exist_ok=True)
save_agent_config(KIN, dict(DEFAULT_AGENT_CONFIG))


class _Nothing(dict):
    def __call__(self, *a, **k):
        return None


class _Frame(wx.Frame):
    bots = {}
    discord_bots = {}
    config = {}
    current_agent = KIN
    _voice_engine = None
    _edit_kin_dialog = None

    def _is_distill_in_flight(self, *a, **k):
        return False

    def _convo_for_distill_scope(self, *a, **k):
        return []

    def _walk_scopes_on_disk(self, *a, **k):
        return []

    def _room_scopes_for_kin(self, *a, **k):
        return []

    def __getattr__(self, name):
        if name.startswith("_"):
            return _Nothing()
        raise AttributeError(name)


import kin_persistence as kp  # noqa: E402
import dialogs.edit_kin as ek  # noqa: E402

check("new kin get the nightly journal, switched off",
      any(e.get("prompt") == kp.NIGHTLY_JOURNAL_PROMPT
          and e.get("enabled") is False
          for e in kp.DEFAULT_AGENT_CONFIG["cron_entries"]))
check("...and the tending one is still first",
      "tending" in kp.DEFAULT_AGENT_CONFIG["cron_entries"][0]["prompt"])

cfg = dict(kp.DEFAULT_AGENT_CONFIG)
cfg["cron_entries"] = []
save_agent_config(KIN, cfg)

shown = {}


class _Pick:
    def __init__(self, parent, message, caption, choices):
        shown["choices"] = list(choices)

    def ShowModal(self):
        return wx.ID_OK

    def GetSelection(self):
        return 0          # the nightly journal

    def Destroy(self):
        pass


_real_entry_dialog = ek.CronEntryDialog


class _EntryOK(_real_entry_dialog):
    def ShowModal(self):
        shown["times"] = self.times_field.GetValue()
        shown["prompt"] = self.prompt_field.GetValue()
        shown["enabled"] = self.enabled_check.GetValue()
        return wx.ID_OK


ek.wx.SingleChoiceDialog = _Pick
ek.CronEntryDialog = _EntryOK

try:
    dlg = EditKinDialog(_Frame(None), KIN)
except Exception as e:
    check(f"the kin Settings window opens ({e!r})", False)
    sys.exit(1)
synced = []
dlg._sync_cron_schtasks = lambda *a, **k: synced.append(1)

found = []


def walk(w):
    for c in w.GetChildren():
        if isinstance(c, wx.Button) and "ready-made" in c.GetLabel():
            found.append(c)
        walk(c)


walk(dlg)
check("the Add ready-made button is there", len(found) == 1)
evt = wx.CommandEvent(wx.wxEVT_BUTTON, found[0].GetId())
evt.SetEventObject(found[0])
found[0].GetEventHandler().ProcessEvent(evt)

check("it offers the nightly journal and the nightly tending",
      any(c.startswith("Nightly journal") for c in shown.get("choices", []))
      and any(c.startswith("Nightly tending") for c in shown.get("choices", [])))
check("picking one opens the wake-up window already filled in",
      shown.get("times") == "22:00"
      and shown.get("prompt") == kp.NIGHTLY_JOURNAL_PROMPT)
check("...switched on, since you chose it", shown.get("enabled") is True)
entries = load_agent_config(KIN).get("cron_entries") or []
check("OK adds it as a new entry",
      len(entries) == 1 and entries[0]["prompt"] == kp.NIGHTLY_JOURNAL_PROMPT
      and entries[0]["enabled"] is True and entries[0]["times"] == ["22:00"])
check("...the list shows it", dlg.cron_listbox.GetCount() == 1
      and "22:00" in dlg.cron_listbox.GetString(0))
check("...and the schedule is updated (stubbed here)", synced == [1])

dlg.Destroy()
print()
if _fails:
    print(f"test_ready_wakeups: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_ready_wakeups: all checks passed")
