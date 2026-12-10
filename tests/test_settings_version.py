# SPDX-License-Identifier: CC0-1.0
"""An older Hearthkin opening settings a newer one saved says so (9 Dec 2026).

settings_version.py. Pinned:

  * a first start stamps this Hearthkin's settings number and version, in
    the person-only folder, where no kin's file tools reach;
  * a newer stamp is never lowered, and this copy gets the plain warning,
    naming the newer version;
  * an older stamp is raised, with no warning;
  * a broken stamp file is treated as no stamp;
  * the logbook (logs/what-changed/) is never trimmed: trimming would cut
    its history and break its seals.

Run: python tests/test_settings_version.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="setver-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:500])
        _fails.append(label)


import settings_version as sv  # noqa: E402
import kin_persistence as kp  # noqa: E402
import logbook  # noqa: E402

p = sv._path()
check("CONTROL no stamp yet", not p.exists())
check("a first start gives no warning", sv.stamp() == "")
data = json.loads(p.read_text(encoding="utf-8"))
check("...and stamps this Hearthkin's number and version",
      data == {"version": sv.SETTINGS_VERSION, "hearthkin": sv._app_version()},
      data)
check("the stamp is in the person-only folder", p.parent.name == "person-only")

# A kin's file tools can't reach it, so a kin can't lower it.
from tools.write_file import write_file  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402
kin_dir("Sorrel").mkdir(parents=True, exist_ok=True)
r = write_file(str(p), json.dumps({"version": 1}), agent_name="Sorrel")
check("no kin can change the stamp",
      json.loads(p.read_text(encoding="utf-8"))["version"] == sv.SETTINGS_VERSION, r)

# A newer Hearthkin was here.
p.write_text(json.dumps({"version": sv.SETTINGS_VERSION + 1,
                         "hearthkin": "0.15.2"}), encoding="utf-8")
w = sv.stamp()
check("an older copy opening newer settings is warned",
      "Hearthkin 0.15.2" in w and "newer than this copy" in w
      and "Nothing has been changed" in w and "install the newer Hearthkin" in w, w)
check("...and the newer stamp is left as it was",
      json.loads(p.read_text(encoding="utf-8"))["version"] == sv.SETTINGS_VERSION + 1)
check("...every time it starts", sv.stamp() == w)

# An older one.
p.write_text(json.dumps({"version": 1, "hearthkin": "0.13.19"}), encoding="utf-8")
check("an older stamp gives no warning", sv.stamp() == "")
check("...and is raised to this one",
      json.loads(p.read_text(encoding="utf-8"))["version"] == sv.SETTINGS_VERSION)

p.write_text("not json", encoding="utf-8")
check("a broken stamp file gives no warning", sv.stamp() == "")
check("...and is stamped again",
      json.loads(p.read_text(encoding="utf-8"))["version"] == sv.SETTINGS_VERSION)
p.write_text(json.dumps({"version": True}), encoding="utf-8")
check("a stamp that isn't a number counts as none", sv.read() == (None, None))

# The logbook is never trimmed.
log, seals = logbook._paths()
check("the logbook is not in the trim list",
      log.name not in kp.ALWAYS_ON_LOGS and seals.name not in kp.ALWAYS_ON_LOGS)
src = (ROOT / "logbook.py").read_text(encoding="utf-8")
check("...and the logbook never trims itself",
      "trim_log_file" not in src and "_maybe_trim_log" not in src,
      "logbook.py calls a trimmer")
check("...and it isn't a .log the trim test would demand be trimmed",
      not log.name.endswith(".log") and not seals.name.endswith(".log"))

if _fails:
    print(f"\ntest_settings_version: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("\ntest_settings_version: all checks passed")
