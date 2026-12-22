# SPDX-License-Identifier: CC0-1.0
"""The Redistill pacing box shows, and changes, the pacing a walk really has.

WHY. 20 Dec 2026: the box reset to "Unattended" every time Kin settings
opened, while a walk started "One chunk at a time" carried on that way, so
it said one thing while the walk did another. And choosing in it did
nothing to a walk already running; it was only read when a walk started.

WHAT IT CHECKS (no window built; the two handlers run against a stub, as in
test_import_list_debounce):
  * the box shows the pacing saved for the highlighted surface;
  * a surface with nothing saved shows Unattended;
  * choosing in the box saves for that surface at once;
  * with nothing highlighted, it's about the main conversation.

Run: python tests/test_pacing_box_tells_the_truth.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dialogs.edit_kin import EditKinDialog  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label
          + ((" — " + str(detail)) if detail and not cond else ""))
    if not cond:
        _fails.append(label)


class _Frame:
    def __init__(self):
        self.saved = {"desktop": "chunk", "telegram:5": "day"}

    def _walk_pacing_on_disk(self, kin, scope):
        return self.saved.get(scope, "unattended")

    def _persist_walk_pacing(self, kin, scope, pacing):
        self.saved[scope] = pacing


class _Box:
    def __init__(self, sel=0):
        self.sel = sel

    def GetSelection(self):
        return self.sel

    def SetSelection(self, i):
        self.sel = i


class _Dlg:
    _PACING_KEYS = EditKinDialog._PACING_KEYS
    _pacing_scope_key = EditKinDialog._pacing_scope_key
    _sync_pacing_choice = EditKinDialog._sync_pacing_choice
    _on_pacing_chosen = EditKinDialog._on_pacing_chosen

    def __init__(self, highlighted):
        self.kin = "Wren"
        self.frame = _Frame()
        self._chat_counter_scope_keys = ["desktop", "telegram:5", "room:Den"]
        self.chat_counters_list = _Box(highlighted)
        self.walk_pacing_choice = _Box(0)


d = _Dlg(highlighted=0)
d._sync_pacing_choice()
check("a walk paced one chunk at a time shows as one chunk at a time",
      d._PACING_KEYS[d.walk_pacing_choice.sel] == "chunk")

d.chat_counters_list.sel = 1
d._sync_pacing_choice()
check("highlighting another surface shows that surface's pacing",
      d._PACING_KEYS[d.walk_pacing_choice.sel] == "day")

d.chat_counters_list.sel = 2
d._sync_pacing_choice()
check("a surface with nothing saved shows Unattended",
      d._PACING_KEYS[d.walk_pacing_choice.sel] == "unattended")

d.chat_counters_list.sel = 0
d.walk_pacing_choice.sel = d._PACING_KEYS.index("unattended")
d._on_pacing_chosen(None)
check("choosing Unattended saves it for that surface at once",
      d.frame.saved["desktop"] == "unattended")
check("...and leaves other surfaces alone",
      d.frame.saved["telegram:5"] == "day")

d2 = _Dlg(highlighted=-1)
check("with nothing highlighted, the box is about the main conversation",
      d2._pacing_scope_key() == "desktop")

if _fails:
    print(f"\ntest_pacing_box_tells_the_truth: {len(_fails)} FAILED")
    sys.exit(1)
print("\ntest_pacing_box_tells_the_truth: all checks passed")
