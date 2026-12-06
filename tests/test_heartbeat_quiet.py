# SPDX-License-Identifier: CC0-1.0
"""Guard test: heartbeats wait for a quiet machine.

A heartbeat is the least urgent thing Hearthkin does — a kin being offered the
chance to speak up unprompted, free to stay silent. It costs exactly as much as
a real turn: a full prompt prefill, ~20,000 tokens on a mature kin.

On a host with few context slots that prefill evicts whatever cached context is
resident, which in practice is the conversation a person is in the middle of.
Their next reply then goes from about four seconds to about four minutes, and
nothing anywhere tells them why. Measured on the install this was written for:
heartbeats were 24% of all model calls and background work of all kinds was
65%. The machine spent most of its capacity talking to itself while a person
waited to be answered.

`_maybe_fire_heartbeats` gates on what the machine is doing. It was
machine-wide for every kin until 30 Nov 2026, and two things went wrong: a kin
on a cloud model was held back by work on the person's own computer it would
never touch, and every kin fell due in the same minute and was started at
once, so the first counted as "busy", the rest backed off with their turn
already used up, and the kin last in the alphabet hadn't had a heartbeat since
July. Pinned now:

  * a kin never gets a heartbeat while it's busy itself;
  * a kin on a LOCAL model waits for any other local work, and for work that
    isn't one kin's (a room round, a pending tool approval);
  * a kin on a CLOUD model isn't held back by other kins' work;
  * local heartbeats go one at a time; most overdue first;
  * it DEFERS rather than skips -- a held kin stays due;
  * a worker that finds itself held after all gives its turn back;
  * and it fails OPEN -- a fault in the busy check must not silently disable
    heartbeats.
"""

import os
import sys
import tempfile
import time

# The heartbeat clock is kept on disk now (heartbeat_clock.py): a scratch
# home, so this test never writes into the person's own.
os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="hb-quiet-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from frame.cron_exec_mixin import CronExecMixin  # noqa: E402

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


class Frame:
    """Only what the heartbeat scan touches."""

    _maybe_fire_heartbeats = CronExecMixin._maybe_fire_heartbeats
    _heartbeat_busy_items = CronExecMixin._heartbeat_busy_items
    _heartbeat_held = CronExecMixin._heartbeat_held
    _machine_of = staticmethod(CronExecMixin._machine_of)
    _heartbeat_worker_real = CronExecMixin._heartbeat_worker
    # Real implementation -- the active-hours window is a separate gate and
    # shouldn't be stubbed away, or this test would pass while that one broke.
    _within_active_hours = CronExecMixin._within_active_hours
    _heartbeat_worker = None   # a thread target; the fake thread never calls it

    def __init__(self, busy=(), raises=False):
        self._closing = False
        self._heartbeat_last_scan = 0        # 0 = a scan is due
        self._heartbeat_last = {}
        # This test is about busy machines, not about opening Hearthkin:
        # skip the start-of-app clock (tests/test_heartbeat_clock.py has it).
        self._heartbeat_clock_started = True
        self._heartbeat_workers = set()
        self._busy = list(busy)
        self._raises = raises
        self.deferrals = []
        self.config = {}

    def _work_in_flight_items(self):
        if self._raises:
            raise RuntimeError("busy-check exploded")
        return list(self._busy)

    def _log_heartbeat_deferred(self, busy):   # capture, don't write
        self.deferrals.append(list(busy))


import frame.cron_exec_mixin as mod  # noqa: E402

_real = (mod.list_agents, mod.load_agent_config, mod.threading)


class _FakeThread:
    def __init__(self, target=None, args=(), daemon=None):
        self.args = args

    def start(self):
        _spawned.append(self.args[0])


_spawned = []
MODELS = {"Opal": "glm-5.2:cloud",            # Ollama cloud
          "Kimi": "openrouter/some/model",     # cloud
          "hollis": "gemma4:31b",              # local
          "Bracken": "gemma4:31b",             # local
          "Wisp": "qwen3:8b"}                  # local
mod.list_agents = lambda: ["Opal", "hollis", "Wisp", "Kimi"]
HOSTS = {"Far": "the VPS", "Far2": "The VPS"}                   # an Ollama machine elsewhere
MODELS["Far"] = MODELS["Far2"] = "gemma4:31b"
mod.load_agent_config = lambda k: {
    "model": MODELS.get(k, ""), "ollama_host_name": HOSTS.get(k, ""),
    "heartbeat": {"enabled": True, "every_minutes": 1}}


class _FakeThreading:
    Thread = _FakeThread


mod.threading = _FakeThreading


