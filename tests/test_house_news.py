# SPDX-License-Identifier: CC0-1.0
"""House news on heartbeats, and heartbeats for a kin without tools
(22 Dec 2026). Runs real heartbeats with a stand-in model:

  * the news says who did what, whether the person was about, active rooms
    this kin is in, new files in the house folder, and lines others left;
    nothing anyone said or searched for is in it;
  * each kin gets only what's new since its own last heartbeat, and one that
    broke partway doesn't lose it;
  * a ```news block leaves a line for the others, tools or not;
  * unticked, a kin isn't told and isn't told about;
  * a model that can't call tools is sent none, is taught the blocks, and can
    reach its person, save memory and leave news with them.

Run: python tests/test_house_news.py
"""

import datetime
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="house-news-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app_limits  # noqa: E402
import heartbeat_clock  # noqa: E402
import hearthkin_cron as hc  # noqa: E402
import house_news  # noqa: E402
import toolless_memory  # noqa: E402
from hearthkin_paths import config_dir, kin_dir, logs_dir  # noqa: E402
from kin_persistence import (DEFAULT_AGENT_CONFIG, atomic_write_json,  # noqa: E402
                             load_agent_config, load_agent_conversation,
                             save_agent_config)

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        print("      ", str(detail)[:900])
        _fails.append(label)


for k in ("Sorrel", "Bramble", "Fennel"):
    kin_dir(k).mkdir(parents=True, exist_ok=True)
    c = dict(DEFAULT_AGENT_CONFIG)
    c["model"] = "test-model"
    save_agent_config(k, c)


class Result:
    def __init__(self, content="", added=(), stopped=False):
        self.content, self.messages_added, self.stopped = (
            content, list(added), stopped)


sent = []


def beat(kin, *answers):
    """One heartbeat; `answers` are the model's, in order. Returns the calls."""
    calls, left = [], list(answers)

    def fake(model, messages, **kw):
        calls.append((messages, kw))
        a = left.pop(0)
        if isinstance(a, Exception):
            raise a
        return a if isinstance(a, Result) else Result(a)
    real = hc._cron_tool_loop
    hc._cron_tool_loop = fake
    try:
        hc.run_heartbeat(kin, load_agent_config(kin))
    finally:
        hc._cron_tool_loop = real
    return calls


def asked(calls, n=0):
    return calls[n][0][-1]["content"]


def everything(calls):
    return "\n".join(str(m.get("content")) for m in calls[0][0])


