# SPDX-License-Identifier: CC0-1.0
"""Wake-ups, heartbeats and parks set up once and ticked for several kin
(shared_kin.py, 29 Dec 2026). No windows.

What matters most: only kin that were ticked change; what's each kin's own (its
model, where its messages go, its password) stays its own; and a copy somebody
changed since is never written over unless it's ticked.

Run: python tests/test_shared_kin.py
"""

import copy
import os
import sys
import tempfile

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="shared-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import kin_persistence as kp  # noqa: E402
import shared_kin as S  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        print("     " + repr(detail))
        _fails.append(label)


KIN = ["Bracken", "Fennel", "Sorrel", "Tansy"]
for k in KIN:
    kp.create_agent(k)


def put(kin, **changes):
    cfg = kp.load_agent_config(kin)
    cfg.update(copy.deepcopy(changes))
    kp.save_agent_config(kin, cfg)


def wakes(kin):
    return kp.load_agent_config(kin)["cron_entries"]


def edit(kin, at, others, **changes):
    """What the window does: open entry `at` of `kin`, change it, save."""
    entries = wakes(kin)
    before = entries[at] if at is not None else {}
    after, changed, failed = S.share(before, dict(before, **changes), others, kin)
    if at is None:
        entries.append(after)
    else:
        entries[at] = after
    put(kin, cron_entries=entries)
    assert not failed, failed
    return after, changed


# ---- wake-ups
for k in KIN:
    put(k, cron_entries=[{"times": ["22:00"], "prompt": "Write the day down.",
                          "enabled": False}])
put("Sorrel", cron_entries=[
    {"times": ["22:30"], "prompt": "Write  the day down. ", "enabled": False,
     "model": "big-one", "destinations": [{"surface": "desktop"}],
     "own_history": "old-job", "own_history_name": "old-job"},
    {"times": ["05:00"], "prompt": "Mine alone.", "enabled": True}])

has = S.who_has(wakes("Bracken")[0], "Bracken")
check("kin with the same words are noticed, and not counted as sharing",
      has == {"Fennel": "words", "Sorrel": "words", "Tansy": "words"}, has)

e, changed = edit("Bracken", 0, ["Fennel", "Sorrel"], enabled=True,
                  times=["21:00"], own_history="n", own_history_name="n")
check("only the kin ticked change", changed == ["Fennel", "Sorrel"], changed)
check("a kin that had the same words doesn't end up with two",
      len(wakes("Fennel")) == 1 and len(wakes("Sorrel")) == 2)
check("the change reaches them", all(
    wakes(k)[0]["times"] == ["21:00"] and wakes(k)[0]["enabled"]
    for k in ("Fennel", "Sorrel")))
s = wakes("Sorrel")[0]
check("its own model, places and history name stay its own",
      s["model"] == "big-one" and s["destinations"] == [{"surface": "desktop"}]
      and s["own_history"] == "old-job", s)
check("its other wake-up isn't touched", wakes("Sorrel")[1] == {
    "times": ["05:00"], "prompt": "Mine alone.", "enabled": True})
check("the kin that wasn't ticked isn't touched", wakes("Tansy") == [
    {"times": ["22:00"], "prompt": "Write the day down.", "enabled": False}])
check("each of them says who it's shared with",
      S.shared_with(wakes("Fennel")[0], "Fennel") == ["Bracken", "Sorrel"])

# Another edit, this time from Fennel's window, with new words.
edit("Fennel", 0, ["Bracken", "Sorrel"], prompt="How was today?")
check("it can be changed from any of their windows, words and all",
      [wakes(k)[0]["prompt"] for k in KIN[:3]] == ["How was today?"] * 3)

# Sorrel's copy is changed some other way: it has split off.
w = wakes("Sorrel")
w[0]["prompt"] = "My own words now."
put("Sorrel", cron_entries=w)
check("a copy changed on its own has its own version",
      S.who_has(wakes("Bracken")[0], "Bracken")["Sorrel"] == "own")
edit("Bracken", 0, ["Fennel"], times=["20:00"])
check("...and an edit elsewhere leaves it alone",
      wakes("Sorrel")[0]["prompt"] == "My own words now."
      and wakes("Sorrel")[0]["times"] == ["21:00"])
edit("Bracken", 0, ["Fennel", "Sorrel"])
check("...until it's ticked, and then it's in its old place, not added again",
      wakes("Sorrel")[0]["prompt"] == "How was today?"
      and len(wakes("Sorrel")) == 2)

edit("Bracken", 0, ["Fennel"])
check("unticking a kin takes it away from that kin",
      [x["prompt"] for x in wakes("Sorrel")] == ["Mine alone."])
gone = wakes("Fennel")[0]
put("Fennel", cron_entries=[])
S.let_go(gone, "Fennel")
check("the last kin left with it stops calling it shared",
      "shared" not in wakes("Bracken")[0], wakes("Bracken")[0])

e, changed = edit("Bracken", None, ["Tansy"], times=["07:00"], prompt="Morning.",
                  enabled=True, model="small", destinations=[{"surface": "x"}])
t = wakes("Tansy")
check("a new one is added to the kin ticked", len(t) == 2
      and t[1]["prompt"] == "Morning." and t[1]["shared"] == e["shared"])
check("...without this kin's model or places",
      "model" not in t[1] and "destinations" not in t[1], t[1])