def scan(busy=(), raises=False, frame=None):
    _spawned.clear()
    f = frame or Frame(busy=busy, raises=raises)
    f._heartbeat_last_scan = 0
    f._maybe_fire_heartbeats()
    return f


try:
    f = scan()
    check("on a quiet machine every cloud kin goes, and ONE local kin",
          sorted(_spawned) in (["Kimi", "Opal", "hollis"],
                               ["Kimi", "Opal", "Wisp"]))
    check("...the other local kin is held, and that's logged",
          len(f.deferrals) == 1)
    check("...and it stays due (deferred, not skipped)",
          len(f._heartbeat_last) == 3)
    first_local = [k for k in _spawned if k in ("hollis", "Wisp")][0]
    other_local = "Wisp" if first_local == "hollis" else "hollis"
    f._busy = []          # the first local heartbeat has finished
    scan(frame=f)
    check("next quiet scan, the held local kin goes: nobody is always last",
          _spawned == [other_local])

    f = scan(busy=[("Bracken", "Bracken is part-way through a reply")])
    check("local work holds the local kins", "hollis" not in _spawned
          and "Wisp" not in _spawned)
    check("...but not the cloud ones", sorted(_spawned) == ["Kimi", "Opal"])

    f = scan(busy=[("Kimi", "Kimi is part-way through a reply to someone")])
    check("a kin busy itself doesn't get a heartbeat", "Kimi" not in _spawned)
    check("...a cloud kin's work doesn't hold anyone else",
          "Opal" in _spawned and ("hollis" in _spawned or "Wisp" in _spawned))

    f = scan(busy=[(None, "1 tool approval waiting on your answer")])
    check("a pending approval holds local heartbeats",
          "hollis" not in _spawned and "Wisp" not in _spawned)
    check("...not cloud ones", sorted(_spawned) == ["Kimi", "Opal"])

    f = Frame()
    f._heartbeat_last = {"Opal": 100.0, "Kimi": 50.0, "hollis": 10.0,
                         "Wisp": 200.0}
    scan(frame=f)
    check("most overdue first: the local kin that waited longest goes",
          "hollis" in _spawned and "Wisp" not in _spawned)

    f = scan(raises=True)
    check("a busy-check that raises must not silently disable heartbeats",
          len(_spawned) >= 3)

    _spawned.clear()
    f = Frame(busy=[])
    f._closing = True
    f._maybe_fire_heartbeats()
    check("shutdown still short-circuits before anything else", _spawned == [])

    _spawned.clear()
    f = Frame(busy=[])
    f._heartbeat_last_scan = time.time()
    f._maybe_fire_heartbeats()
    check("the once-a-minute scan throttle still applies", _spawned == [])

    # Another Ollama machine is its own queue.
    f = scan(busy=[("Bracken", "Bracken is part-way through a reply")])
    check("work on this computer doesn't hold a kin on another machine",
          Frame._machine_of(mod.load_agent_config("Far")) == "the vps"
          and not Frame()._heartbeat_held(
              "Far", mod.load_agent_config("Far"),
              [("Bracken", "Bracken is part-way through a reply")]))
    check("...but work on that machine does",
          Frame()._heartbeat_held(
              "Far", mod.load_agent_config("Far"),
              [("Far2", "Far2 is part-way through a reply")])
          == ["Far2 is part-way through a reply"])

    # The switch: off, nobody waits for anyone else.
    f = Frame(busy=[("Bracken", "Bracken is part-way through a reply"),
                    (None, "1 tool approval waiting on your answer")])
    f.config = {"heartbeats_take_turns": False}
    scan(frame=f)
    check("with 'take turns' switched off, local kins don't wait",
          sorted(_spawned) == ["Kimi", "Opal", "Wisp", "hollis"])
    f = Frame(busy=[("hollis", "hollis is part-way through a reply")])
    f.config = {"heartbeats_take_turns": False}
    scan(frame=f)
    check("...but a kin still never gets one while it's busy itself",
          "hollis" not in _spawned)

    # A worker that finds itself held after all gives its turn back.
    f = Frame(busy=[("Bracken", "Bracken is part-way through a reply")])
    f._heartbeat_last = {"hollis": time.time()}
    f._heartbeat_worker_real("hollis", mod.load_agent_config("hollis"),
                             last=123.0)
    check("a worker held after all gives the turn back (stays due)",
          f._heartbeat_last["hollis"] == 123.0 and f.deferrals)
finally:
    mod.list_agents, mod.load_agent_config, mod.threading = _real


print()
if _fails:
    print(f"{len(_fails)} FAILURE(S): " + ", ".join(_fails))
    sys.exit(1)
print("test_heartbeat_quiet: all checks passed")
