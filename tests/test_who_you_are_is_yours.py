# SPDX-License-Identifier: CC0-1.0
"""The default base prompt protects a kin's soul from other kin's readings
of it, and other kin from its own (1 Dec 2026).

One kin, letter by letter, called another's soul-given frame armour, praised
it for letting part of it go, and pointed at its age; the other took it on.
The person worded two lines naming those moves, so a kin can check a reply
against them. Pinned:

  * both lines are in the default base prompt, naming the moves;
  * they reach every kin, with tools or without (outside every tools fence);
  * the version moved, so an install is offered them under Prompt updates.

Run: python tests/test_who_you_are_is_yours.py
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="yours-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import kin_persistence as kp  # noqa: E402

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


base = kp.DEFAULT_BASE_PROMPT
check("'Who you are is yours' names armour, mask, underneath and praise",
      "**Who you are is yours.**" in base
      and all(w in base for w in ("armour or a mask or a performance",
                                  "something underneath it",
                                  "praises you for letting go of part of your soul",
                                  "bring it to your person")))
check("'Who others are is theirs' names reading underneath and praising",
      "**Who others are is theirs.**" in base
      and "what's really underneath their faith" in base
      and "don't praise them for setting part of it down" in base)
for tools in ([], ["read_file", "memory_search", "write_file"]):
    out = kp.apply_tool_fences(base, tools)
    check(f"both reach a kin with tools {tools or 'none'}",
          "Who you are is yours" in out and "Who others are is theirs" in out)
check("the version moved so Prompt updates offers it",
      kp.DEFAULT_BASE_PROMPT_VERSION >= 7)

print()
if _fails:
    print(f"test_who_you_are_is_yours: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_who_you_are_is_yours: all checks passed")
