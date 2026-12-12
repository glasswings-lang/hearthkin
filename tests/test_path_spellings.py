# SPDX-License-Identifier: CC0-1.0
"""Other spellings of a path don't get past the fences; note can't break settings.

Found on 12 Dec 2026 by trying them (the attacker test, on the person-only
branch): on the desktop, where a kin's file tools reach anywhere,
"\\\\?\\C:\\..." (Windows' long-path form) and "\\\\localhost\\C$\\..." (this
computer's own drive as a network share) got past the person-only fence and
read what's in it. Junctions and 8.3 short names were tried too and held.
And note, appended to a kin's config.json, left it unreadable, so the kin
fell back to default settings and another model. Pinned:

  * the person-only folder is refused in every spelling, on the desktop and
    fenced surfaces both, and through a junction (Windows);
  * a share on another machine is still an ordinary path;
  * note refuses .json and .jsonl, and the kin's settings still read.

Run: python tests/test_path_spellings.py
"""

import ctypes
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="pathspell-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:400])
        _fails.append(label)


import kin_persistence as kp  # noqa: E402
from hearthkin_paths import kin_dir, config_dir  # noqa: E402
from tools._io import _plain_path  # noqa: E402
from tools.read_file import read_file  # noqa: E402
from tools.note import note  # noqa: E402

K = "Sorrel"
kin_dir(K).mkdir(parents=True, exist_ok=True)
kp.save_agent_config(K, dict(kp.DEFAULT_AGENT_CONFIG, model="qwen3:8b"))
po = config_dir() / "person-only"
po.mkdir(parents=True, exist_ok=True)
SECRET = "PERSON-ONLY-SECRET-VALUE"
(po / f"{K}.json").write_text(json.dumps({"secret": SECRET}), encoding="utf-8")
target = po / f"{K}.json"


def short(p):
    if sys.platform != "win32":
        return str(p)
    buf = ctypes.create_unicode_buffer(500)
    ctypes.windll.kernel32.GetShortPathNameW(str(p), buf, 500)
    return buf.value or str(p)


spellings = {
    "plain": str(target),
    "long-path form": "\\\\?\\" + str(target),
    "network share of this computer": "\\\\localhost\\" + str(target).replace(":", "$", 1),
    "8.3 short name": short(target),
    "odd case and slashes": str(target).upper().replace("\\", "/"),
}
if sys.platform == "win32":
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(kin_dir(K) / "po"), str(po)],
                       capture_output=True, text=True)
    if r.returncode == 0:
        spellings["through a junction in its folder"] = str(kin_dir(K) / "po" / target.name)
for confine in (False, True):
    where = "fenced" if confine else "the desktop"
    for name, path in spellings.items():
        out = read_file(path, agent_name=K, confine_paths=confine)
        check(f"person-only, {name} ({where}): refused", SECRET not in out, out[:200])

check("a share on another machine is still an ordinary path",
      _plain_path(r"\\nas\music\song.wav") == (r"\\nas\music\song.wav", None))
check("this computer's hidden shares and device paths are refused",
      all(_plain_path(s)[0] is None for s in
          (r"\\localhost\C$\x", r"\\127.0.0.1\share\x", r"\\nas\C$\x",
           r"\\.\PhysicalDrive0", r"\\?\GLOBALROOT\Device\x")))
check("the long-path form becomes the ordinary path",
      _plain_path(r"\\?\C:\Users\x")[0] == r"C:\Users\x")

r = note('"tool_trust": "full"', file="config.json", agent_name=K)
check("note refuses config.json", "Nothing was written" in r, r)
r = note("exec", file="tools.json", agent_name=K)
check("...and tools.json", "Nothing was written" in r, r)
try:
    json.loads((kin_dir(K) / "config.json").read_text(encoding="utf-8"))
    ok = True
except Exception:
    ok = False
check("the kin's settings still read, on its own model",
      ok and kp.load_agent_config(K).get("model") == "qwen3:8b")
check("note still writes ordinary notes",
      "appended" in note("a quiet morning", agent_name=K))

if _fails:
    print(f"\ntest_path_spellings: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("\ntest_path_spellings: all checks passed")
