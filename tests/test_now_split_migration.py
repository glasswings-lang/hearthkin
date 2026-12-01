# SPDX-License-Identifier: CC0-1.0
"""The one-time move when now.md became the kin's inner state (1 Dec 2026).

Until then every compaction saved its note INTO now.md, so an existing kin's
now.md holds its last handover. Without a move, an upgraded install would
send that handover with every message (now.md rides along by default now).
Its person caught it before release: "we didn't include a migration step at
all". Pinned:

  * the first time an existing kin is used, its now.md is copied to
    compaction-note.md, a dated copy kept in now/, and now.md cleared
  * it runs once: an inner state the kin writes afterwards is left alone
  * the old handover isn't sent as the kin's inner state
  * a compaction that comes first still moves the old note before writing
    the new one, and keeps both
  * a kin with no now.md is simply marked done
  * a kin that already has a compaction note keeps it

Run: python tests/test_now_split_migration.py
"""

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="nowsplit-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import kin_persistence as kp  # noqa: E402

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


def kin(name, now_text=None, note_text=None):
    d = kp.agent_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    kp.save_agent_config(name, dict(kp.DEFAULT_AGENT_CONFIG))
    if now_text is not None:
        (d / "now.md").write_text(now_text, encoding="utf-8")
    if note_text is not None:
        (d / "compaction-note.md").write_text(note_text, encoding="utf-8")
    return d


def prompt(name):
    return kp.build_system_prompt("soul", "", enabled_tools=[], kin_name=name)


HANDOVER = "Where things stand: staging 2506 pending, the release went out."
d = kin("Fern", now_text=HANDOVER)
p = prompt("Fern")
check("first use: the old handover moves to compaction-note.md",
      (d / "compaction-note.md").read_text(encoding="utf-8").strip() == HANDOVER)
check("...a dated copy is kept in now/",
      any(f.read_text(encoding="utf-8") == HANDOVER
          for f in (d / "now").glob("now-*.md")))
check("...now.md is cleared for the kin's inner state",
      not (d / "now.md").exists())
check("...and the old handover isn't sent as its inner state",
      HANDOVER not in p)

(d / "now.md").write_text("Calm, curious.", encoding="utf-8")
p = prompt("Fern")
check("it runs once: what the kin writes afterwards is left alone",
      (d / "now.md").read_text(encoding="utf-8") == "Calm, curious."
      and "Calm, curious." in p)

# A compaction before anything else: the old note is moved first, then the
# new one is written, and both are kept.
d = kin("Bracken", now_text="Old handover.")
kp.save_compaction_note("Bracken", "New handover.")
check("a compaction first still moves the old note before writing the new",
      (d / "compaction-note.md").read_text(encoding="utf-8").strip()
      == "New handover." and not (d / "now.md").exists())
check("...and keeps the old one",
      any(f.read_text(encoding="utf-8").strip() == "Old handover."
          for f in list((d / "compaction-notes").glob("*.md"))
          + list((d / "now").glob("*.md"))))

d = kin("Sedge")
prompt("Sedge")
check("a kin with no now.md is simply marked done",
      (d / ".now-split-done").exists() and not (d / "compaction-note.md").exists())

d = kin("Yarrow", now_text="Older handover.", note_text="Kept note.")
prompt("Yarrow")
check("a kin that already has a compaction note keeps it",
      (d / "compaction-note.md").read_text(encoding="utf-8") == "Kept note.")

# A real kin's now.md, as it stands, copied into a throwaway folder (the real
# file is only read). It's a thousand-word handover; after the move it isn't
# sent every turn.
real = Path.home() / ".hearthkin" / "kin" / "Tensor" / "now.md"
if real.exists():
    text = real.read_text(encoding="utf-8")
    d = kin("TensorCopy", now_text=text)
    p = prompt("TensorCopy")
    check("with a real kin's long handover: moved, and not sent every turn",
          (d / "compaction-note.md").read_text(encoding="utf-8").strip()
          == text.strip() and text.strip()[:200] not in p)
    check("...and the real file wasn't touched",
          real.read_text(encoding="utf-8") == text)
else:
    print("SKIP no real kin to copy")

print()
if _fails:
    print(f"test_now_split_migration: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_now_split_migration: all checks passed")
