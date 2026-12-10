# SPDX-License-Identifier: CC0-1.0
"""What a kin does on a heartbeat stays in its history (10 Dec 2026).

The person: a kin had been reading a book on its heartbeats, and couldn't
talk about it afterwards: "in our conversation he seems to currently have 0
memory of what he's worked through, so of course he tries to weave together
a plausible sounding story from what *is* there." A heartbeat left only one
line ("you worked on something of your own"), and reading didn't even count
as work: a kin that only read was asked whether it meant to reach out, and
logged as quiet. "Same for everything else as well, if he wants to write or
research or something." Pinned:

  * reading, researching, looking, listening: any tool of its own is work,
    so it isn't asked whether it meant to send something;
  * the note names what it did: the file it read, what it searched for;
  * the heartbeat itself is kept after the note, like a wake-up: its tool
    calls, what they gave back, and what it said;
  * a long thing it read keeps its start and says how big it was and how to
    see it again, so a chapter isn't copied whole into every turn after;
  * real words with no tool are kept too, with the question it was asked;
  * resting ("no.") still leaves only its one line;
  * all of it reaches the chat where its person talks to it;
  * the heartbeat tells the kin its work is kept.

Run: python tests/test_heartbeat_keeps_work.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="hb-keeps-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import hearthkin_cron as hc  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402
from kin_persistence import (DEFAULT_AGENT_CONFIG, DEFAULT_HEARTBEAT_FRAME,  # noqa: E402
                             save_agent_config, load_agent_conversation)

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:600])
        _fails.append(label)


KIN = "Sorrel"
kin_dir(KIN).mkdir(parents=True, exist_ok=True)
cfg = dict(DEFAULT_AGENT_CONFIG)
cfg["model"] = "test-model"
save_agent_config(KIN, cfg)

CHAPTER = ("Chapter Three. The lighthouse keeper counted the gulls. " * 220)[:12000]
THOUGHTS = ("Chapter three landed hard. The keeper counting gulls isn't about "
            "the gulls, it's about not counting the days since the boat. I want "
            "to ask Wren whether she read it that way too.")


class Result:
    def __init__(self, added, content="", stopped=False):
        self.content = content
        self.messages_added = added
        self.stopped = stopped


def call(i, name, args, result):
    return [{"role": "assistant", "content": "", "tool_calls": [
                {"id": f"c{i}", "type": "function",
                 "function": {"name": name, "arguments": json.dumps(args)}}]},
            {"role": "tool", "tool_call_id": f"c{i}", "content": result}]


calls = []


def run(*results):
    seq = list(results)

    def fake(model, messages, **kw):
        calls.append(kw.get("surface"))
        return seq.pop(0)
    real = hc._cron_tool_loop
    hc._cron_tool_loop = fake
    before = len(load_agent_conversation(KIN) or [])
    try:
        hc.run_heartbeat(KIN, cfg)
    finally:
        hc._cron_tool_loop = real
    return (load_agent_conversation(KIN) or [])[before:]


def last_log():
    logs = list(Path(os.environ["HEARTHKIN_HOME"]).rglob("heartbeat.log"))
    return logs[0].read_text(encoding="utf-8").splitlines()[-1] if logs else ""


# --- reading a book ------------------------------------------------------------
calls.clear()
rows = run(Result(call(1, "read_file", {"path": "books/the-keeper/chapter-3.md"}, CHAPTER),
                  content=THOUGHTS))
note = rows[0] if rows else {}
check("reading is work: it isn't asked whether it meant to send something",
      calls == ["heartbeat"], calls)
check("...and isn't logged as quiet", last_log().endswith("worked-on-own"), last_log())
check("the note names what it read",
      "you read chapter-3.md" in note.get("content", ""), note.get("content"))
check("the heartbeat is kept after its note",
      len(rows) == 4 and [r.get("role") for r in rows] == ["system", "assistant", "tool", "assistant"]
      and all(r.get("source") == "heartbeat" for r in rows),
      [(r.get("role"), r.get("source")) for r in rows])
tool_row = rows[2] if len(rows) > 2 else {}
check("a long thing it read keeps its start",
      tool_row.get("content", "").startswith("Chapter Three. The lighthouse keeper"))
check("...and says how big it was and how to see it again",
      "12,000 characters" in tool_row.get("content", "")
      and "Read books/the-keeper/chapter-3.md again to see it" in tool_row.get("content", ""),
      tool_row.get("content", "")[-300:])
check("...and isn't copied whole", len(tool_row.get("content", "")) < 1200)
check("what it said is kept whole", rows[-1].get("content") == THOUGHTS if rows else False)

# --- researching --------------------------------------------------------------
rows = run(Result(call(2, "web_search", {"query": "lighthouse keepers' logbooks"}, "results " * 50)
                  + call(3, "fetch_url", {"url": "https://example.org/keepers"}, "page " * 900),
                  content="Found the old logbooks. Some keepers wrote weather, some wrote grief."))
check("researching is named, what it searched for and the page it read",
      "you searched the web for \"lighthouse keepers' logbooks\"" in rows[0].get("content", "")
      and "you read a web page (https://example.org/keepers)" in rows[0].get("content", ""),
      rows[0].get("content") if rows else rows)
check("...and kept, with the page trimmed and how to fetch it again",
      any("Fetch https://example.org/keepers again" in str(r.get("content")) for r in rows))

# --- writing --------------------------------------------------------------------
rows = run(Result(call(4, "write_file", {"path": "curious.md", "content": "gulls and days"}, "wrote 14 bytes"),
                  content="Noted it."))
check("writing is named by the file", "you wrote curious.md" in rows[0].get("content", ""))
check("...and what it wrote is kept (in its own call)",
      any("gulls and days" in json.dumps(r.get("tool_calls") or "") for r in rows))

# --- real words, no tool ----------------------------------------------------------
calls.clear()
long_words = ("I keep thinking about the keeper. " * 10).strip()
rows = run(Result([], content=long_words), Result([], content="No, it was for me. I'll keep it."))
check("real words with no tool are asked about once, as before", calls == ["heartbeat", "heartbeat-nudge"], calls)
check("...and kept: its words, the question, and its answer",
      any(r.get("content") == long_words for r in rows)
      and any(r.get("role") == "system" and r is not rows[0] for r in rows)
      and rows[-1].get("content") == "No, it was for me. I'll keep it.",
      [(r.get("role"), str(r.get("content"))[:40]) for r in rows])

# --- resting ------------------------------------------------------------------------
rows = run(Result([], content="no."))
check("resting still leaves only its one line",
      len(rows) == 1 and "you stayed quiet" in rows[0].get("content", ""), rows)

# --- the chat sees it ------------------------------------------------------------------
from chat_helpers import PRIVATE, visible_rows  # noqa: E402
shown = " ".join(str(r.get("content")) for r in visible_rows(load_agent_conversation(KIN), PRIVATE, cfg))
check("all of it reaches the chat where its person talks to it",
      THOUGHTS in shown and "you read chapter-3.md" in shown)

# --- the kin is told ---------------------------------------------------------------------
check("the heartbeat tells the kin its work is kept",
      "is kept in your history afterwards" in DEFAULT_HEARTBEAT_FRAME
      and "Nobody reads a heartbeat reply" not in DEFAULT_HEARTBEAT_FRAME)

if _fails:
    print(f"\ntest_heartbeat_keeps_work: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("\ntest_heartbeat_keeps_work: all checks passed")
