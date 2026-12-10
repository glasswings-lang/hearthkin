# SPDX-License-Identifier: CC0-1.0
"""A kin knows its own heartbeats happened (7 Dec 2026).

A heartbeat left nothing in a kin's history but the messages it sent. Asked
"did your heartbeats fire?", Tensor honestly found none and told its person
they hadn't, the morning after two had. Pinned here, by running heartbeats
with a stand-in model:

  * every heartbeat leaves one line in the kin's own history, with the time
    it began and what the kin did: reached out, wrote to another kin, worked
    on its own things, stayed quiet, was cut short, or broke partway;
  * a quiet heartbeat's own words are still not kept;
  * the line reaches the kin where its person talks to it (the desktop's and
    the shared Telegram conversation);
  * the log says "reached-out" only when the person was written to, and
    "messaged-kin" when only another kin was.

Run: python tests/test_heartbeat_remembered.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="hb-remembered-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import hearthkin_cron as hc  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402
from kin_persistence import (DEFAULT_AGENT_CONFIG, save_agent_config,  # noqa: E402
                             load_agent_conversation, APP_PROMPT_REGISTRY)

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


KIN = "Sorrel"
kin_dir(KIN).mkdir(parents=True, exist_ok=True)
cfg = dict(DEFAULT_AGENT_CONFIG)
cfg["model"] = "test-model"
save_agent_config(KIN, cfg)

QUIET_WORDS = "the moss on the third planter, again. nothing to send."


class Result:
    def __init__(self, added, content=QUIET_WORDS, stopped=False):
        self.content = content
        self.messages_added = added
        self.stopped = stopped


def called(*names):
    out = []
    for n in names:
        out.append({"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": n, "arguments": {}}}]})
        out.append({"role": "tool", "content": "ok"})
    return out


def run(result_or_error):
    def fake(model, messages, **kw):
        if isinstance(result_or_error, Exception):
            raise result_or_error
        return result_or_error
    real = hc._cron_tool_loop
    hc._cron_tool_loop = fake
    try:
        hc.run_heartbeat(KIN, cfg)
    finally:
        hc._cron_tool_loop = real
    rows = load_agent_conversation(KIN) or []
    # The note, not what follows it: since 10 Dec 2026 a heartbeat where the
    # kin did something is kept after its note (test_heartbeat_keeps_work).
    notes = [r for r in rows if str(r.get("content", "")).startswith("[hearthkin: heartbeat")]
    return notes[-1] if notes else {}


def last_log():
    logs = list(Path(os.environ["HEARTHKIN_HOME"]).rglob("heartbeat.log"))
    lines = logs[0].read_text(encoding="utf-8").splitlines() if logs else [""]
    return lines[-1]


check("the note is an editable prompt with its placeholders",
      "heartbeat_happened" in APP_PROMPT_REGISTRY
      and set(APP_PROMPT_REGISTRY["heartbeat_happened"]["placeholders"])
      == {"{time}", "{day}", "{what}"})

row = run(Result([], content="no."))
check("a quiet heartbeat leaves a line in the kin's history",
      row.get("source") == "heartbeat" and "heartbeat" in row.get("content", ""))
check("...saying it stayed quiet", "you stayed quiet" in row.get("content", ""))
check("...with the time it woke, filled in",
      "{time}" not in row["content"] and "{day}" not in row["content"]
      and "you woke at " in row["content"])

before = len(load_agent_conversation(KIN))
row = run(Result([], content=QUIET_WORDS))
convo = load_agent_conversation(KIN)
check("a longer quiet heartbeat still adds just its one line",
      len(convo) == before + 1 and row.get("source") == "heartbeat")
check("...and its own words are not kept",
      not any(QUIET_WORDS in str(r.get("content")) for r in convo))

row = run(Result(called("reach_out")))
check("reaching out is named", "you reached out to your person" in row["content"])
check("...and logged as reached-out", last_log().endswith("reached-out"))

row = run(Result(called("message_kin")))
check("writing to another kin is named",
      "you wrote to another kin" in row["content"]
      and "your person" not in row["content"])
check("...and logged as messaged-kin, not reached-out",
      last_log().endswith("messaged-kin"))

row = run(Result(called("reach_out", "message_kin", "edit_file")))
check("doing several things names them all",
      "you reached out to your person, you wrote to another kin and you "
      "edited a file" in row["content"])

row = run(Result(called("write_file")))
check("working on its own things is named",
      "you wrote a file" in row["content"])

row = run(Result([], content="", stopped=True))
check("a heartbeat cut short says so", "cut short" in row["content"])

row = run(RuntimeError("model went away"))
check("a heartbeat that broke partway still leaves its line",
      row.get("source") == "heartbeat" and "something went wrong" in row["content"])

# The line reaches the kin where its person talks to it.
from chat_helpers import PRIVATE, visible_rows  # noqa: E402
seen = visible_rows(load_agent_conversation(KIN), PRIVATE, cfg)
check("the desktop and shared Telegram conversation show the kin its "
      "heartbeat lines",
      sum(1 for r in seen if r.get("source") == "heartbeat") >= 8)
import llm_backend  # noqa: E402
sent = llm_backend._strip_extra_message_fields([row])
check("...and the line goes to the model as an ordinary note",
      sent[0].get("role") == "system" and "heartbeat" in sent[0]["content"])

print()
if _fails:
    print(f"test_heartbeat_remembered: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_heartbeat_remembered: all checks passed")
