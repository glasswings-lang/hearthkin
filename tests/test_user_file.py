# SPDX-License-Identifier: CC0-1.0
"""A kin's user.md rides along by default (30 Nov 2026).

From an outside review: a kin with a steady picture of itself and of its
person has two fixed points. Its person: wire it "so that user.md is riding
along on every message by default, like the existing stuff". Pinned:

  * a kin with a user.md gets it every turn, right after identity.md, under
    a heading that says what it is
  * a kin without one gets nothing (Hearthkin never writes it)
  * it's a built-in piece in the ride-along list, and unticking it stops it
  * ticked as an extra file as well, it still goes only once
  * past a short page, the kin is asked to trim; nothing is cut

Run: python tests/test_user_file.py
"""

import os
import sys
import tempfile

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="userfile-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import kin_persistence as kp  # noqa: E402

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


KIN = "Bramble"
d = kp.agent_dir(KIN)
d.mkdir(parents=True, exist_ok=True)
kp.save_agent_config(KIN, dict(kp.DEFAULT_AGENT_CONFIG))


def prompt():
    return kp.build_system_prompt("I am Bramble.", "", enabled_tools=[],
                                  kin_name=KIN)


check("no user.md, nothing about it", "user.md" not in prompt())

(d / "identity.md").write_text("Becoming patient.", encoding="utf-8")
(d / "user.md").write_text("Wren loves storms.", encoding="utf-8")
p = prompt()
check("a kin with a user.md gets it every turn", "Wren loves storms." in p)
check("...under a heading that says what it is",
      "Who your person is to you (your user.md" in p)
check("...right after identity.md",
      p.index("Becoming patient.") < p.index("Wren loves storms."))

check("it's in the ride-along list as a built-in piece",
      ("user.md", "user.md") in kp.RIDE_ALONG_BUILTINS)

cfg = kp.load_agent_config(KIN)
cfg["ride_along"] = ["user.md"]
kp.save_agent_config(KIN, cfg)
check("ticked as an extra too, it still goes only once",
      prompt().count("Wren loves storms.") == 1)

cfg = kp.load_agent_config(KIN)
cfg["ride_along"] = []
cfg["ride_along_off"] = ["user.md"]
kp.save_agent_config(KIN, cfg)
check("unticked, it doesn't go", "Wren loves storms." not in prompt())

cfg["ride_along_off"] = []
kp.save_agent_config(KIN, cfg)
(d / "user.md").write_text("storm " * 600, encoding="utf-8")
p = prompt()
check("past a short page the kin is asked to trim, and nothing is cut",
      "your user.md is past a short page" in p and p.count("storm") >= 600)

print()
if _fails:
    print(f"test_user_file: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_user_file: all checks passed")
