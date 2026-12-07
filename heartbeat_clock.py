# SPDX-License-Identifier: CC0-1.0
"""Two clocks heartbeats go by (6 Dec 2026).

When the person last spoke to each kin. A heartbeat can be set to wait until
the person has been quiet with that kin for a while ("quiet_minutes" in the
kin's heartbeat settings). Before this, nothing looked: a kin could get a
heartbeat two minutes after a conversation ended. The person asked, and asked
for it to be a setting: "if it isn't, then I don't know what I'm working
with." The time is written where the person's message is taken in -- the
desktop's send, their own account on Telegram and Discord, a room they write
in -- never worked out afterwards by reading the conversation, where a
desktop message and a wake-up prompt look alike.

When each kin last had a heartbeat. It was kept only in memory, so every time
Hearthkin opened, every kin looked overdue and they all went in the first
minute ("every time I launch hearthkin it beeps at me like something's
happening"). Now it's kept on disk, and opening Hearthkin never sets one off:
a kin whose last heartbeat was within its interval keeps its place, and one
that's been longer starts its interval from the moment Hearthkin opened.

Both live in ~/.hearthkin/heartbeat_clock.json. Losing the file costs nothing
worse than the old behaviour.
"""

import json
import os
import tempfile
import threading
import time

_LOCK = threading.Lock()


def _path():
    from hearthkin_paths import config_dir
    return config_dir() / "heartbeat_clock.json"


def _load():
    try:
        with open(_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(data):
    p = _path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=p.name + ".", dir=str(p.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, str(p))
    except Exception:
        pass


def _key(kin):
    return str(kin or "").casefold()


def note_person_spoke(kin, when=None):
    """The person just wrote to this kin (or to a room it's in)."""
    if not kin:
        return
    with _LOCK:
        data = _load()
        data.setdefault("person_spoke", {})[_key(kin)] = float(when or time.time())
        _save(data)


def person_spoke_at(kin):
    """When the person last wrote to this kin, as epoch seconds, or 0."""
    try:
        return float(_load().get("person_spoke", {}).get(_key(kin), 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def quiet_wait_left(kin, hb, now=None):
    """Seconds this kin's heartbeat still has to wait for the person to have
    been quiet with it for `quiet_minutes`. 0 means it may go."""
    try:
        quiet = max(0, int((hb or {}).get("quiet_minutes", 0) or 0))
    except (TypeError, ValueError):
        quiet = 0
    if not quiet:
        return 0
    now = float(now or time.time())
    left = person_spoke_at(kin) + quiet * 60 - now
    return max(0.0, left)


def note_heartbeat(kin, when):
    """A heartbeat was started (or given back: pass the earlier time)."""
    if not kin:
        return
    with _LOCK:
        data = _load()
        data.setdefault("heartbeat", {})[_key(kin)] = float(when or 0)
        _save(data)


def fixed_times(hb):
    """The clock times this kin's heartbeat goes at ("times": ["09:00",
    "13:00"]), sorted, or [] when it goes every so many minutes instead.
    Asked for by the kin themselves, 6 Dec 2026: "a fixed heartbeat ... four
    times a day"."""
    t = (hb or {}).get("times")
    if not isinstance(t, list) or not t:
        return []
    from cron_helpers import cron_entry_fire_times
    return cron_entry_fire_times({"times": t})


def last_slot(times, now=None):
    """The most recent of these clock times at or before `now` (today's, or
    yesterday's if none has come yet today), as epoch seconds; None for no
    times."""
    now = float(now or time.time())
    lt = time.localtime(now)
    best = None
    for back in (0, 1):
        for hhmm in times or []:
            try:
                h, m = int(hhmm[:2]), int(hhmm[3:5])
            except (TypeError, ValueError):
                continue
            ts = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday - back,
                              h, m, 0, 0, 0, -1))
            if ts <= now and (best is None or ts > best):
                best = ts
        if best is not None:
            break
    return best


def starting_clock(kins, every_minutes_of, now=None):
    """{kin: last heartbeat} to start Hearthkin with. A saved time still
    inside the kin's interval is kept; anything older, or nothing saved,
    becomes `now`, so opening Hearthkin never sets a heartbeat off."""
    now = float(now or time.time())
    saved = _load().get("heartbeat", {})
    out = {}
    for kin in kins:
        try:
            last = float(saved.get(_key(kin), 0) or 0)
        except (TypeError, ValueError):
            last = 0.0
        try:
            every = max(1, int(every_minutes_of(kin) or 120)) * 60
        except Exception:
            every = 120 * 60
        out[kin] = last if 0 < now - last < every else now
    return out
