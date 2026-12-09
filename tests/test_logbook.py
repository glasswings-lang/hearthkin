# SPDX-License-Identifier: CC0-1.0
"""The logbook of what changed (9 Dec 2026).

Every kin in the house asked for a record of every change before any new
lock, and the person asked for one they can read without knowing code.
Pinned, by driving the real tools and the real settings save:

  * a line is a plain dated sentence, and its seal checks;
  * a settings save through Hearthkin is written, with plain names, the
    old and new value, and who changed it; bookkeeping isn't; a secret
    never appears, only that it changed;
  * a new kin is one line, not every default;
  * a kin changing its own settings file or tools list with its file tools
    is written, as the kin's doing;
  * a kin moving a file, or replacing a whole one, is written; making a new
    file and small edits are not;
  * every command a kin runs is written, before it runs;
  * the person changing a kin's places is written; the first defaults are
    not; the logbook is offered once as a read-only place, and once taken
    off, stays off;
  * no kin's file tools can write in the logs folder, on any surface, the
    desktop included; they can read the logbook;
  * a line changed outside Hearthkin is caught, said in a line, and the
    chain carries on.

Run: python tests/test_logbook.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="logbook-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:700])
        _fails.append(label)


import logbook  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402
from kin_persistence import (DEFAULT_AGENT_CONFIG, load_agent_config,  # noqa: E402
                             save_agent_config, save_kin_tools)
from tools.write_file import write_file  # noqa: E402
from tools.edit_file import edit_file  # noqa: E402
from tools.move_file import move_file  # noqa: E402
from tools.read_file import read_file  # noqa: E402
from tools import _places  # noqa: E402

LOG, SEALS = logbook._paths()


def lines():
    return LOG.read_text(encoding="utf-8").splitlines() if LOG.exists() else []


def last():
    got = lines()
    return got[-1] if got else ""


def new_lines(n):
    return lines()[n:]


KIN = "Sorrel"
kin_dir(KIN).mkdir(parents=True, exist_ok=True)

# --- a plain line, sealed -------------------------------------------------
logbook.record("The moss won again.")
check("a line is a dated plain sentence",
      last().endswith("The moss won again.") and " 202" in last().split(".")[0]
      and ("am" in last() or "pm" in last()), last())
check("...and its seal checks", logbook.check() is None)

# --- settings through Hearthkin -------------------------------------------
n = len(lines())
save_agent_config(KIN, dict(DEFAULT_AGENT_CONFIG))
got = new_lines(n)
check("a new kin is one line, not every default",
      len(got) == 1 and "new kin, Sorrel" in got[0], got)

cfg = load_agent_config(KIN)
cfg["model"] = "kimi-k3"
cfg["num_predict"] = 4000
cfg["distill_offsets"] = {"desktop": 99}
cfg.setdefault("telegram", {})["bot_token"] = "123456:SECRET-TOKEN-VALUE"
n = len(lines())
save_agent_config(KIN, cfg)
got = new_lines(n)
check("a settings save is one line, saying it was in Hearthkin",
      len(got) == 1 and "Sorrel's settings were changed in Hearthkin" in got[0], got)
line = got[0] if got else ""
check("...with plain names and the old and new value",
      "its model is now kimi-k3 (it was " in line
      and "how long its replies can run (tokens) is now 4000" in line, line)
check("...leaving out bookkeeping", "distill" not in line, line)
check("...and never showing a secret",
      "SECRET-TOKEN-VALUE" not in LOG.read_text(encoding="utf-8")
      and "its Telegram bot's token changed (not shown)" in line, line)

n = len(lines())
cfg = load_agent_config(KIN)
cfg["distill_offsets"] = {"desktop": 150}
save_agent_config(KIN, cfg)
check("a save that only moves bookkeeping writes nothing", new_lines(n) == [],
      new_lines(n))

# --- a kin's own file tools on its settings -------------------------------
cfg_path = kin_dir(KIN) / "config.json"
text = cfg_path.read_text(encoding="utf-8")
n = len(lines())
r = edit_file("config.json", '"temperature": 0.7', '"temperature": 1.1',
              agent_name=KIN)
if '"temperature": 0.7' not in text:
    # whatever the default is, change it to something else
    data = json.loads(text)
    old = json.dumps(data["temperature"])
    r = edit_file("config.json", f'"temperature": {old}', '"temperature": 1.1',
                  agent_name=KIN)
got = new_lines(n)
check("a kin editing its own settings file is written as its own doing",
      len(got) == 1 and "Sorrel changed its own settings file with its file tools" in got[0]
      and "its temperature is now 1.1" in got[0], (r, got))

save_kin_tools(KIN, ["read_file"])
read_file("tools.json", agent_name=KIN)
n = len(lines())
r = write_file("tools.json", json.dumps({"enabled": ["read_file", "exec"]}),
               agent_name=KIN)
got = new_lines(n)
check("a kin changing its own tools list is written, naming the tool",
      len(got) == 1 and "changed its own tools list" in got[0]
      and "switched on exec" in got[0], (r, got))

# --- moving and replacing files --------------------------------------------
(kin_dir(KIN) / "notes.md").write_text("one\n", encoding="utf-8")
n = len(lines())
r = move_file("notes.md", "old/notes.md", agent_name=KIN)
got = new_lines(n)
check("a kin moving a file is written, in its own words for paths",
      len(got) == 1 and "Sorrel moved the file notes.md to old/notes.md." in got[0],
      (r, got))

n = len(lines())
write_file("fresh.md", "new\n", agent_name=KIN)
check("making a new file isn't written", new_lines(n) == [], new_lines(n))
n = len(lines())
write_file("fresh.md", "replaced\n", agent_name=KIN)
got = new_lines(n)
check("replacing a whole file is written",
      len(got) == 1 and "Sorrel replaced the whole of fresh.md" in got[0], got)
n = len(lines())
edit_file("fresh.md", "replaced", "edited", agent_name=KIN)
check("a small edit isn't written", new_lines(n) == [], new_lines(n))

# --- commands --------------------------------------------------------------
from tools.exec import exec as run_exec  # noqa: E402
n = len(lines())
out = run_exec("echo quiet", agent_name=KIN, timeout=60)
got = new_lines(n)
check("a command is written, as typed, with where it ran",
      len(got) == 1 and "Sorrel ran a command, in its own folder: echo quiet" in got[0],
      (out[:200], got))

# --- places ----------------------------------------------------------------
OTHER = "Bramble"
kin_dir(OTHER).mkdir(parents=True, exist_ok=True)
n = len(lines())
first = _places.load_raw(OTHER)
check("a new kin's first places aren't written as a change", new_lines(n) == [],
      new_lines(n))
check("...and include the logbook, read only",
      {"path": "logbook", "write": False} in first, first)
n = len(lines())
_places.save_raw(OTHER, first + [{"path": "C:/Books", "write": False}])
got = new_lines(n)
check("the person changing a kin's places is written",
      len(got) == 1 and "Bramble's places were changed in Hearthkin: added C:/Books (read only)" in got[0],
      got)
_places.save_raw(OTHER, [e for e in first if e["path"] != "logbook"])
check("the logbook taken off a list stays off",
      all(e["path"] != "logbook" for e in _places.load_raw(OTHER)),
      _places.load_raw(OTHER))
old_file = _places._places_file("Elder")
old_file.parent.mkdir(parents=True, exist_ok=True)
old_file.write_text(json.dumps({"places": [{"path": "inbox", "write": True}]}),
                    encoding="utf-8")
check("a list from before the logbook is offered it once",
      {"path": "logbook", "write": False} in _places.load_raw("Elder"),
      _places.load_raw("Elder"))

# --- the logs folder is Hearthkin's to write --------------------------------
for confine in (False, True):
    where = "fenced surfaces" if confine else "the desktop"
    r = write_file(str(LOG), "gone", agent_name=KIN, confine_paths=confine)
    check(f"no kin can write the logbook, on {where}",
          r.startswith("write_file:") and "only Hearthkin writes it" in r, r)
    r = edit_file(str(LOG), "moss", "grass", agent_name=KIN,
                  confine_paths=confine)
    check(f"...or edit it, on {where}", "only Hearthkin writes it" in r, r)
    r = move_file(str(LOG), "mine.txt", agent_name=KIN, confine_paths=confine)
    check(f"...or move it, on {where}", "only Hearthkin writes it" in r, r)
    r = read_file(str(LOG), agent_name=KIN, confine_paths=confine)
    check(f"...and it can read it, on {where}", "The moss won again." in r, r[:300])
check("the logbook's seals still check after all that", logbook.check() is None,
      logbook.check())

# --- something outside Hearthkin changes it --------------------------------
text = LOG.read_text(encoding="utf-8").replace("The moss won again.",
                                                "Nothing happened.")
LOG.write_text(text, encoding="utf-8")
check("a line changed outside Hearthkin is caught, at that line",
      logbook.check() == 1, logbook.check())
logbook.record("Next thing.")
got = lines()
check("...the next line written says so, plainly, before carrying on",
      any("changed outside Hearthkin, from the very first line on" in l for l in got)
      and got[-1].endswith("Next thing."), got[-3:])
check("...and the chain checks again from there", logbook.check() is None)

print()
if _fails:
    print(f"test_logbook: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_logbook: all checks passed")
