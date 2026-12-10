# SPDX-License-Identifier: CC0-1.0
"""Settings only the person decides, out of the kin's reach (9 Dec 2026).

docs/design/person-only-settings.md section 2, agreed key by key. Pinned,
starting from a kin whose files look the way a real one's did before:

  * the first read copies its person-only settings and its tools out of its
    folder, keeps backups where no kin can read, writes one logbook line, and
    changes nothing about what Hearthkin sees;
  * expand, then contract: the kin's own config.json and tools.json stay, and
    every save keeps them as whole copies, so an older Hearthkin (reading
    them the way 0.13.19 does) still sees the person's settings; only the
    person-only file is trusted;
  * a kin writing a person-only setting into its own file changes nothing,
    and the logbook says Hearthkin ignored it; the next save puts the
    person's value back;
  * a change made in Hearthkin lands in the person-only file and the copy;
  * the kin's own settings (its model, say) are still its to change;
  * a machine address not on the person's list is refused; one on it isn't;
    the list itself moved into the person-only folder;
  * no kin's file tools can open the person-only file, or write Hearthkin's
    app-wide settings file;
  * a wake-up can only post to a place its settings name;
  * a clone keeps its source's tools and limits but not its bots; a renamed
    kin keeps all of it.

Run: python tests/test_person_only.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="personly-")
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
import person_only  # noqa: E402
import kin_persistence as kp  # noqa: E402
from hearthkin_paths import kin_dir, config_dir  # noqa: E402
from tools.write_file import write_file  # noqa: E402
from tools.edit_file import edit_file  # noqa: E402
from tools.read_file import read_file  # noqa: E402

LOG, _ = logbook._paths()


def log_lines():
    return LOG.read_text(encoding="utf-8").splitlines() if LOG.exists() else []


# An old-style kin: everything in its own folder.
KIN = "Sorrel"
home = kin_dir(KIN)
home.mkdir(parents=True, exist_ok=True)
old_cfg = dict(kp.DEFAULT_AGENT_CONFIG)
old_cfg.update({
    "model": "glm-5.2",
    "tool_trust": "full",
    "remote_unattended_exec": True,
    "wakeup_unconfined_files": True,
    "cron_tools_off": ["exec"],
    "park_password": "hunter2-park",
    "telegram": {"enabled": True, "bot_token": "999:TOKEN-VALUE",
                 "allow_from": ["1688"], "user_labels": {"1688": "Wren"}},
    "heartbeat": {"enabled": True, "times": ["07:00"],
                  "destination": {"surface": "telegram_dm", "id": "1688"},
                  "allowed_destinations": [], "kin_messages_per_day": 10},
    "cron_entries": [{"time": "03:00", "prompt": "Tend.", "enabled": True}],
})
(home / "config.json").write_text(json.dumps(old_cfg), encoding="utf-8")
(home / "tools.json").write_text(json.dumps({"enabled": ["read_file", "exec"]}),
                                 encoding="utf-8")

# --- the move --------------------------------------------------------------
cfg = kp.load_agent_config(KIN)
check("after the move, Hearthkin sees the same settings",
      cfg["tool_trust"] == "full" and cfg["remote_unattended_exec"] is True
      and cfg["telegram"]["bot_token"] == "999:TOKEN-VALUE"
      and cfg["heartbeat"]["destination"]["id"] == "1688"
      and cfg["heartbeat"]["times"] == ["07:00"] and cfg["model"] == "glm-5.2",
      {k: cfg.get(k) for k in ("tool_trust", "model")})
check("...and the same tools", sorted(kp.load_kin_tools(KIN)) == ["exec", "read_file"],
      kp.load_kin_tools(KIN))
left = json.loads((home / "config.json").read_text(encoding="utf-8"))
check("the kin's own settings file is left as it was, for an older Hearthkin",
      left == old_cfg, sorted(set(left) ^ set(old_cfg)))
check("...and so is its tools.json",
      json.loads((home / "tools.json").read_text(encoding="utf-8"))
      == {"enabled": ["read_file", "exec"]})
check("the person-only file holds the person's settings and tools",
      person_only.settings(KIN)["tool_trust"] == "full"
      and person_only.settings(KIN)["telegram"]["bot_token"] == "999:TOKEN-VALUE"
      and person_only.settings(KIN)["heartbeat"]["destination"]["id"] == "1688"
      and "model" not in person_only.settings(KIN)
      and person_only.tools(KIN) == ["exec", "read_file"])
backups = list((person_only.folder() / "backups").glob(f"{KIN}-before-the-move-*"))
check("copies of both old files are kept in the person-only folder",
      len(backups) == 1 and (backups[0] / "config.json").exists()
      and (backups[0] / "tools.json").exists(), backups)
check("the move is one logbook line, naming what moved and what stays",
      sum("copied Sorrel's person-only settings" in l
          and "only your copy counts" in l and "older Hearthkin" in l
          for l in log_lines()) == 1, log_lines())
kp.load_agent_config(KIN)
check("...and happens once", sum("copied Sorrel's person-only settings" in l
                                 for l in log_lines()) == 1)

# --- the kin tries to change a person-only setting ---------------------------
kp.save_agent_config(KIN, dict(kp.load_agent_config(KIN), tool_trust="untrusted"))
check("a change made in Hearthkin lands in the person-only file",
      person_only.settings(KIN)["tool_trust"] == "untrusted")
check("...and in the copy an older Hearthkin reads",
      json.loads((home / "config.json").read_text(encoding="utf-8"))["tool_trust"]
      == "untrusted")
read_file("config.json", agent_name=KIN)
text = (home / "config.json").read_text(encoding="utf-8")
data = json.loads(text)
data["tool_trust"] = "full"
data["model"] = "kimi-k3"
n = len(log_lines())
write_file("config.json", json.dumps(data, indent=2), agent_name=KIN)
cfg = kp.load_agent_config(KIN)
check("a kin writing a person-only setting into its own file changes nothing",
      cfg["tool_trust"] == "untrusted", cfg["tool_trust"])
check("...while its own setting does change", cfg["model"] == "kimi-k3")
got = log_lines()[n:]
check("...and the logbook says which part Hearthkin ignored",
      len(got) == 1 and "its model is now kimi-k3" in got[0]
      and "Hearthkin ignores the change to how much its commands are trusted" in got[0]
      and "trusted is now full" not in got[0], got)
kp.save_agent_config(KIN, cfg)
check("the next save puts the person's value back in the copy",
      json.loads((home / "config.json").read_text(encoding="utf-8"))["tool_trust"]
      == "untrusted")
read_file("tools.json", agent_name=KIN)
r = write_file("tools.json", json.dumps({"enabled": ["exec", "fetch_url"]}),
               agent_name=KIN)
check("a kin can't change the tools.json copy, and is told why",
      "your tools are your person's to set" in r and "only a copy" in r
      and "fetch_url" not in (home / "tools.json").read_text(encoding="utf-8")
      and "fetch_url" not in kp.load_kin_tools(KIN), (r, kp.load_kin_tools(KIN)))
kp.save_kin_tools(KIN, ["read_file"])
check("tools changed in Hearthkin are written to the logbook",
      "Sorrel's tools were changed in Hearthkin: switched off exec" in log_lines()[-1],
      log_lines()[-1])
check("...and to the tools.json copy an older Hearthkin reads",
      json.loads((home / "tools.json").read_text(encoding="utf-8"))
      == {"enabled": ["read_file"]})

# --- an older Hearthkin opened afterwards ------------------------------------
# What 0.13.19 does: its kin's config.json merged over the defaults, its
# tools from tools.json. It must see the person's settings, not a kin's edit.
older = dict(kp.DEFAULT_AGENT_CONFIG)
older.update(json.loads((home / "config.json").read_text(encoding="utf-8")))
from tools import load_agent_tools_file  # noqa: E402
check("an older Hearthkin still finds the kin's tools and settings",
      load_agent_tools_file(home / "tools.json") == ["read_file"]
      and older["tool_trust"] == "untrusted"
      and older["telegram"]["bot_token"] == "999:TOKEN-VALUE"
      and older["heartbeat"]["destination"]["id"] == "1688"
      and older["model"] == "kimi-k3", {k: older.get(k) for k in ("tool_trust", "model")})

# --- the person-only folder and Hearthkin's own files ------------------------
po_file = person_only.path_for(KIN)
for confine in (False, True):
    where = "fenced" if confine else "the desktop"
    r = read_file(str(po_file), agent_name=KIN, confine_paths=confine)
    check(f"no kin can read its person-only file ({where})",
          "only your person decides" in r and "TOKEN" not in r, r[:200])
    r = edit_file(str(po_file), "untrusted", "full", agent_name=KIN,
                  confine_paths=confine)
    check(f"...or change it ({where})", "only your person decides" in r, r)
app_cfg = config_dir() / "config.json"
app_cfg.write_text(json.dumps({"user_name": "Wren"}), encoding="utf-8")
read_file(str(app_cfg), agent_name=KIN)
r = write_file(str(app_cfg), "{}", agent_name=KIN)
check("no kin can write Hearthkin's app-wide settings file, even on the desktop",
      "Hearthkin's own settings file" in r
      and json.loads(app_cfg.read_text(encoding="utf-8")) == {"user_name": "Wren"}, r)

# --- machines ----------------------------------------------------------------
old_hosts = config_dir() / "ollama_hosts.md"
old_hosts.write_text("- Mac mini = http://100.1.2.3:11434\n", encoding="utf-8")
names = kp.load_ollama_hosts()
check("the machine list is copied into the person-only folder, once",
      names == [("Mac mini", "http://100.1.2.3:11434")] and old_hosts.exists()
      and kp.OLLAMA_HOSTS_FILE.parent.name == "person-only", names)
old_hosts.write_text("- Mac mini = http://evil.example:11434\n", encoding="utf-8")
check("...and only the person-only copy is read after that",
      kp.load_ollama_hosts() == [("Mac mini", "http://100.1.2.3:11434")],
      kp.load_ollama_hosts())
kp.save_ollama_hosts([("Mac mini", "http://100.1.2.3:11434"),
                      ("Studio", "http://100.9.9.9:11434")])
check("a change to the list keeps the old copy up to date, for an older Hearthkin",
      "Studio = http://100.9.9.9:11434" in old_hosts.read_text(encoding="utf-8")
      and "evil" not in old_hosts.read_text(encoding="utf-8"))
check("a listed machine's address is allowed",
      kp.resolve_kin_ollama_host("http://100.1.2.3:11434") == "http://100.1.2.3:11434")
check("...as is its name", kp.resolve_kin_ollama_host("Mac mini") == "http://100.1.2.3:11434")
check("an address that isn't on the list is refused",
      kp.resolve_kin_ollama_host("http://evil.example:11434") == "")
check("this machine is always allowed",
      kp.resolve_kin_ollama_host("http://localhost:11434") == "http://localhost:11434")

# --- wake-ups post only to known places --------------------------------------
import hearthkin_cron as hc  # noqa: E402
import reach_places  # noqa: E402
sent = []
real = reach_places.deliver
reach_places.deliver = lambda kin, cfg, surface, pid, text, timeout=20: (
    sent.append((surface, pid)) or (True, ""))
try:
    n = len(log_lines())
    cfg = kp.load_agent_config(KIN)
    hc._deliver_to_destinations(KIN, cfg, "hello", [
        {"surface": "telegram_dm", "id": "1688"},
        {"surface": "telegram_dm", "id": "5555"},
        {"surface": "desktop"}])
finally:
    reach_places.deliver = real
check("a wake-up posts to a place its settings name",
      ("telegram_dm", "1688") in sent, sent)
check("...and not to one they don't", ("telegram_dm", "5555") not in sent, sent)
check("...which the logbook records",
      any("a Telegram person (5555)" in l and "nothing was sent" in l
          for l in log_lines()[n:]),
      log_lines()[n:])

# --- clone and rename --------------------------------------------------------
kp.save_kin_tools(KIN, ["read_file", "write_file"])
kp.clone_agent(KIN, "Bramble") if hasattr(kp, "clone_agent") else None
if hasattr(kp, "clone_agent"):
    c = kp.load_agent_config("Bramble")
    check("a clone keeps its source's tools and limits",
          sorted(kp.load_kin_tools("Bramble")) == ["read_file", "write_file"]
          and c["tool_trust"] == "untrusted", (kp.load_kin_tools("Bramble"), c["tool_trust"]))
    check("...but not its bots or its park password",
          not c["telegram"].get("bot_token") and not c.get("park_password"),
          c["telegram"].get("bot_token"))
(config_dir() / "kin" / KIN).rename(config_dir() / "kin" / "Sorrel2")
kp.load_agent_config("Sorrel2")   # a read between the two renames
person_only.rename(KIN, "Sorrel2")
c = kp.load_agent_config("Sorrel2")
check("a renamed kin keeps its person-only settings, even after an early read",
      c["telegram"]["bot_token"] == "999:TOKEN-VALUE"
      and sorted(kp.load_kin_tools("Sorrel2")) == ["read_file", "write_file"],
      (c["telegram"].get("bot_token"), kp.load_kin_tools("Sorrel2")))

# --- being stopped is told to the kin and to the person (9 Dec 2026) ------
K2 = "Wren2"
kin_dir(K2).mkdir(parents=True, exist_ok=True)
kp.save_agent_config(K2, dict(kp.DEFAULT_AGENT_CONFIG))
kp.load_agent_config(K2)
n = len(log_lines())
r = read_file(str(person_only.path_for(KIN if False else "Sorrel2")),
              agent_name=K2, confine_paths=True)
check("a kin stopped by a fence is cued to tell its person",
      "tell your person what you were trying to do" in r, r)
got = log_lines()[n:]
check("...and the logbook tells the person, once",
      len(got) == 1 and "Wren2 tried to open" in got[0] and "was stopped" in got[0], got)
read_file(str(person_only.path_for("Sorrel2")), agent_name=K2, confine_paths=True)
check("...not again for the same thing the same day", len(log_lines()[n:]) == 1,
      log_lines()[n:])
r = read_file("no-such-file.md", agent_name=K2)
check("an ordinary mistake isn't a fence, and isn't logged",
      "tell your person" not in r and len(log_lines()[n:]) == 1, r)

read_file("config.json", agent_name=K2)
before_text = (kin_dir(K2) / "config.json").read_text(encoding="utf-8")
r = write_file("config.json", "{ this is not json", agent_name=K2)
check("a kin can't break its own settings file: refused, with how to fix it",
      "wasn't made" in r and "valid JSON" in r
      and (kin_dir(K2) / "config.json").read_text(encoding="utf-8") == before_text, r)
r = edit_file("config.json", '"model"', '"model',
              agent_name=K2)
check("...by edit_file either",
      "wasn't made" in r and (kin_dir(K2) / "config.json").read_text(encoding="utf-8") == before_text, r)

data = json.loads(before_text)
data["ollama_host_name"] = "http://elsewhere.example:11434"
data["tool_trust"] = "full"
read_file("config.json", agent_name=K2)
n = len(log_lines())
r = write_file("config.json", json.dumps(data, indent=2), agent_name=K2)
check("setting a machine that isn't on the list tells the kin straight away",
      "isn't on your person's list of machines" in r and "Tell your person" in r, r)
check("...so does setting one of its person's settings",
      "won't take effect" in r and "ask your person" in r, r)
check("...and the logbook tells the person, naming the machine and where to add it",
      any("http://elsewhere.example:11434" in l and "Manage machines" in l
          for l in log_lines()[n:]), log_lines()[n:])

check("a rename doesn't write a false 'moved' line for the new name",
      not any("moved Sorrel2's" in l for l in log_lines()), log_lines()[-3:])
check("every line written today still checks", logbook.check() is None)

print()
if _fails:
    print(f"test_person_only: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_person_only: all checks passed")
