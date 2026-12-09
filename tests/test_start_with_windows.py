# SPDX-License-Identifier: CC0-1.0
"""Start with Windows tells the truth, and the installer's box works
(9 Dec 2026).

The installer showed "Start Hearthkin when Windows starts" and did nothing
with it, and Preferences called any login entry "on", so an entry left by a
run from the code folder went on starting that copy while the installed one
said it was starting itself. Wake-ups follow whichever copy opens, so they
ran from the code folder too. Pinned, against a stand-in registry (the real
one is never touched):

  * Preferences' check means "starts THIS copy": an entry for another copy
    is not "on", and is named;
  * the installed copy takes back an entry that starts another copy, and
    writes a line saying so; a copy run from the code folder never does,
    and nothing is turned on that was off;
  * `--start-with-windows on|off` sets the entry, as the installer runs it;
  * the installer script carries the box out, launches Hearthkin at the
    end as the person (not the administrator), no longer relaunches through
    Restart Manager, and shows no stray "&" on its checkboxes.

Run: python tests/test_start_with_windows.py
"""

import os
import re
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="startwin-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:500])
        _fails.append(label)


import windows_startup as ws  # noqa: E402


class FakeReg:
    """Just enough of winreg for windows_startup, in memory."""
    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self):
        self.values = {}

    class _Key:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def OpenKey(self, *a, **k):
        return self._Key()

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], 1

    def SetValueEx(self, key, name, _r, _t, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


reg = FakeReg()
ws._winreg = lambda: reg
NAME = ws._VALUE_NAME
SOURCE = r'"C:\Python\pythonw.exe" "C:\git-src\hearthkin-public\hearthkin.pyw"'
INSTALLED = r'"C:\Program Files\Glasswings\Hearthkin\Hearthkin.exe"'


def as_installed():
    sys.frozen = True
    sys.executable = INSTALLED.strip('"')


def as_source():
    if hasattr(sys, "frozen"):
        del sys.frozen
    sys.executable = r"C:\Python\python.exe"


real_exe = sys.executable
try:
    as_installed()
    reg.values = {NAME: SOURCE}
    check("an entry that starts the code folder is not 'on' for the installed copy",
          ws.is_enabled() and not ws.points_here())
    check("...and is named, so it can be heard", ws.entry_elsewhere() == SOURCE)
    old = ws.heal_if_elsewhere()
    check("the installed copy takes it back",
          old == SOURCE and reg.values[NAME] == INSTALLED and ws.points_here(),
          reg.values)
    log = Path(os.environ["HEARTHKIN_HOME"]) / "logs" / "windows_startup.log"
    check("...and writes a line saying what it was and what it is now",
          log.exists() and "hearthkin.pyw" in log.read_text(encoding="utf-8")
          and "Hearthkin.exe" in log.read_text(encoding="utf-8"))
    check("...once: an entry that already starts it is left alone",
          ws.heal_if_elsewhere() == "")

    reg.values = {}
    check("nothing is turned on that was off", ws.heal_if_elsewhere() == ""
          and NAME not in reg.values)

    as_source()
    reg.values = {NAME: INSTALLED}
    check("a copy run from the code folder never takes over login",
          ws.heal_if_elsewhere() == "" and reg.values[NAME] == INSTALLED)
    check("...and doesn't claim the installed copy's entry as its own",
          not ws.points_here() and ws.entry_elsewhere() == INSTALLED)

    as_installed()
    reg.values = {}
    check("--start-with-windows on sets the entry to this copy",
          ws.apply_cli(["--start-with-windows", "on"]) == 0
          and reg.values.get(NAME) == INSTALLED, reg.values)
    check("--start-with-windows off takes it away",
          ws.apply_cli(["--start-with-windows", "off"]) == 0 and NAME not in reg.values)
    check("without the flag, nothing happens", ws.apply_cli(["--cron"]) is None)
finally:
    if hasattr(sys, "frozen"):
        del sys.frozen
    sys.executable = real_exe

# The installer script.
iss = (ROOT / "installer" / "Hearthkin.iss").read_text(encoding="utf-8")
code = "\n".join(l for l in iss.splitlines() if not l.lstrip().startswith(";"))
run = code.split("[Run]", 1)[1].split("\n[", 1)[0] if "[Run]" in code else ""
check("the installer carries out its start-with-Windows box, as the person",
      re.search(r'Parameters: "--start-with-windows on";.*Tasks: startupicon;.*runasoriginaluser', run)
      is not None, run)
check("it offers to launch Hearthkin at the end, as the person",
      re.search(r'Description: "Launch Hearthkin";.*postinstall.*runasoriginaluser', run)
      is not None, run)
check("Restart Manager no longer relaunches it as the administrator",
      "RestartApplications=no" in code and "RestartApplications=yes" not in code)
tasks = code.split("[Tasks]", 1)[1].split("\n[", 1)[0]
check("no checkbox shows a stray '&'", "&" not in tasks, tasks)
check("hearthkin.pyw handles the flag before any window",
      (ROOT / "hearthkin.pyw").read_text(encoding="utf-8").find("apply_cli(sys.argv[1:])")
      < (ROOT / "hearthkin.pyw").read_text(encoding="utf-8").find("app = wx.App(False)"))

print()
if _fails:
    print(f"test_start_with_windows: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_start_with_windows: all checks passed")
