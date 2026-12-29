# SPDX-License-Identifier: CC0-1.0
"""The window that says a kin can't reply (29 Dec 2026): really made, by the code
that shows it, with its check box and both buttons.

Run: python tests/_gui_runner.py tests/test_ollama_missing_window.py
"""

import os
import sys
import tempfile

os.environ.setdefault("HEARTHKIN_HOME", tempfile.mkdtemp(prefix="missingwin-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() not in ("1", "true", "yes"):
    print("SKIP -- builds real widgets; run on an isolated desktop with:")
    print("    python tests/_gui_runner.py " + __file__)
    sys.exit(0)

import webbrowser  # noqa: E402
import wx  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        print("     " + repr(detail))
        _fails.append(label)


app = wx.App()
from dialogs.ollama_missing import OllamaMissingDialog  # noqa: E402
from frame.lifecycle_mixin import LifecycleMixin  # noqa: E402

seen, opened = [], []
webbrowser.open = opened.append
press, tick = wx.ID_CANCEL, False


def stand_in(self):
    seen.append(([(type(c).__name__, c.GetLabel() if not isinstance(c, wx.TextCtrl)
                   else c.GetValue()) for c in self.GetChildren()
                  if c.IsShown() and c.CanAcceptFocusFromKeyboard()],
                 self.GetTitle()))
    self.never.SetValue(tick)
    return press


OllamaMissingDialog.ShowModal = stand_in


class Main(wx.Frame):
    _closing = False
    show = LifecycleMixin._show_ollama_missing_dialog


main = Main(None)
main.config = {}
here = {"http://localhost:11434": [("Sorrel", "qwen3:8b")]}
away = {"http://10.0.0.5:11434": [("Fennel", "gemma3:12b")]}
main.show(here)
stops, title = seen[-1]
check("Tab goes through the message, the check box and the buttons",
      [s[0] for s in stops] == ["TextCtrl", "CheckBox"] + ["Button"] * 3
      and "ollama pull qwen3:8b" in stops[0][1]
      and stops[1][1] == "&Don't tell me this again"
      and [s[1] for s in stops[2:]] == ["&Try again", "&Get Ollama", "&Not now"],
      stops)
check("its title says who", title == "Sorrel can't reply right now", title)
check("Not now does nothing", not opened and not main.config)
press = wx.ID_OK
main.show(here)
check("Get Ollama opens the page", opened == ["https://ollama.com/download"], opened)
press = wx.ID_CANCEL
main.show(away)
check("for another computer there's nothing to download, only Try again",
      [x[1] for x in seen[-1][0][2:]] == ["&Try again", "&Not now"], seen[-1])

# ---- Try again, really pressed
import time  # noqa: E402
import audio  # noqa: E402
import dialogs.ollama_missing as OM  # noqa: E402
said = []
audio.nvda_speak = said.append


def try_again(dlg, answer):
    def ask():
        if isinstance(answer, Exception):
            raise answer
        return answer
    OM.ollama_not_answering = ask
    dlg.again.Command(wx.CommandEvent(wx.EVT_BUTTON.typeId, dlg.again.GetId()))
    for _ in range(60):
        time.sleep(0.02)
        wx.YieldIfNeeded()
        app.ProcessPendingEvents()
        if not dlg._trying:
            break


both = dict(away, **{"http://10.0.0.5:11434": [("Fennel", "a"), ("Sorrel", "a")]})
dlg = OllamaMissingDialog(main, dict(both, **here))
check("several kin on one computer are said together",
      "Fennel and Sorrel can't reply right now." in dlg.message.GetValue()
      and dlg.GetTitle() == "Some kin can't reply right now")
try_again(dlg, here)
check("one computer woken: it says who's still stuck, and stays open",
      said[0] == "Trying." and said[-1].startswith("Sorrel can't reply")
      and "Fennel" not in dlg.message.GetValue()
      and dlg.GetTitle() == "Sorrel can't reply right now" and dlg.again.IsShown(),
      (said, dlg.message.GetValue()))
try_again(dlg, OSError("x"))
check("if it couldn't check, it says so and changes nothing",
      "couldn't check" in said[-1] and "Sorrel" in dlg.message.GetValue(), said[-1])
try_again(dlg, {})
check("everyone's fine: it says so, and only Close is left",
      said[-1].startswith("Everyone can reply now")
      and [c.GetLabel() for c in dlg.GetChildren()
           if isinstance(c, wx.Button) and c.IsShown()] == ["&Close"], said[-1])
dlg.Destroy()

press, tick = wx.ID_CANCEL, True
main.show(here)
n = len(seen)
main.show(here)
check("ticked, it's remembered, and it doesn't come again",
      main.config.get("ollama_warning_dismissed") is True and len(seen) == n)

print()
print(f"{len(_fails)} FAILED" if _fails else "ALL PASS")
sys.exit(1 if _fails else 0)
