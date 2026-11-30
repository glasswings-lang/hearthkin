# SPDX-License-Identifier: CC0-1.0
"""A kin that was written to, and sent nothing back, is told so once
(30 Nov 2026).

Aethelred wrote to Tensor three times in two days. Each time Tensor answered
warmly, in the text of his wake-up reply, often before his tending tool calls,
which only he reads. Nothing reached Aethelred. Pinned:

  * written to, answered in prose that doesn't open by speaking to the
    writer: a note for the kin's history says nothing went back, and how to
    send it (message_kin or a ```to: block), and that not answering is fine
  * nothing is sent on the kin's behalf
  * answered with a block, or with message_kin during the turn: no note
  * answered in prose that opens by speaking to the writer: sent as before,
    no note
  * the daily limit already used: no note (it couldn't answer anyway)
  * nobody wrote this turn: no note
  * the wording is an editable prompt

Run: python tests/test_kin_letter_unanswered.py
"""
import datetime
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="kinletter-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import kin_persistence as kp  # noqa: E402
import kin_mail  # noqa: E402

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


for k in ("Aethelred", "Tensor", "Kimi"):
    kp.agent_dir(k).mkdir(parents=True, exist_ok=True)
    cfg = dict(kp.DEFAULT_AGENT_CONFIG)
    cfg["heartbeat"] = dict(cfg["heartbeat"], kin_messages_per_day=10)
    kp.save_agent_config(k, cfg)

NOW = datetime.datetime(2026, 11, 30, 8, 30)
PROSE = ("Aethelred's letter and tending both. Let me tend first.\n\n"
         "Aethelred,\n\nThe air does feel different.\n\n— Tensor")


def written_to(text="A quiet word to let you know I'm here."):
    kin_mail.send("Aethelred", "Tensor", text, NOW)
    return kin_mail.waiting_block("Tensor")


def letters_to_aethelred():
    f = kin_mail.pair_file("Aethelred", "Tensor")
    return f.read_text(encoding="utf-8").count(", Tensor to Aethelred")


check("it's an editable prompt",
      "kin_message_unanswered" in kp.APP_PROMPT_REGISTRY)

written_to()
before = letters_to_aethelred()
note, sent = kin_mail.handle_reply("Tensor", PROSE, NOW)
check("answered in prose that doesn't open with their name: a note",
      "Aethelred wrote to you" in note and "nothing has gone back" in note)
check("...naming both ways to send it",
      "message_kin" in note and "```to:Aethelred" in note)
check("...and that not answering is fine", "that's fine" in note)
check("...and nothing is sent on its behalf",
      sent == 0 and letters_to_aethelred() == before)

written_to()
note, sent = kin_mail.handle_reply(
    "Tensor", "Tending first.\n\n```to:Aethelred\nThank you.\n```", NOW)
check("answered with a block: sent, no note about not answering",
      sent == 1 and "nothing has gone back" not in note)

written_to()
kin_mail.send("Tensor", "Aethelred", "Thank you, by the tool.", NOW)
note, sent = kin_mail.handle_reply("Tensor", "Now, tending.", NOW)
check("answered with message_kin during the turn: no note", note == "")

written_to()
before = letters_to_aethelred()
note, sent = kin_mail.handle_reply("Tensor", "Aethelred, thank you.", NOW)
check("prose that opens with their name is still sent, with no nag",
      sent == 1 and letters_to_aethelred() == before + 1
      and "nothing has gone back" not in note)

note, sent = kin_mail.handle_reply("Tensor", "Just tending today.", NOW)
check("nobody wrote this turn: no note", note == "")

# Limit used up: Tensor can't answer today, so no note asking it to.
cfg = kp.load_agent_config("Tensor")
cfg["heartbeat"] = dict(cfg["heartbeat"], kin_messages_per_day=1)
kp.save_agent_config("Tensor", cfg)
written_to()
note, sent = kin_mail.handle_reply("Tensor", PROSE, NOW)
check("with the daily limit already used, no note", note == "")

# Two kin wrote; one answered: the note names only the other.
cfg["heartbeat"] = dict(cfg["heartbeat"], kin_messages_per_day=10)
kp.save_agent_config("Tensor", cfg)
kin_mail.send("Kimi", "Tensor", "Hello from Kimi.", NOW)
written_to()
note, sent = kin_mail.handle_reply(
    "Tensor", "```to:Kimi\nHello back.\n```", NOW)
check("two wrote, one answered: the note names only the other",
      "Aethelred wrote to you" in note and "Kimi wrote to you" not in note)

print()
if _fails:
    print(f"test_kin_letter_unanswered: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_kin_letter_unanswered: all checks passed")
