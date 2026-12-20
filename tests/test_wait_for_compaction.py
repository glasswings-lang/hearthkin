# SPDX-License-Identifier: CC0-1.0
"""A message that arrives while the kin is compacting waits for it.

WHY. 19 Dec 2026: a Telegram message arrived mid-compaction and was answered
from the conversation as it stood a moment before, still full. The reply
went out at 217,000 tokens, set off "please compact" again, and the
compaction just done counted for nothing. hearthkin_cron already knew a
compaction was running (live_compaction_running) and nothing asked it.

WHAT IT CHECKS, without a real window or a real bot:
  * the waiting step returns at once when nothing is compacting, and says
    nothing;
  * when a compaction is running it says one line, waits until it ends,
    then returns;
  * it never waits past its limit, even if a compaction wedges;
  * Telegram and Discord both wait BEFORE reading the conversation for a
    reply (read from their source, in order), and only for the shared
    conversation;
  * the main window holds a send while compacting, says the line once,
    checks back, and sends by itself afterwards.

No pytest. Plain checks, a summary line, exit 1 on any failure.
Run:  python tests/test_wait_for_compaction.py
"""

import inspect
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hearthkin_cron   # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label
          + ((" — " + detail) if detail and not cond else ""))
    if not cond:
        _fails.append(label)


def running(kin, on):
    with hearthkin_cron._LIVE_LOCK:
        (hearthkin_cron._LIVE_COMPACTING.add if on
         else hearthkin_cron._LIVE_COMPACTING.discard)(kin)


# --- nothing compacting: straight through, silent ------------------------
said = []
t0 = time.monotonic()
waited = hearthkin_cron.wait_for_live_compaction("Wren", on_wait=lambda: said.append(1))
check("nothing compacting: returns at once", time.monotonic() - t0 < 0.2)
check("...and reports it didn't wait", waited is False)
check("...and says nothing", said == [])

# --- compacting: one line, waits until it ends -----------------------------
running("Wren", True)
threading.Timer(0.6, running, args=("Wren", False)).start()
said = []
t0 = time.monotonic()
waited = hearthkin_cron.wait_for_live_compaction(
    "Wren", on_wait=lambda: said.append(1), poll=0.05)
took = time.monotonic() - t0
check("compacting: waits until the compaction ends", 0.5 <= took < 2.0,
      f"{took:.2f}s")
check("...reports that it waited", waited is True)
check("...says the line exactly once", said == [1])

# --- a compaction that never ends: the wait still stops -------------------
running("Stuck", True)
t0 = time.monotonic()
hearthkin_cron.wait_for_live_compaction("Stuck", timeout=0.3, poll=0.05)
check("a wedged compaction can't hold a message forever",
      time.monotonic() - t0 < 1.0)
running("Stuck", False)

# --- a conversation kept apart waits only for its own compaction ---------
running("Wren|room:Den", True)
said = []
check("a place's compaction doesn't hold the main conversation",
      hearthkin_cron.wait_for_live_compaction(
          "Wren", on_wait=lambda: said.append(1)) is False and said == [])
threading.Timer(0.4, running, args=("Wren|room:Den", False)).start()
t0 = time.monotonic()
waited = hearthkin_cron.wait_for_live_compaction(
    "Wren", place="room:Den", on_wait=lambda: said.append(1), poll=0.05)
check("...but a message in that place waits for it",
      waited is True and said == [1] and time.monotonic() - t0 >= 0.3)

check("the waiting line names the kin and says why",
      "Wren" in hearthkin_cron.compaction_wait_line("Wren")
      and "compacting" in hearthkin_cron.compaction_wait_line("Wren"))


# --- Telegram and Discord wait before reading the conversation -----------
def order_in(func, first, second):
    src = inspect.getsource(func)
    a, b = src.find(first), src.find(second)
    return a != -1 and b != -1 and a < b


import telegram_bot   # noqa: E402
import discord_bot    # noqa: E402

check("Telegram waits before reading the conversation for a reply",
      order_in(telegram_bot.TelegramBot._handle_normal_message,
               "wait_for_live_compaction", "self._load_history_for(user_id)"))
check("...a chat kept separate waits for its own compaction",
      'f"telegram:{user_id}"'
      in inspect.getsource(telegram_bot.TelegramBot._handle_normal_message))
check("Telegram groups wait before reading the group's conversation",
      order_in(telegram_bot.TelegramBot._handle_group_message,
               "wait_for_live_compaction",
               "self._load_group_history(chat_id)")
      and 'f"group:{chat_id}"'
      in inspect.getsource(telegram_bot.TelegramBot._handle_group_message))
