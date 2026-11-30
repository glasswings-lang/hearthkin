# SPDX-License-Identifier: CC0-1.0
"""The journal nudge's number is in the kin's Settings window, Memory tab, so
the person changes it there, not in a file (30 Nov 2026, its person: "as long
as it's adjustable from my side, not just the config").

Through the real window: the box is there, its spoken name says what it does
and that 0 means never, it shows the default of 6, and typing a new number
and pressing Enter saves it for that kin.

Builds real widgets, so it runs only on an isolated desktop:
    python tests/_gui_runner.py tests/test_journal_nudge_field.py
"""

import os
import sys
import tempfile

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="journalfield-")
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


try:
    dlg = EditKinDialog(_Frame(None), KIN)
except Exception as e:
    check(f"the kin Settings window opens ({e!r})", False)
    print("%d FAILED" % len(_fails))
    sys.exit(1)
check("the kin Settings window opens", True)

field = getattr(dlg, "journal_nudge_field", None)
check("the journal nudge box is there", field is not None)
name = field.GetName() if field else ""
check("...its spoken name says what it does", "journal line" in name)
check("...and that 0 means never", "0 = never" in name)
check("...it shows the default, 6", field and field.GetIntValue() == 6)

field.ChangeValue("10")
field._commit(None)
check("a new number is saved for this kin",
      load_agent_config(KIN).get("journal_nudge_every") == 10)
field.ChangeValue("0")
field._commit(None)
check("...and 0 is saved too (off)",
      load_agent_config(KIN).get("journal_nudge_every") == 0)

dlg.Destroy()
print()
if _fails:
    print(f"test_journal_nudge_field: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_journal_nudge_field: all checks passed")
