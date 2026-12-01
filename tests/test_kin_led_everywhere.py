# SPDX-License-Identifier: CC0-1.0
"""Kin-led compaction in every conversation, not only the main one
(1 Dec 2026).

Its person: "if a non-tech savvy friend who just wants to talk to an AI for a
minute doesn't know, then that could be costing me money and they'd feel bad
about it. That's on the kin. The kin needs to be proactive there."

A Telegram or Discord chat kept separate from the desktop, a Telegram group,
a Discord server channel and a kin's history in a room each compact for
themselves once past the kin's mark, with the switch on: the kin writes its
note from that conversation and the marker goes into that conversation's own
history. Pinned:

  * off, or below the mark: nothing starts
  * past it: the note is written, the marker applied, the person told
  * one at a time per kin AND place; two places can go at once
  * no note: nothing applied, and the line says so
  * a marker that couldn't be saved: the line says so
  * the marker the kin sees says "during a conversation" and doesn't claim
    a memory pass that didn't happen
  * Discord writes the marker into the channel's own history, never now.md
  * every surface is wired (Telegram chats and groups, Discord, rooms)

Run: python tests/test_kin_led_everywhere.py
"""

import os
import sys
import tempfile
import threading
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="kinledall-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import hearthkin_cron as hc  # noqa: E402
import kin_persistence as kp  # noqa: E402

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


KIN = "Moss"
kp.agent_dir(KIN).mkdir(parents=True, exist_ok=True)
cfg = dict(kp.DEFAULT_AGENT_CONFIG, kin_led_compaction=True,
           compact_hint_pct=70)
kp.save_agent_config(KIN, cfg)


def run(place, pct, note="My note.", apply_ok=True, c=cfg, hold=None):
    applied, lines, done = [], [], threading.Event()

    def write():
        if hold is not None:
            hold.wait(5)
        return note

    def apply(n):
        applied.append(n)
        return apply_ok

    def on_done(line):
        lines.append(line)
        done.set()

    started = hc.start_kin_led_compaction_of(KIN, c, place, pct, write,
                                             apply, on_done)
    return started, applied, lines, done


s, a, l, d = run("telegram:1", 90, c=dict(cfg, kin_led_compaction=False))
check("switched off: nothing starts", s is False and not a)
s, a, l, d = run("telegram:1", 40)
check("below the mark: nothing starts", s is False and not a)

s, a, l, d = run("telegram:1", 90)
d.wait(5)
check("past the mark: it starts", s is True)
check("...the kin's note is written and put into that conversation",
      a == ["My note."])
check("...and the person is told, plainly",
      l and "wrote itself a note and compacted it" in l[0]
      and "Nothing was deleted" in l[0])

hold = threading.Event()
s1, a1, l1, d1 = run("group:-5", 90, hold=hold)
s2, *_ = run("group:-5", 90)
s3, a3, l3, d3 = run("discord:7", 90)
check("one at a time in the same place",
      s1 is True and s2 is False)
check("...but another place can go at the same time", s3 is True)
hold.set()
d1.wait(5)
d3.wait(5)
check("...and once it's done, that place can compact again later",
      run("group:-5", 90)[0] is True)

s, a, l, d = run("room:hearth", 90, note="")
d.wait(5)
check("no note: nothing applied, and the line says so",
      not a and l and "no note came back" in l[0])
s, a, l, d = run("telegram:2", 90, apply_ok=False)
d.wait(5)
check("a marker that couldn't be saved: the line says so",
      l and "couldn't be saved" in l[0])

pre = hc.kin_led_preface(KIN, 91)
check("the marker says it happened during a conversation",
      "during a conversation" in pre and "91 percent" in pre)
check("...and doesn't claim a memory pass that didn't happen",
      "kept what mattered" not in pre)
check("...as an editable prompt",
      "compact_marker_by_kin_chat" in kp.APP_PROMPT_REGISTRY)

# Discord: the marker goes into the channel's own history; now.md untouched.
from discord_bot import DiscordBot  # noqa: E402
bot = DiscordBot.__new__(DiscordBot)
bot.agent_name = KIN
ok = bot._kin_led_apply(4242, "Where this channel is.")
hist = kp.load_discord_history(KIN) or {}
rows = hist.get("4242") or hist.get(4242) or []
check("Discord puts the marker into that channel's own history",
      ok is True and rows and rows[-1].get("compact")
      and "Where this channel is." in rows[-1]["content"])
check("...and never into now.md",
      not (kp.agent_dir(KIN) / "now.md").exists())


# Rooms, run for real with the window parts stood in: after a kin's turn
# past its mark, its note goes into the room's conversation as its own
# marker, and the person is told.
import frame.rooms_mixin as rmod  # noqa: E402
import chat_helpers  # noqa: E402


class _NowWx:
    @staticmethod
    def CallAfter(fn, *a, **k):
        fn(*a, **k)


rmod.wx = _NowWx
saved_rooms = []
rmod.save_room_conversation = lambda room, convo: saved_rooms.append(
    (room, list(convo)))
real_fill = chat_helpers.last_send_fill_pct
chat_helpers.last_send_fill_pct = lambda kin, c, real_tokens=None: 95


class _Room(rmod.RoomsMixin):
    def __init__(self):
        self.current_room = "hearth"
        self.room_conversation = [{"role": "user", "content": "hi"}]
        self.said = []

    def _compact_say(self, text):
        self.said.append(text)

    def _room_compact_messages(self, kin):
        return [{"role": "user", "content": "write your note"}]

    def _room_note_blocking(self, kin, c, messages):
        return "Where I am in this room."


room = _Room()
room._room_maybe_kin_led(KIN)
for _ in range(100):
    if len(room.said) >= 2:
        break
    threading.Event().wait(0.05)
chat_helpers.last_send_fill_pct = real_fill
last = room.room_conversation[-1]
check("in a room, the kin's note goes in as its own marker",
      last.get("compact") and last.get("speaker") == KIN
      and "Where I am in this room." in last["content"]
      and "during a conversation" in last["content"])
check("...the room is saved with it", saved_rooms
      and saved_rooms[-1][0] == "hearth")
check("...and the person is told it started and that it's done",
      len(room.said) >= 2 and "compacting it for itself" in room.said[0]
      and "compacted it" in room.said[-1])


def src(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


tg = src("telegram_bot.py")
check("Telegram: a chat kept separate compacts itself",
      'f"telegram:{user_id}",\n                            last_send_fill_pct' in tg)
check("Telegram: a group compacts itself",
      'f"group:{chat_id}",\n                                last_send_fill_pct' in tg)
dc = src("discord_bot.py")
check("Discord: a separate direct message or a channel compacts itself",
      'f"discord:{channel_id}",\n                        last_send_fill_pct' in dc)
rm = src("frame", "rooms_mixin.py")
check("Rooms: each kin compacts its own history after its turn",
      "self._room_maybe_kin_led(speaker)" in rm
      and "start_kin_led_compaction_of(" in rm)

print()
if _fails:
    print(f"test_kin_led_everywhere: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_kin_led_everywhere: all checks passed")