# Hand-made trouble in a kin's own file can't reach anybody else.
put("Tansy", cron_entries=["nonsense", {"shared": e["shared"], "prompt": 7}, None])
check("a spoiled list doesn't stop the others", S.who_has(
    wakes("Bracken")[1], "Bracken")["Tansy"] == "own")

# ---- heartbeats
at = {"surface": "desktop"}
for k in KIN:
    put(k, heartbeat={"enabled": False, "destination": at})
hb = kp.load_agent_config("Bracken")["heartbeat"]
check("alike isn't shared until somebody ticks it",
      set(S.who_beats(hb, "Bracken").values()) == {"same"})
dm = {"surface": "telegram_dm", "id": "1"}
put("Fennel", heartbeat={"enabled": False, "destination": dm,
                         "allowed_destinations": [dict(dm, label="Me")]})


def beat(kin, others, **changes):
    old = kp.load_agent_config(kin)["heartbeat"]
    new, changed, failed = S.share_heartbeat(old, dict(old, **changes), others, kin)
    assert not failed, failed
    put(kin, heartbeat=new)
    return changed


got = lambda k: kp.load_agent_config(k)["heartbeat"]  # noqa: E731
changed = beat("Bracken", ["Fennel", "Sorrel"], enabled=True, every_minutes=180,
               times=["09:00"])
check("a heartbeat reaches the kin ticked and no other",
      changed == ["Fennel", "Sorrel"] and got("Fennel")["every_minutes"] == 180
      and got("Fennel")["enabled"] and not got("Tansy")["enabled"], changed)
check("where a kin's messages go stays its own",
      got("Fennel")["destination"] == dm
      and got("Fennel")["allowed_destinations"][0]["label"] == "Me"
      and got("Sorrel")["destination"] == at)
beat("Bracken", ["Fennel"], every_minutes=60)
check("a kin that's unticked keeps the heartbeat it had",
      got("Sorrel")["every_minutes"] == 180 and "shared" not in got("Sorrel")
      and got("Fennel")["every_minutes"] == 60)

# ---- a tool switched on reaches its person on Telegram and Discord
from tools._buckets import speaker_tools  # noqa: E402
from tools._person_settings import operator_ids  # noqa: E402
put("Bracken", telegram={"user_tools": {"1": ["read_file"], "2": ["read_file"]},
                         "user_is_operator": {"1": True}, "bot_token": "keep"})
kp.save_kin_tools("Bracken", ["read_file"])
S.give_tool("Bracken", "set_wakeup")
tg = kp.load_agent_config("Bracken")["telegram"]
check("a tool switched on works when its person talks to the kin there",
      operator_ids(tg, "telegram") == {"1"} and "set_wakeup" in speaker_tools(
          kp.load_kin_tools("Bracken"), [], tg["user_tools"]["1"], is_me=True),
      tg)
check("...and nobody else is given it", tg["user_tools"]["2"] == ["read_file"])
check("...and nothing else there is touched", tg["bot_token"] == "keep")
put("Bracken", telegram=dict(tg, user_tools={"1": ["read_file"], "2": []}))
S.give_tool("Bracken", "note")
check("one they've unticked for themselves since stays unticked", kp.load_agent_config(
    "Bracken")["telegram"]["user_tools"]["1"] == ["note", "read_file"])
check("a kin with nobody there is no trouble", kp.tick_for_me("Tansy", ["note"]) == [])

# ---- parks
S.save_parks([("The = big  park", "https://example.com:443/park"),
              ("Home", "http://127.0.0.1:8765")])
check("parks are kept by name and address", S.load_parks() == [
    ("The big park", "https://example.com:443/park"),
    ("Home", "http://127.0.0.1:8765")], S.load_parks())
check("no password is in that file", "password" not in
      S._parks_file().read_text(encoding="utf-8").replace("kin's password", ""))
put("Tansy", park_server="http://10.0.0.9:9000", park_password="t", park="keeper")
S.go_to_park("Bracken", "https://example.com:443/park", "b-pass", "Brack")
S.go_to_park("Fennel", "https://example.com:443/park")
check("a kin sent to a park goes there, with its park switched on",
      S.who_goes("https://example.com:443/park") == ["Bracken", "Fennel"]
      and kp.load_agent_config("Bracken")["park"] == "chat")
S.move_park("https://example.com:443/park", "https://example.org:443")
b = kp.load_agent_config("Bracken")
check("when its address changes, the kin who go there follow, passwords kept",
      S.who_goes("https://example.org:443") == ["Bracken", "Fennel"]
      and b["park_password"] == "b-pass" and b["park_player"] == "Brack")
S.leave_park("Bracken", "https://example.org:443")
S.leave_park("Tansy", "https://example.org:443")
check("a kin that leaves goes home, and keeps its password for next time",
      not kp.load_agent_config("Bracken")["park_server"]
      and kp.load_agent_config("Bracken")["park_password"] == "b-pass")
t = kp.load_agent_config("Tansy")
check("a kin in some other park is never touched",
      t["park_server"] == "http://10.0.0.9:9000" and t["park"] == "keeper")
check("...and its park is offered, so it needn't be typed again",
      S.seen_addresses() == ["https://example.org:443", "http://10.0.0.9:9000"],
      S.seen_addresses())

print()
print(f"{len(_fails)} FAILED" if _fails else "ALL PASS")
sys.exit(1 if _fails else 0)
