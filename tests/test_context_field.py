# SPDX-License-Identifier: CC0-1.0
"""The context window is an editable combo box (27 Nov 2026).

The person: "the amount of times that I've had to fucking calculate a
context thing to stick in there. ... I don't want the ability to type gone.
I want there to be a fucking combo box that you can also type into."

Pinned: the doublings 4K to 1M are offered with their real numbers; typing
any size still works, in tokens or with K or M; only sizes the model can
hold are offered; a model with a smaller maximum clamps and saves; the kin
settings window uses it. The control is built in a hidden frame.

Run: python tests/test_context_field.py
"""

import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() not in ("1", "true", "yes"):
    print("SKIP -- builds real widgets; run on an isolated desktop with:")
    print("    python tests/_gui_runner.py " + __file__)
    sys.exit(0)

import wx  # noqa: E402

from dialogs._shared import (_ContextField, context_label,  # noqa: E402
                             parse_context_value)

fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        fails.append(label)


# What the person might type or pick.
for text, want in (("131072", 131072), ("131,072", 131072), ("128K", 131072),
                   ("128k", 131072), (" 64 k ", 65536), ("1M", 1048576),
                   ("128K (131,072)", 131072), ("100000", 100000)):
    check(f"'{text}' reads as {want:,}", parse_context_value(text) == want)
check("words that aren't a size read as nothing",
      parse_context_value("lots") is None and parse_context_value("") is None)
check("a preset shows as '128K (131,072)'", context_label(131072) == "128K (131,072)")
check("1M shows as '1M (1,048,576)'", context_label(1048576) == "1M (1,048,576)")
check("any other size shows as its plain number", context_label(100000) == "100000")

app = wx.App(False)
frame = wx.Frame(None)
saved = []
f = _ContextField(frame, value=8192, min_val=256, max_val=1048576,
                  on_commit=saved.append, name="Context window")
items = [f.GetString(i) for i in range(f.GetCount())]
check("it offers every doubling from 4K to 1M",
      items[0] == "4K (4,096)" and items[-1] == "1M (1,048,576)" and len(items) == 9)
check("it starts showing the saved size", f.GetValue() == "8K (8,192)")
check("it's named for the screen reader", f.GetName() == "Context window")

f.SetSelection(items.index("128K (131,072)"))
f._commit(None)
check("picking 128K saves 131,072", saved[-1] == 131072 and f.GetIntValue() == 131072)

f.ChangeValue("100,000")
f._commit(None)
check("typing your own size still works", saved[-1] == 100000 and f.GetValue() == "100000")

f.ChangeValue("256k")
f._commit(None)
check("typing with K works too", saved[-1] == 262144 and f.GetValue() == "256K (262,144)")

f.ChangeValue("nonsense")
f._commit(None)
check("typing something that isn't a size keeps the last good one",
      f.GetIntValue() == 262144 and saved[-1] == 262144)

n = len(saved)
clipped = f.SetMaxValue(200000)
check("a model whose maximum is lower clamps the size, saves it and says so",
      clipped == 200000 and saved[-1] == 200000 and len(saved) == n + 1)
items = [f.GetString(i) for i in range(f.GetCount())]
check("...and stops offering sizes it can't hold", items[-1] == "128K (131,072)")
check("a model with room doesn't change anything", f.SetMaxValue(1048576) is None)

# Each arrow press saves the size it lands on, like the kin box; the list
# always knows which size is current (6 Dec 2026). Keys go straight to the
# box's own window, so nothing reaches the person's desktop.
import ctypes  # noqa: E402
_u = ctypes.windll.user32
frame.Show()
saved.clear()
g = _ContextField(frame, value=65536, min_val=256, max_val=1048576,
                  on_commit=saved.append, name="Context window")
g.SetFocus()
check("the list already points at the size shown, not at nothing",
      g.GetSelection() == g.FindString("64K (65,536)"))
g.SetMaxValue(1048576)   # what the kin window does once it knows the model
check("...and still does after the list is rebuilt for the model",
      g.GetSelection() == g.FindString("64K (65,536)"))
_edit = _u.FindWindowExW(g.GetHandle(), None, "Edit", None)


def _press(vk):
    _u.SendMessageW(_edit, 0x0100, vk, 0)
    _u.SendMessageW(_edit, 0x0101, vk, 0)
    wx.Yield()


_press(0x26)   # Up
check("the first Up arrow moves (it used to go nowhere) and saves",
      g.GetValue() == "32K (32,768)" and saved == [32768])
for _ in range(3):
    _press(0x26)
check("arrowing up reaches 4K, saving each size it lands on",
      g.GetValue() == "4K (4,096)" and saved == [32768, 16384, 8192, 4096])
g.ChangeValue("256k")
g._commit(None)
check("a typed size saves on Enter, and the list moves to it",
      saved[-1] == 262144 and g.GetSelection() == g.FindString("256K (262,144)"))
_press(0x28)
check("...so the next arrow goes on from there, not from where it was",
      g.GetValue() == "512K (524,288)" and saved[-1] == 524288)
g.Destroy()

src = open(os.path.join(HERE, "dialogs", "edit_kin.py"), encoding="utf-8").read()
check("the kin settings window uses it for the context window",
      "self.ctx_spin = _ContextField(" in src)

frame.Destroy()
print()
if fails:
    print(f"{len(fails)} FAILED")
    sys.exit(1)
print("test_context_field: all checks passed")
