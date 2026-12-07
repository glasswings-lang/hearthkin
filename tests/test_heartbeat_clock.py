# SPDX-License-Identifier: CC0-1.0
"""When heartbeats go (6 Dec 2026, heartbeat_clock.py).

The person asked two things. How long it has to be quiet with a kin before a
heartbeat comes -- nothing looked, so the answer was "no time at all" -- and
asked for it to be a setting. And why opening Hearthkin "beeps at me like
something's happening": the clock was kept only in memory, so every kin was
overdue at every launch and they all went in the first minute.

Pinned, through the real scan (_maybe_fire_heartbeats) in a scratch home:

  * opening Hearthkin sets no heartbeat off;
  * a quick reopen keeps each kin's place in its interval;
  * a heartbeat that starts is written down for next time;
  * with "quiet_minutes" set, a kin the person just spoke to waits, and goes
    once they've been quiet that long; 0 doesn't wait;
  * the desktop, Telegram, Discord and room paths all write down when the
    person spoke (checked in the code where each takes in a message);
  * the settings window saves it and the Cron tab's line says it.

Run: python tests/test_heartbeat_clock.py
"""

import os
import sys
import tempfile
import time

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="hb-clock-")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import heartbeat_clock as HC  # noqa: E402
import frame.cron_exec_mixin as mod  # noqa: E402
from frame.cron_exec_mixin import CronExecMixin  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail))
        _fails.append(label)


class Frame:
    _maybe_fire_heartbeats = CronExecMixin._maybe_fire_heartbeats
    _heartbeat_busy_items = CronExecMixin._heartbeat_busy_items
    _heartbeat_held = CronExecMixin._heartbeat_held
    _machine_of = staticmethod(CronExecMixin._machine_of)
    _within_active_hours = CronExecMixin._within_active_hours
    _heartbeat_worker = None

    def __init__(self):
        self._closing = False
        self._heartbeat_last_scan = 0
        self._heartbeat_last = {}
        self.config = {}

    def _work_in_flight_items(self):
        return []

    def _log_heartbeat_deferred(self, busy):
        pass


_spawned = []


class _FakeThread:
    def __init__(self, target=None, args=(), daemon=None):
        self.args = args

    def start(self):
        _spawned.append(self.args[0])


class _FakeThreading:
    Thread = _FakeThread


HB = {"Opal": {"enabled": True, "every_minutes": 60, "active_start": "00:00",
               "active_end": "00:00"},
      "Kimi": {"enabled": True, "every_minutes": 60, "active_start": "00:00",
               "active_end": "00:00", "quiet_minutes": 30}}
mod.list_agents = lambda: ["Opal", "Kimi"]
mod.load_agent_config = lambda k: {"model": "glm-5.2:cloud", "heartbeat": HB[k]}
mod.threading = _FakeThreading
_real_time = time.time
NOW = [1_000_000.0]
mod_time = time.time


def scan(f, at):
    _spawned.clear()
    NOW[0] = at
    time.time = lambda: NOW[0]
    try:
        f._heartbeat_last_scan = 0
        f._maybe_fire_heartbeats()
    finally:
        time.time = _real_time
    return list(_spawned)


T = 1_000_000.0
# ── Opening Hearthkin ────────────────────────────────────────────────────────
f = Frame()
check("opening Hearthkin sets no heartbeat off", scan(f, T) == [])
check("...the first comes one interval after opening",
      scan(f, T + 59 * 60) == [] and "Opal" in scan(f, T + 61 * 60))
saved = HC._load().get("heartbeat", {})
check("a heartbeat that starts is written down", abs(saved.get("opal", 0) - (T + 61 * 60)) < 1,
      saved)

f2 = Frame()          # a quick reopen, 10 minutes after Opal's heartbeat
check("a quick reopen keeps Opal's place: not set off, not pushed back",
      "Opal" not in scan(f2, T + 71 * 60) and "Opal" in scan(f2, T + 122 * 60))
f3 = Frame()          # reopened much later
check("reopened after a long time: still nothing at the moment of opening",
      scan(f3, T + 10 * 3600) == [])

# ── Waiting until the person's been quiet ───────────────────────────────────
f = Frame()
f._heartbeat_clock_started = True
f._heartbeat_last = {"Opal": 0.0, "Kimi": 0.0}
HC.note_person_spoke("Kimi", when=T)
HC.note_person_spoke("Opal", when=T)
got = scan(f, T + 5 * 60)
check("Kimi, set to wait 30 quiet minutes, waits after you spoke 5 minutes ago",
      "Kimi" not in got, got)
check("...Opal, set to 0, doesn't wait", "Opal" in got, got)
check("...and Kimi stays due rather than losing her turn",
      f._heartbeat_last.get("Kimi") == 0.0)
check("Kimi goes once you've been quiet 30 minutes",
      "Kimi" in scan(f, T + 31 * 60))
check("the wait counts from your LAST message",
      HC.quiet_wait_left("Kimi", HB["Kimi"], now=T + 31 * 60) == 0
      and (HC.note_person_spoke("Kimi", when=T + 31 * 60) or True)
      and HC.quiet_wait_left("Kimi", HB["Kimi"], now=T + 40 * 60) > 0)