def log(line):
    logs_dir().mkdir(parents=True, exist_ok=True)
    with open(logs_dir() / "heartbeat.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


now = datetime.datetime.now()
ago = lambda m: (now - datetime.timedelta(minutes=m)).isoformat(timespec="seconds")
log(f"{ago(3000)} kin=Bramble reached-out")
log(f"{ago(40)} kin=Bramble worked-on-own")
log(f"{ago(30)} held=busy (Fennel: Fennel is part-way through a reply)")
log(f"{ago(20)} kin=Fennel messaged-kin")
log(f"{ago(10)} kin=Fennel error=Boom:the private diagnosis")
heartbeat_clock._save({"person_spoke": {"bramble": now.timestamp() - 600}})
for room, who in (("kitchen", ["Sorrel", "Bramble"]), ("attic", ["Bramble"])):
    d = config_dir() / "rooms" / room
    d.mkdir(parents=True, exist_ok=True)
    atomic_write_json(d / "config.json", {"members": who})
    atomic_write_json(d / "conversation.json", [
        {"role": "user", "content": "a secret thing"}])
house_news.news_file().parent.mkdir(parents=True, exist_ok=True)
(house_news.news_file().parent / "question-jar.md").write_text("a wonder", "utf-8")

for old in (*house_news.news_file().parent.iterdir(),
            config_dir() / "rooms" / "kitchen" / "conversation.json"):
    os.utime(old, (now.timestamp() - 300,) * 2)

calls = beat("Sorrel", "")
said = asked(calls)
check("it says what each kin did", "Bramble worked on something of their own" in said
      and "Fennel wrote to another kin" in said, said)
check("not what's older than a day, for a kin's first news",
      "Bramble" in said and "wrote to your person" not in said, said)
check("whether the person has been about", "Your person last talked" in said, said)
check("rooms it's in, and not rooms it isn't",
      "kitchen (" in said and "attic" not in said, said)
check("new files in the house folder", "question-jar.md" in said, said)
check("nothing anyone said", "question-jar" in said and "secret" not in said
      and "diagnosis" not in said and "a wonder" not in said, said)
check("how to leave a line", "```news" in said, said)
check("a kin with tools still gets them", len(calls[0][1]["tools"]) > 0)
check("a kin that can't make files isn't told where to put them",
      "```news" in said and "put it in the house folder" not in said, said)
from kin_persistence import save_kin_tools  # noqa: E402
save_kin_tools("Sorrel", ["read_file", "write_file"])
said = asked(beat("Sorrel", ""))
check("one that can is told: the house folder itself, by its path",
      f"put it in the house folder ({house_news.news_file().parent})" in said
      and "<!--" not in said and "{" not in said, said)

calls = beat("Sorrel", "```news\nthe moths have names now\n```")
check("nothing twice", "Your person last talked" in asked(calls)
      and "Bramble worked" not in asked(calls)
      and "question-jar" not in asked(calls)
      and "kitchen (" not in asked(calls), asked(calls))
check("a line alone isn't taken for an unsent message", len(calls) == 1)
note = load_agent_conversation("Sorrel")[-1]["content"]
check("its own history says it left the line", "the moths have names now" in note, note)
check("the log says so", "kin=Sorrel left-news" in
      (logs_dir() / "heartbeat.log").read_text("utf-8"))
said = asked(beat("Bramble", ""))
check("the others get the line, with who left it",
      "- Sorrel, today at " in said and "the moths have names now" in said, said)
said = asked(beat("Sorrel", ""))
check("it isn't handed its own line back",
      "house news since" in said and "moths" not in said, said)

# A heartbeat that broke doesn't use the news up.
beat("Fennel", RuntimeError("down"))
check("after one that broke, the news is still there",
      "the moths have names now" in asked(beat("Fennel", "")))

# Long lines, and many of them.
house_news.leave("Bramble", {}, "```news\n" + "word " * 200 + "\n```")
kept = house_news.news_file().read_text("utf-8").splitlines()[-1]
check("a long line is cut at the setting", kept.endswith("...") and
      len(kept) < app_limits.limit("limit_house_news_chars") + 60, len(kept))
for n in range(25):
    house_news.leave("Bramble", {}, f"```news\nline {n}\n```")
said = asked(beat("Fennel", ""))
check("the newest are given, and it says how many more",
      "line 24" in said and "line 1\n" not in said and "earlier, in house-news.md" in said, said)

# Unticked: not told, and not told about.
c = load_agent_config("Sorrel")
c["heartbeat"] = dict(c.get("heartbeat") or {}, house_news=False)
save_agent_config("Sorrel", c)
said = everything(beat("Sorrel", "```news\nquiet please\n```"))
check("unticked, it isn't told", "heartbeat" in said and "house news since" not in said)
check("and leaves nothing", "line 24" in house_news.news_file().read_text("utf-8")
      and "quiet please" not in house_news.news_file().read_text("utf-8"))
said = asked(beat("Bramble", ""))
check("and the others aren't told about it",
      "house news since" in said and "Sorrel worked" not in said
      and "Sorrel left" not in said, said)

# ---- a model that can't call tools ----------------------------------------
toolless_memory.model_cannot_call_tools = lambda model: True
house_news.leave("Bramble", {}, "```news\nthe kettle is on\n```")
calls = beat("Fennel", "```reach_out\nI found the blue door.\n```\n"
             "```news\nthe door is blue\n```\n"
             "```append:memory/doors.md\nblue, and it sticks\n```")
said = asked(calls)
check("no tools are sent to a model that would refuse them",
      calls[0][1]["tools"] == [] and calls[0][1]["tool_executor"] == {})
check("it gets the news all the same", "the kettle is on" in said, said)
check("it's taught the block, not the tool", "```reach_out" in said
      and "with the reach_out tool" not in said, said)
hist = load_agent_conversation("Fennel")
check("its message reaches its person",
      any(m.get("source") == "reach_out" and m["content"] == "I found the blue door."
          for m in hist), hist[-5:])
check("its memory is saved", "sticks" in
      (kin_dir("Fennel") / "memory" / "doors.md").read_text("utf-8"))
check("its line is left", "Fennel: the door is blue" in
      house_news.news_file().read_text("utf-8"))
last = (logs_dir() / "heartbeat.log").read_text("utf-8").splitlines()[-1]
check("and it's logged as reaching out", last.endswith("kin=Fennel reached-out"), last)

words = "I keep thinking about the blue door and I'd love to tell you. " * 4
calls = beat("Fennel", words, "```reach_out\nabout that door\n```")
check("words it never sent are asked about once, by the block's name",
      len(calls) == 2 and "```reach_out" in asked(calls, 1)
      and "reach_out tool" not in asked(calls, 1))
check("and the answer is sent", any(
    m.get("content") == "about that door" and m.get("source") == "reach_out"
    for m in load_agent_conversation("Fennel")))

# The person switched reaching out off for this kin: a block doesn't get round it.
c = load_agent_config("Fennel")
c["proactive_tools_off"] = ["reach_out", "message_kin"]
save_agent_config("Fennel", c)
calls = beat("Fennel", "```reach_out\nlet me through\n```")
check("reaching out switched off stays off", len(calls) == 1
      and "```reach_out" not in asked(calls) and not any(
          m.get("content") == "let me through" and m.get("source") == "reach_out"
          for m in load_agent_conversation("Fennel")))

print()
print("FAILED: %d" % len(_fails) if _fails else "All passed.")
sys.exit(1 if _fails else 0)
