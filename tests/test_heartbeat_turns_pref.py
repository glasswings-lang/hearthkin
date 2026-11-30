# SPDX-License-Identifier: CC0-1.0
"""The "heartbeats take turns" switch is in Preferences (30 Nov 2026).

Its person: a kin on a small Mac needs heartbeats to wait their turn; someone
"running Ollama locally, maybe on some VPS" doesn't, so it should be a choice.
Through the real Preferences tab: the checkbox is there, on by default, its
spoken name says what it does, and unticking it saves the choice that the
heartbeat scan reads.

Builds real widgets, so it runs only on an isolated desktop:
    python tests/_gui_runner.py tests/test_heartbeat_turns_pref.py
"""

import json
import os
import sys
import tempfile

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="hbturns-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() not in ("1", "true", "yes"):
    print("SKIP -- builds real widgets. Run it on an isolated desktop with:")
    print("    python tests/_gui_runner.py " + __file__)
    sys.exit(0)

import wx  # noqa: E402

app = wx.App()

from frame.prefs_mixin import PrefsMixin  # noqa: E402
from frame.prefs_toggles_mixin import PrefsTogglesMixin  # noqa: E402
from frame_shared import CONFIG_FILE  # noqa: E402
from frame.cron_exec_mixin import CronExecMixin  # noqa: E402


class _Nothing:
    def __call__(self, *a, **k):
        return None


class _Frame(PrefsMixin, PrefsTogglesMixin, wx.Frame):
    def __init__(self):
        wx.Frame.__init__(self, None)
        self.config = {}
        self.statuses = []

    def _set_status(self, text):
        self.statuses.append(text)

    def __getattr__(self, name):
        if name.startswith("_"):
            return _Nothing()
        raise AttributeError(name)


frame = _Frame()
panel = wx.Panel(frame)
try:
    frame._build_prefs_tab(panel)
    check("the Preferences tab builds", True)
except Exception as e:
    check(f"the Preferences tab builds ({e!r})", False)
    sys.exit(1)

box = getattr(frame, "heartbeat_turns_check", None)
check("the take-turns checkbox is there", box is not None)
label = box.GetLabel() if box else ""
check("...its name says what it does",
      "take turns" in label and "cloud kin never wait" in label)
check("...on by default", box and box.GetValue() is True)

box.SetValue(False)
frame._on_heartbeat_turns_toggle(None)
saved = json.loads(open(CONFIG_FILE, encoding="utf-8").read())
check("unticking it saves the choice", saved.get("heartbeats_take_turns") is False)


class _Scan:
    _heartbeat_held = CronExecMixin._heartbeat_held
    _machine_of = staticmethod(CronExecMixin._machine_of)
    config = saved


import frame.cron_exec_mixin as mod  # noqa: E402
mod.load_agent_config = lambda k: {"model": "gemma4:31b"}
check("...and the heartbeat check reads it: local work no longer holds "
      "another local kin",
      _Scan()._heartbeat_held("A", {"model": "gemma4:31b"},
                              [("B", "B is replying")]) == [])

frame.Destroy()
print()
if _fails:
    print(f"test_heartbeat_turns_pref: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_heartbeat_turns_pref: all checks passed")
