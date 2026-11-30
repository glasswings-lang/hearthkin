# SPDX-License-Identifier: CC0-1.0
"""The journal nudge (30 Nov 2026).

A kin could talk a whole conversation and write nothing; its person kept
having to ask. Pinned:

  * after N of the person's messages with nothing written, one line beside
    the next message, asking for one line in today's journal with note
  * the person's own message stays last, and nothing earlier changes
  * any write to the memory folder resets the count, so a kin that journals
    on its own never sees it
  * after the line, the count starts again
  * 0 means never; a kin without `note` never gets it
  * the count survives a restart and is shared across places
  * it rides the desktop, its rooms, Telegram (DMs and groups) and
    Discord, not wake-ups, and the number is in the kin's Memory settings

Run: python tests/test_journal_nudge.py
"""

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="journalnudge-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import journal_nudge as jn  # noqa: E402
import kin_persistence as kp  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


KIN = "Wren"
d = kin_dir(KIN)
(d / "memory" / "journal").mkdir(parents=True, exist_ok=True)
(d / "soul.md").write_text("I am Wren.", encoding="utf-8")
CFG = {"journal_nudge_every": 3}
TOOLS = ["note", "read_file"]
LINE = kp.load_app_prompt("journal_nudge", KIN).strip()


def convo(text):
    return [{"role": "system", "content": "soul"},
            {"role": "user", "content": "earlier"},
            {"role": "assistant", "content": "reply"},
            {"role": "user", "content": text}]


def send(text="hi", cfg=CFG, tools=TOOLS):
    before = convo(text)
    return before, jn.inject(before, KIN, cfg, tools)


check("the default is 6", kp.DEFAULT_AGENT_CONFIG.get("journal_nudge_every") == 6)
check("the wording names note and today's journal, and lets it pass",
      "note" in LINE and "today's journal" in LINE and "carry on" in LINE)

b1, a1 = send()
b2, a2 = send()
check("not before the third message", a1 == b1 and a2 == b2)
b3, a3 = send("third")
check("on the third message with nothing written, the line is there",
      len(a3) == len(b3) + 1 and a3[-2]["content"] == LINE)
check("...the person's own message stays last, unchanged",
      a3[-1] == b3[-1])
check("...and nothing earlier changes", a3[:-2] == b3[:-1])

outs = [send() for _ in range(3)]
check("after the line, the count starts again",
      [o[1] == o[0] for o in outs] == [True, True, False])

send()
time.sleep(0.05)
(d / "memory" / "journal" / "today.md").write_text("a line", encoding="utf-8")
later = [send() for _ in range(3)]
check("a write resets the count: three more messages before the next line",
      [o[1] == o[0] for o in later] == [True, True, False])

check("0 means never",
      all(send(cfg={"journal_nudge_every": 0})[1] == convo("hi")
          for _ in range(5)))
check("a kin without note never gets it",
      all(send(tools=["read_file"])[1] == convo("hi") for _ in range(5)))

# The count lives on disk, per kin, so a restart (or another place) keeps it.
send()
send()
since, count = jn._load(KIN)
check("the count survives a restart (it's on disk)", count == 2)

# Joins the Hearthkin note already sitting before the person's message
# rather than stacking a third message in a row. (Two counted above, so
# this is the third.)
withnote = [{"role": "user", "content": "[hearthkin: your notes touch on X]"},
            {"role": "user", "content": "hey"}]
out = jn.inject(withnote, KIN, CFG, TOOLS)
check("it joins a Hearthkin note already there instead of adding another",
      len(out) == 2 and out[0]["content"].endswith(LINE)
      and out[1] == withnote[1])

check("it's an editable app prompt", "journal_nudge" in kp.APP_PROMPT_REGISTRY)


def src(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


send_src = src("frame", "chat_send_mixin.py")
check("the desktop adds it, but not on a wake-up",
      "journal_nudge.inject(" in send_src
      and "if not self._is_wake_up_turn(messages):\n                    import journal_nudge"
      in send_src)
check("Telegram adds it in DMs and groups",
      src("telegram_bot.py").count("journal_nudge.inject(") == 2)
check("Discord adds it", "journal_nudge.inject(" in src("discord_bot.py"))
check("wake-ups don't", "journal_nudge" not in src("hearthkin_cron.py"))
check("rooms add it too, where the kin has tools (30 Nov 2026)",
      "journal_nudge.inject(" in src("frame", "rooms_mixin.py"))
check("the number is in the kin's Memory settings",
      '"journal_nudge_every"' in src("dialogs", "edit_kin.py"))

print()
if _fails:
    print(f"test_journal_nudge: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_journal_nudge: all checks passed")