check("Discord waits before reading the conversation for a reply",
      order_in(discord_bot.DiscordBot._generate if hasattr(discord_bot, "DiscordBot")
               else [c for c in vars(discord_bot).values()
                     if inspect.isclass(c) and hasattr(c, "_generate")][0]._generate,
               "wait_for_live_compaction",
               "history = self._channel_history(channel_id, share)"))


# --- the main window holds a send and sends it afterwards -----------------
import frame.chat_send_mixin as send_mod   # noqa: E402


class _FakeCallLater:
    def __init__(self):
        self.calls = []

    def __call__(self, ms, fn, *a):
        self.calls.append((ms, fn))
        return self


class _FakeWx:
    CallLater = _FakeCallLater()


class _Window:
    _compaction_holds_send = send_mod.ChatSendMixin._compaction_holds_send
    _send_after_compaction = send_mod.ChatSendMixin._send_after_compaction

    def __init__(self):
        self.current_agent = "Wren"
        self.current_room = None
        self._closing = False
        self.said = []
        self.sent = 0
        self.reloaded = 0
        self._conversation_mtime_seen = 100.0
        self._mtime = 100.0

    def _compact_say(self, text):
        self.said.append(text)

    def _stat_conversation_mtime(self, kin):
        return self._mtime

    def _reload_active_kin_conversation_from_disk(self):
        self.reloaded += 1
        self._conversation_mtime_seen = self._mtime

    def _on_send(self, event):
        # Stands in for the real send: the hold check comes first.
        if self._compaction_holds_send():
            return
        self.sent += 1


real_wx = send_mod.wx
send_mod.wx = _FakeWx()
try:
    w = _Window()
    running("Wren", True)
    w._on_send(None)
    w._on_send(None)          # checked back while still compacting
    check("main window: a send during compaction is held",
          w.sent == 0)
    check("...the line is said once, not on every check",
          len(w.said) == 1 and "compacting" in w.said[0])
    check("...it checks back in a second",
          send_mod.wx.CallLater.calls
          and send_mod.wx.CallLater.calls[-1][0] == 1000)

    running("Wren", False)
    w._mtime = 200.0          # the compaction wrote its row
    w._send_after_compaction()
    check("...when it ends, the conversation is read fresh first",
          w.reloaded == 1)
    check("...and the message goes by itself", w.sent == 1)

    w2 = _Window()
    w2._on_send(None)
    check("main window: no compaction, no hold, no line",
          w2.sent == 1 and w2.said == [] and w2.reloaded == 0)

    w3 = _Window()
    w3.current_room = "a room"
    running("Wren", True)
    w3._on_send(None)
    check("a room isn't held (rooms keep their own conversation)",
          w3.sent == 1)
    running("Wren", False)
finally:
    send_mod.wx = real_wx


# --- a room puts off the turn of a kin compacting there -------------------
import frame.rooms_mixin as rooms_mod   # noqa: E402


class _Room:
    _run_next_kin_in_round = rooms_mod.RoomsMixin._run_next_kin_in_round
    _room_turn_waits_for_compaction = (
        rooms_mod.RoomsMixin._room_turn_waits_for_compaction)

    def __init__(self):
        self.current_room = "Den"
        self._room_active_order = ["Wren"]
        self._room_round_index = 0
        self.said = []
        self.streamed = []

    def _compact_say(self, text):
        self.said.append(text)

    def _stream_one_kin_in_room(self, kin):
        self.streamed.append(kin)

    def _finish_round(self):
        pass


real_rwx = rooms_mod.wx
rooms_mod.wx = _FakeWx()
try:
    r = _Room()
    running("Wren|room:Den", True)
    r._run_next_kin_in_round()
    r._run_next_kin_in_round()
    check("room: a kin compacting there doesn't take its turn yet",
          r.streamed == [])
    check("...the line is said once", len(r.said) == 1)
    running("Wren|room:Den", False)
    r._run_next_kin_in_round()
    check("...and takes it as soon as the compaction is done",
          r.streamed == ["Wren"])
    r2 = _Room()
    running("Wren", True)          # compacting its MAIN conversation
    r2._run_next_kin_in_round()
    check("room: the kin's main-conversation compaction doesn't hold the room",
          r2.streamed == ["Wren"])
    running("Wren", False)
finally:
    rooms_mod.wx = real_rwx

if _fails:
    print(f"\ntest_wait_for_compaction: {len(_fails)} FAILED")
    sys.exit(1)
print("\ntest_wait_for_compaction: all checks passed")
