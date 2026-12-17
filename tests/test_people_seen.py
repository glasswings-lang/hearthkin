# SPDX-License-Identifier: CC0-1.0
"""Setting up someone heard in a group, by name; and messaging the kin
directly as its own choice (17 Dec 2026).

The person: "How are we going to get the IDs of people, especially in
groups, where this matters? Right now IDs are only used to mute." Agreed:
one entry per person, the same in every group; tools in a group don't open
the kin's direct messages to them.

Pinned, in the real Kin settings window (isolated desktop):
  * everyone the kin heard in its Telegram groups (or Discord channels) is
    listed by name and where, minus anyone already set up;
  * picking one opens the person window with their ID and name filled in
    and "May send this kin direct messages" unticked;
  * saved, they have their ticked tools but are NOT on the direct-message
    list, and the people list shows them, marked groups only;
  * editing them keeps it that way unless the box is ticked;
  * someone added the usual way may message directly, as before;
  * the new controls' Alt letters clash with nothing on their tab.

Run: python tests/_gui_runner.py tests/test_people_seen.py
"""

import json
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("HEARTHKIN_HOME", tempfile.mkdtemp(prefix="seen-"))
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() not in ("1", "true", "yes"):
    print("SKIP -- builds real widgets; run on an isolated desktop with:")
    print("    python tests/_gui_runner.py " + __file__)
    sys.exit(0)

import wx  # noqa: E402

app = wx.App()
import kin_persistence as kp  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail).replace("\n", "\n     "))
        _fails.append(label)


KIN = "Thistle"
kin_dir(KIN).mkdir(parents=True, exist_ok=True)
cfg = dict(kp.DEFAULT_AGENT_CONFIG)
cfg["model"] = "test-model"
cfg["telegram"] = dict(kp.DEFAULT_TELEGRAM_CONFIG)
cfg["telegram"].update({"allow_from": ["1001"],
                        "user_tools": {"1001": ["read_file"]},
                        "groups": {"-500": {"label": "Garden table",
                                            "policy": "always"}}})
kp.save_agent_config(KIN, cfg)
kp.save_kin_tools(KIN, ["read_file", "web_search"])
# The kin heard two people in the group; one (1001) is already set up.
hist = {"group:-500": [
    {"role": "user", "content": "[Bee] hi", "sender_id": 2002,
     "sender_name": "Bee"},
    {"role": "assistant", "content": "hello"},
    {"role": "user", "content": "[Ro] hey", "sender_id": 1001,
     "sender_name": "Ro"},
]}
(kin_dir(KIN) / "telegram_history.json").write_text(
    json.dumps({"histories": hist}), encoding="utf-8")

from people_seen import seen_people  # noqa: E402
cfg = kp.load_agent_config(KIN)
cfg["discord"] = dict(kp.DEFAULT_DISCORD_CONFIG)
cfg["discord"]["channel_entries"] = {"777": {"label": "Studio",
                                             "policy": "always"}}
kp.save_agent_config(KIN, cfg)
kp.save_discord_history(KIN, {"777": [
    {"role": "user", "content": "[Fen] hi", "sender_id": "3003",
     "sender_name": "Fen"}]})
dseen = seen_people(KIN, "discord")
check("people heard in a Discord channel are found too, by name and where",
      any(p["id"] == "3003" and p["name"] == "Fen" and p["where"] == ["Studio"]
          for p in dseen), dseen)
seen = seen_people(KIN, "telegram")
check("people heard in a group are found, by name and where",
      any(p["id"] == "2002" and p["name"] == "Bee"
          and p["where"] == ["Garden table"] for p in seen), seen)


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


from dialogs.edit_kin import EditKinDialog  # noqa: E402
import dialogs.person_window as pw  # noqa: E402

dlg = EditKinDialog(_Frame(None), KIN)
choices = dlg.seen_choices("telegram")
check("the pick list offers who isn't set up yet, by name and group",
      [c[0] for c in choices] == ["Bee, in Garden table (2002)"],
      [c[0] for c in choices])

# Drive the person window as a person would, through the real flow.
opened = {}
real_show = pw.PersonWindow.ShowModal


def fake_show(self):
    opened["id"] = self.id_field.GetValue()
    opened["name"] = self.label_field.GetValue()
    opened["direct"] = self.direct_check.GetValue()
    self.set_tools(["web_search"])
    return wx.ID_OK


pw.PersonWindow.ShowModal = fake_show
try:
    dlg._person_window_flow("telegram", prefill=choices[0][1])
finally:
    pw.PersonWindow.ShowModal = real_show
check("the person window opens with their ID and name filled in",
      opened.get("id") == "2002" and opened.get("name") == "Bee", opened)
check("...and direct messages unticked", opened.get("direct") is False)
tg = kp.load_agent_config(KIN).get("telegram") or {}
check("saved: their ticked tools", (tg.get("user_tools") or {}).get("2002")
      == ["web_search"], tg.get("user_tools"))
check("...but NOT on the direct-message list",
      "2002" not in [str(x) for x in tg.get("allow_from") or []],
      tg.get("allow_from"))
rows = [dlg.tg_users_list.GetString(i)
        for i in range(dlg.tg_users_list.GetCount())]
check("the people list shows them, marked groups only",
      any("2002" in r and "groups only" in r for r in rows), rows)
check("...and someone added the usual way isn't marked",
      any("1001" in r and "groups only" not in r for r in rows), rows)
check("once set up, they're no longer offered", dlg.seen_choices("telegram")
      == [])

# Edit keeps direct messages off unless ticked.
pw.PersonWindow.ShowModal = lambda self: (opened.__setitem__(
    "direct_on_edit", self.direct_check.GetValue()), wx.ID_OK)[1]
try:
    dlg._person_window_flow("telegram", "2002")
finally:
    pw.PersonWindow.ShowModal = real_show
tg = kp.load_agent_config(KIN).get("telegram") or {}
check("editing them opens with direct messages still off",
      opened.get("direct_on_edit") is False
      and "2002" not in [str(x) for x in tg.get("allow_from") or []])

# Added the usual way: direct messages on.
w = pw.PersonWindow(None, "telegram", "", None, kin=KIN)
check("someone added the usual way may message directly, as before",
      w.get_direct() is True)
w.Destroy()

# Letters: the new controls clash with nothing on their screen.
def letters(win):
    out = {}

    def walk(x):
        for c in x.GetChildren():
            lab = c.GetLabel() if hasattr(c, "GetLabel") else ""
            m = re.search(r"&([A-Za-z])", (lab or "").replace("&&", ""))
            if m and c.IsShown():
                out.setdefault(m.group(1).lower(), []).append(lab)
            walk(c)
    walk(win)
    return {k: v for k, v in out.items() if len(v) > 1}


nb = dlg.notebook
for i in range(nb.GetPageCount()):
    if nb.GetPageText(i) in ("Telegram", "Discord"):
        clash = letters(nb.GetPage(i))
        check(f"the {nb.GetPageText(i)} tab's letters are all different",
              not clash, clash)
w = pw.PersonWindow(None, "telegram", "", None, kin=KIN)
check("the person window's letters are all different", not letters(w),
      letters(w))
w.Destroy()
dlg.Destroy()

if _fails:
    print(f"\n{len(_fails)} check(s) failed")
    sys.exit(1)
print("\ntest_people_seen: all checks passed")
