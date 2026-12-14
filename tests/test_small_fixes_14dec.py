# SPDX-License-Identifier: CC0-1.0
"""Five small program bugs found in the 14 Dec 2026 guide audit, pinned.

  * A new room keeps its two sharing boxes (found 22 Nov 2026: saving a new
    room dropped both, so they were off until the room was edited again).
  * The ride-along window counts its own list ("the first seven"), instead
    of saying "five" after the list grew.
  * Park settings' Chat choice says a park block runs, not a '> command'
    (a '>' line has been a quote since 23 Nov 2026).
  * The tray menu gives every item its own letter (Usage stats and User
    guide both had U).
  * The distilling sound has its own row in Sound cues: a switch, a volume,
    a test, and how often it repeats; with nothing set, it follows the old
    master switch, so nobody hears a change they didn't ask for.

Builds real windows, so the runner puts it on a separate desktop.

Run: python tests/_gui_runner.py tests/test_small_fixes_14dec.py
"""

import os
import re
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("HEARTHKIN_HOME", tempfile.mkdtemp(prefix="fixes14-"))
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() not in ("1", "true", "yes"):
    print("SKIP -- builds real widgets; run on an isolated desktop with:")
    print("    python tests/_gui_runner.py " + __file__)
    sys.exit(0)

import wx  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail).replace("\n", "\n     "))
        _fails.append(label)


app = wx.App()
import kin_persistence as kp  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402

for k in ("Sorrel", "Bramble"):
    kin_dir(k).mkdir(parents=True, exist_ok=True)
    kp.save_agent_config(k, {"model": "test-model"})

# -- 1. a new room keeps its sharing boxes ------------------------------------
import frame.rooms_mixin as rm  # noqa: E402


class _FakeDialog:
    def __init__(self, *a, **k):
        pass

    def ShowModal(self):
        return wx.ID_OK

    def get_result(self):
        return {"name": "Hearth", "members": ["Sorrel", "Bramble"],
                "context_note": "", "max_auto_rounds": 10,
                "auto_inactivity_min": 15, "per_turn_token_cap": 2000,
                "distill_to_memory": True, "show_tool_calls": True,
                "show_block_actions": True,
                "private_sees": True, "sees_private": True}

    def Destroy(self):
        pass


class _Frame(rm.RoomsMixin):
    def _refresh_room_list(self, select=None):
        pass

    def _refresh_rooms_state(self):
        pass

    def _load_room(self, name):
        pass


rm.RoomEditDialog = _FakeDialog
f = _Frame()
f._on_new_room(None)
cfg = rm.load_room_config("Hearth") if hasattr(rm, "load_room_config") else None
if cfg is None:
    from kin_persistence import load_room_config
    cfg = load_room_config("Hearth")
check("a new room saves 'each kin's private chats include this room'",
      cfg.get("private_sees") is True, cfg)
check("...and 'this room gets each kin's private chats'",
      cfg.get("sees_private") is True, cfg)
from chat_helpers import sharing_settings  # noqa: E402
ps, sp = sharing_settings(kp.load_agent_config("Sorrel"))
check("...and the members' own settings say so, as an edited room's do",
      any("Hearth" in x for x in ps) and any("Hearth" in x for x in sp),
      (ps, sp))

# -- 2. ride-along counts its own list ----------------------------------------
from dialogs.ride_along import RideAlongDialog  # noqa: E402
from kin_persistence import RIDE_ALONG_BUILTINS  # noqa: E402
dlg = RideAlongDialog(None, "Sorrel", lambda *a: None)
intro = dlg.FindWindowByName("What this list does").GetValue()
check(f"the ride-along window says how many ride by default "
      f"({len(RIDE_ALONG_BUILTINS)})",
      "first seven" in intro and len(RIDE_ALONG_BUILTINS) == 7, intro)
dlg.Destroy()

# -- 3. park wording ------------------------------------------------------------
from dialogs.park_settings import _MODE_CHOICES  # noqa: E402
chat = dict(_MODE_CHOICES)["chat"]
check("Park settings' Chat choice says a park block runs",
      "park block" in chat and "> command" not in chat, chat)
off = dict(_MODE_CHOICES)["off"]
check("...and Off says the park tool still works, which it does",
      "tff tool still works" in off and "has no park" not in off, off)

# -- 4. tray letters -------------------------------------------------------------
src = (ROOT / "tray.py").read_text(encoding="utf-8")
labels = re.findall(r'menu\.Append\(wx\.ID_ANY,\s*"([^"]+)"', src)
letters = [m.group(1).lower() for l in labels
           for m in [re.search(r"&(\w)", l)] if m]
check("every tray menu item has its own letter",
      len(letters) == len(set(letters)) and len(letters) == len(labels),
      labels)

# -- 5. the distilling sound ------------------------------------------------------
from dialogs.sound_cues import SoundCuesDialog  # noqa: E402
conf = {"reply_chime": True, "chime_volume": 0.5}
saved = []
sd = SoundCuesDialog(None, conf, lambda: saved.append(True))
check("Sound cues has a row for the distilling sound",
      "distilling" in sd.rows)
chk, fld = sd.rows.get("distilling", (None, None))
check("...following the old master switch and volume until it's changed",
      chk is not None and chk.GetValue() is True and int(fld.GetValue()) == 50)
check("...with its own repeat field, default 20",
      int(sd.distilling_every_field.GetValue()) == 20)
chk.SetValue(False)
sd._commit("distilling")
check("...and switching it off saves it",
      conf["chime_stages"]["distilling"]["on"] is False, conf)
sd._commit_distilling_every(45)
check("...and so does its repeat", conf.get("chime_distilling_secs") == 45)
panel = sd.GetChildren()[0]
stops = [c for c in panel.GetChildren() if c.CanAcceptFocusFromKeyboard()]
all_labels = [c.GetLabel() for c in panel.GetChildren()]
ls = [m.group(1).lower() for l in all_labels
      for m in [re.search(r"(?<!&)&(\w)", l or "")] if m]
check("...and the window's shortcut letters are still all different",
      len(ls) == len(set(ls)), all_labels)
from frame.status_voice_mixin import StatusVoiceMixin  # noqa: E402


class _Cfg(StatusVoiceMixin):
    pass


s = _Cfg()
s.config = conf
check("the distilling sound reads its own switch",
      s._chime_setting("distilling")[0] is False)
sd.Destroy()

if _fails:
    print(f"\n{len(_fails)} check(s) failed")
    sys.exit(1)
print("\ntest_small_fixes_14dec: all checks passed")