# ── Fixed clock times (asked for by the kin, 6 Dec 2026) ────────────────────
def at(h, m=0, day=0):
    lt = time.localtime(T)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + day, h, m, 0, 0, 0, -1))


HB["Opal"] = {"enabled": True, "times": ["9 am", "13:00", "5 pm", "21:00"],
              "every_minutes": 1, "active_start": "22:00", "active_end": "23:00"}
check("the times are read the way the window writes them",
      HC.fixed_times(HB["Opal"]) == ["09:00", "13:00", "17:00", "21:00"])
check("the last time to have come, earlier today",
      HC.last_slot(HC.fixed_times(HB["Opal"]), at(14, 30)) == at(13))
check("...or last night's, before the first one today",
      HC.last_slot(HC.fixed_times(HB["Opal"]), at(7)) == at(21, 0, -1))
check("no times means every-so-many-minutes, as before",
      HC.fixed_times(HB["Kimi"]) == [] and HC.fixed_times({"times": []}) == [])

f = Frame()
check("opening Hearthkin at 2:30 pm lets the 1 pm time go (nothing at opening)",
      "Opal" not in scan(f, at(14, 30)))
check("...nothing before 5 pm, though its minutes say every 1 and its hours "
      "say 10 to 11 pm: times replace both",
      "Opal" not in scan(f, at(16, 59)))
check("at 5 pm it goes", "Opal" in scan(f, at(17, 0, 0) + 30))
check("...once", "Opal" not in scan(f, at(17, 30)))
f._heartbeat_last["Opal"] = at(17) + 30
HC.note_person_spoke("Opal", when=at(20, 55))
HB["Opal"]["quiet_minutes"] = 30
check("the 9 pm one waits while you're talking with it",
      "Opal" not in scan(f, at(21, 5)))
check("...and goes once you've been quiet long enough",
      "Opal" in scan(f, at(21, 26)))
del HB["Opal"]["quiet_minutes"]

# ── Every way the person speaks writes it down ──────────────────────────────
def src(path):
    return open(os.path.join(HERE, path), encoding="utf-8").read()


tg = src("telegram_bot.py")
check("Telegram, DMs and groups, only for the person's own account",
      tg.count("if self._user_is_me(user_id):\n                import heartbeat_clock\n"
               "                heartbeat_clock.note_person_spoke(self.agent_name)") == 2
      or tg.replace("\r\n", "\n").count(
          "if self._user_is_me(user_id):\n                import heartbeat_clock\n"
          "                heartbeat_clock.note_person_spoke(self.agent_name)") == 2)
dc = src("discord_bot.py").replace("\r\n", "\n")
check("Discord, only for the person's own account",
      "if self._is_me(author_id):\n            import heartbeat_clock\n"
      "            heartbeat_clock.note_person_spoke(self.agent_name)" in dc)
check("the desktop's send", "heartbeat_clock.note_person_spoke(self.current_agent)"
      in src("frame/chat_send_mixin.py"))
check("a room: every kin in it", "heartbeat_clock.note_person_spoke(_name)"
      in src("frame/rooms_mixin.py"))

# ── The setting ──────────────────────────────────────────────────────────────
hs = src("dialogs/heartbeat_settings.py")
check("the heartbeat window has the quiet field and saves it",
      "&quiet with this kin" in hs and '"quiet_minutes": quiet' in hs)
check("the Cron tab's line says it",
      "only after you've been quiet with it" in src("dialogs/edit_kin.py"))
check("the heartbeat window has the times and saves them",
      "these &times instead" in hs and '"times": times' in hs)
check("...and how much conversation it brings, which only the file had",
      "it &brings" in hs and '"history_tokens": hist' in hs)
check("the Cron tab's line says the times and the size",
      "heartbeat_clock.fixed_times(hb)" in src("dialogs/edit_kin.py")
      and "tokens of recent conversation" in src("dialogs/edit_kin.py"))

# ── A wake-up's conversation size ───────────────────────────────────────────
import hearthkin_cron as HKC  # noqa: E402
check("a wake-up with no size brings all that fits, as always",
      "_wake_history_tokens" not in HKC.cfg_for_entry({"model": "m"}, {}))
check("a wake-up with a size carries it to the call",
      HKC.cfg_for_entry({"model": "m"}, {"history_tokens": 4000})
      ["_wake_history_tokens"] == 4000)
hc = src("hearthkin_cron.py")
check("...on both ways a wake-up runs",
      hc.count('history_tokens=int(cfg.get("_wake_history_tokens", 0) or 0)') == 2)
check("...and one with a size never goes through the live chat, which "
      "brings everything", "and not own_size" in src("frame/cron_exec_mixin.py"))
ce = src("dialogs/cron_entry.py")
check("the wake-up window has the box and saves it",
      "it &brings" in ce and 'out["history_tokens"] = _h' in ce)

print()
if _fails:
    print(f"test_heartbeat_clock: {len(_fails)} FAILED")
    for x in _fails:
        print("  - " + x)
    sys.exit(1)
print("test_heartbeat_clock: all checks passed")
