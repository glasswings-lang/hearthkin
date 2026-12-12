# SPDX-License-Identifier: CC0-1.0
"""The Places window: what a screen reader meets, and what it saves
(1 Dec 2026).

Builds the real window on the isolated desktop and checks: focus starts on
the list; the explainer, list, "Can write here", the buttons are reachable by
Tab and named; each place reads out what it is, where, and whether the kin
can write; "Can write here" follows the selection and changes the line;
adding something broad asks first and a No adds nothing; the person-only
folder can't be added; Remove and Save write the list where kin can't reach;
and Kin settings' Tools tab has the button that opens it.

Run: python tests/_gui_runner.py tests/test_places_window.py
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("HEARTHKIN_HOME", tempfile.mkdtemp(prefix="placeswin-"))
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

from hearthkin_paths import config_dir, kin_dir  # noqa: E402
from tools import _places  # noqa: E402

for k in ("Sorrel", "Bramble"):
    kin_dir(k).mkdir(parents=True, exist_ok=True)
    (kin_dir(k) / "soul.md").write_text(f"I am {k}.", encoding="utf-8")
books = Path(tempfile.mkdtemp(prefix="books-"))

app = wx.App()
from dialogs.places import PlacesDialog  # noqa: E402

dlg = PlacesDialog(None, "Sorrel")
panel = dlg.FindWindowByName("What this list does").GetParent()
stops = [c for c in panel.GetChildren() if c.CanAcceptFocusFromKeyboard()]
names = [c.GetName() for c in stops]
labels = [c.GetLabel() for c in stops]
check("focus starts on the list", wx.Window.FindFocus() is dlg.lst)
check("the explainer and the list are reachable by Tab and named",
      "What this list does" in names and "Places" in names, names)
check("Can write here, Add folder, Add file, Remove, Save, Cancel are all reachable",
      all(any(want in l for l in labels) for want in
          ("Can &write here", "Only while &talking", "Add &folder", "Add f&ile",
           "&Remove", "&Save", "&Cancel")),
      labels)
lines = [dlg.lst.GetString(i) for i in range(dlg.lst.GetCount())]
check("each place reads out what it is, where, and read and write",
      len(lines) == 3 and lines[0].startswith("The kin inbox:")
      and lines[1].startswith("The house folder, shared by every kin:")
      and lines[2].startswith("The logbook of what changed, shared by every kin:")
      and all(l.endswith("read and write") for l in lines[:2])
      and lines[2].endswith("read only"), lines)

dlg.lst.SetSelection(1)
dlg._sync_write()
check("Can write here follows the selection", dlg.write_check.GetValue())
dlg.write_check.SetValue(False)
dlg._on_write(None)
check("...and unticking it changes the line to read only",
      dlg.lst.GetString(1).endswith("read only"))
check("Only while talking starts unticked, so nothing changes for old places",
      not dlg.chat_only_check.GetValue())
dlg.chat_only_check.SetValue(True)
dlg._on_chat_only(None)
check("...ticking it says so in the line (12 Dec 2026)",
      dlg.lst.GetString(1).endswith("read only, only while talking"),
      dlg.lst.GetString(1))
dlg.lst.SetSelection(2)
dlg._sync_write()
check("...and it follows the selection", not dlg.chat_only_check.GetValue())

asked = []
msg = dlg.add_path(str(Path.home()), confirm=lambda q: asked.append(q) or False)
check("adding the whole home folder asks first, and No adds nothing",
      asked and "home folder" in asked[0] and msg == "Not added."
      and dlg.lst.GetCount() == 3, (asked, msg))
asked.clear()
msg = dlg.add_path(str(kin_dir("Bramble")), confirm=lambda q: asked.append(q) or False)
check("adding another kin's folder asks first, naming that kin",
      asked and "Bramble" in asked[0], asked)
msg = dlg.add_path(str(config_dir() / "person-only"))
check("the person-only folder can't be added", "only you decide" in msg
      and dlg.lst.GetCount() == 3, msg)
msg = dlg.add_path(str(books))
check("an ordinary folder is added, read only to begin with",
      msg == "" and dlg.lst.GetCount() == 4
      and dlg.lst.GetString(3).startswith("Folder:")
      and dlg.lst.GetString(3).endswith("read only"), dlg.lst.GetString(3))
dlg.lst.SetSelection(0)
dlg._on_remove(None)
check("Remove takes the selected place off",
      dlg.lst.GetCount() == 3 and dlg.lst.GetString(0).startswith("The house folder"))

dlg.EndModal = lambda code: None
dlg._on_save(None)
saved = _places.load_raw("Sorrel")
check("Save writes the list where kin can't reach it",
      saved == [{"path": "house", "write": False, "chat_only": True},
                {"path": "logbook", "write": False},
                {"path": str(books.resolve()), "write": False}], saved)
dlg.Destroy()

# The button in Kin settings.
src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dialogs", "edit_kin.py"), encoding="utf-8").read()
check("Kin settings' Tools tab has the Places button",
      'label="&Places this kin can reach…"' in src and "_on_open_places" in src)

print()
if _fails:
    print(f"test_places_window: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_places_window: all checks passed")
