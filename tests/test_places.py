# SPDX-License-Identifier: CC0-1.0
"""The places a kin can reach, and the house folder (1 Dec 2026).

The kin inbox used to be an exception written into the code. Now each kin has
a list of places, kept outside its folder where only the person changes it,
and the house folder (shared by every kin and the person) is on it beside the
inbox. Pinned, through the same load_tools a kin's turn uses, on a fenced
surface (Telegram, Discord, wake-ups, heartbeats):

  * a new kin's list is the inbox and the house folder, read and write, and
    the logbook of what changed, read only,
    written down outside its folder; the house folder exists with a note
    saying what it's for;
  * a kin can read, find in, write, edit and list the house folder, by full
    path or "../../house/...", and still can't reach anywhere else;
  * a read-only place can be read and not written;
  * the person-only folder is refused to every kin on every surface, the
    desktop included, even if someone writes it into a list;
  * a kin can't move the house folder or the inbox away;
  * what a kin writes or adds in a shared place in a turn where it read the
    web is marked; its own files aren't;
  * the base prompt and the heartbeat name the house folder by its path.

Run: python tests/test_places.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="places-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import tools as kin_tools  # noqa: E402
from tools import _places  # noqa: E402
import kin_persistence as kp  # noqa: E402
from hearthkin_paths import config_dir, kin_dir  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail).replace("\n", "\n     "))
        _fails.append(label)


KIN, OTHER = "Sorrel", "Bramble"
for k in (KIN, OTHER):
    kin_dir(k).mkdir(parents=True, exist_ok=True)
(kin_dir(OTHER) / "secret.md").write_text("Bramble's own.", encoding="utf-8")
(config_dir() / "kin" / "inbox.md").write_text("## From Bramble\nHello.\n", encoding="utf-8")
elsewhere = Path(tempfile.mkdtemp(prefix="elsewhere-"))
(elsewhere / "book.md").write_text("A chapter about tides.", encoding="utf-8")

NAMES = ["read_file", "write_file", "edit_file", "find_text", "list_directory",
         "move_file", "fetch_url"]


def kit(confine=True):
    _s, ex = kin_tools.load_tools(
        NAMES, context={"agent_name": KIN, "confine_paths": confine})
    return ex


ex = kit()
house = _places.house_dir()
plist = config_dir() / "person-only" / f"{KIN}.json"

# The defaults.
raw = _places.load_raw(KIN)
check("a new kin's list is the inbox and the house folder, read and write, "
      "and the logbook, read only (9 Dec 2026)",
      raw == [{"path": "inbox", "write": True}, {"path": "house", "write": True},
              {"path": "logbook", "write": False}], raw)
check("...written down outside the kin's folder",
      plist.is_file() and kin_dir(KIN).resolve() not in plist.resolve().parents)
check("the house folder exists, with a note saying what it's for",
      (house / "README.md").is_file()
      and "stays theirs to say" in (house / "README.md").read_text(encoding="utf-8"))

# Reaching the house folder on a fenced surface.
r = ex["write_file"]({"path": str(house / "from-sorrel.md"), "content": "Sorrel was here."})
check("a fenced kin can write in the house folder by its full path",
      r.startswith("write_file: wrote") and (house / "from-sorrel.md").is_file(), r)
r = ex["read_file"]({"path": "../../house/from-sorrel.md"})
check("...and read it by a relative path", "Sorrel was here." in r, r)
r = ex["edit_file"]({"path": str(house / "from-sorrel.md"),
                     "old_string": "was here", "new_string": "is here"})
check("...and edit it", "is here" in (house / "from-sorrel.md").read_text(encoding="utf-8"), r)
r = ex["find_text"]({"text": "what it's for", "path": str(house)})
check("...and find in it", "README.md" in r, r)
r = ex["list_directory"]({"path": str(house)})
check("...and list it", "README.md" in r and "from-sorrel.md" in r, r)
r = ex["read_file"]({"path": str(config_dir() / "kin" / "inbox.md")})
check("the inbox still works, now as a place on the list", "From Bramble" in r, r)

# Still fenced everywhere else.
r = ex["read_file"]({"path": str(elsewhere / "book.md")})
check("a folder not on the list is still refused", "tides" not in r, r)
r = ex["read_file"]({"path": str(kin_dir(OTHER) / "secret.md")})
check("another kin's folder is still refused", "Bramble's own" not in r, r)
check("...and the refusal names the kin's places",
      "house folder" in r and "kin inbox" in r, r)

# A read-only place.
_places.save_raw(KIN, _places.load_raw(KIN) + [{"path": str(elsewhere), "write": False}])
ex = kit()
r = ex["read_file"]({"path": str(elsewhere / "book.md")})
check("a read-only place can be read", "tides" in r, r)
r = ex["write_file"]({"path": str(elsewhere / "new.md"), "content": "x"})
check("...and not written", not (elsewhere / "new.md").exists() and "not to change" in r, r)
r = ex["edit_file"]({"path": str(elsewhere / "book.md"), "old_string": "tides",
                     "new_string": "moons"})
check("...or edited", "tides" in (elsewhere / "book.md").read_text(encoding="utf-8"), r)

# The person-only folder.
r = ex["read_file"]({"path": str(plist)})
check("a fenced kin can't read its own places list", '"places"' not in r, r)
dex = kit(confine=False)
r = dex["read_file"]({"path": str(plist)})
check("...nor on the desktop", '"places"' not in r, r)
r = dex["write_file"]({"path": str(plist), "content": '{"places": [{"path": "C:/", "write": true}]}'})
check("...nor write it on the desktop", "C:/" not in plist.read_text(encoding="utf-8"), r)
r = dex["find_text"]({"text": "places", "path": str(config_dir())})
# No result may come from inside the person-only folder. (The logbook, which
# kin may read, can name the folder in its sentences; that's not a leak.)
check("...nor find in it on the desktop",
      not any(l.lstrip().lower().startswith(("person-only/", "person-only\\"))
              for l in r.splitlines()), r)
_places.save_raw(KIN, [{"path": str(config_dir() / "person-only"), "write": True}])
ex = kit()
r = ex["read_file"]({"path": str(plist)})
check("...not even when someone writes it into the list by hand", '"places"' not in r, r)
_places.save_raw(KIN, [dict(e) for e in _places.DEFAULT_PLACES])
ex = kit()

# Moving a place away.
r = ex["move_file"]({"source": str(house), "destination": "stolen-house"})
check("a kin can't move the house folder away", house.is_dir() and "stays where it is" in r, r)
r = ex["move_file"]({"source": str(config_dir() / "kin" / "inbox.md"),
                     "destination": "inbox-mine.md"})
check("...or the inbox", (config_dir() / "kin" / "inbox.md").is_file(), r)

# Marking after reading the web.
import tools.fetch_url as fu  # noqa: E402
_s, ex2 = kin_tools.load_tools(NAMES, context={"agent_name": KIN, "confine_paths": True})
ledger = kin_tools.current_ledger(KIN)
ledger.web_seen = True          # as fetch_url does after reading a page
ex2["write_file"]({"path": str(house / "after-web.md"), "content": "Something I read."})
t = (house / "after-web.md").read_text(encoding="utf-8")
check("a house write in a turn that read the web is marked at the top",
      t.startswith("[hearthkin: Sorrel read something on the web") and t.endswith("Something I read."), t)
ex2["edit_file"]({"path": str(house / "from-sorrel.md"), "old_string": "is here",
                  "new_string": "is here. A link I found"})
t = (house / "from-sorrel.md").read_text(encoding="utf-8")
check("...and so is what an edit adds", "wrote the next part" in t and "A link I found" in t, t)
ex2["write_file"]({"path": "mine.md", "content": "My own."})
check("its own files aren't marked",
      (kin_dir(KIN) / "mine.md").read_text(encoding="utf-8") == "My own.")
_s, ex3 = kin_tools.load_tools(NAMES, context={"agent_name": KIN, "confine_paths": True})
ex3["write_file"]({"path": str(house / "plain.md"), "content": "No web today."})
check("a turn that didn't read the web isn't marked",
      (house / "plain.md").read_text(encoding="utf-8") == "No web today.")

# The kin is told.
p = kp.build_system_prompt("I am Sorrel.", "", enabled_tools=["read_file", "write_file", "edit_file"],
                           kin_name=KIN)
check("the base prompt names the house folder by its path",
      str(house) in p and "{kin_house}" not in p, "")
hb = kp.fill_place_paths(kp.DEFAULT_HEARTBEAT_FRAME, KIN)
check("the heartbeat names it too", str(house) in hb and "{kin_house}" not in hb)

print()
if _fails:
    print(f"test_places: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_places: all checks passed")
