# SPDX-License-Identifier: CC0-1.0

"""A kin sets its own wake-ups (29 Dec 2026): what my_wakeups, set_wakeup and
stop_wakeup share.

The person: "Nobody can change their own wakeups though? which is something I was
mulling over." And, on whether it should be asked first: another house's kin just
do it, and their person knows about it after. So nothing waits for a
yes. The person is told in one line, it's in the logbook, and it's in the kin's
Wake-ups list, where it says whose idea it was and can be taken out.

Until then a kin could say "I'll ask you tomorrow how it went" and had no way to.
Its settings file was its own to edit, but a time written there wasn't given to
Windows until Hearthkin next started.

What holds it: how many times a day a kin may set itself to wake, all its own
wake-ups together (app_limits, limit_own_wakeups), because each one runs its
model. It can change or switch off any of its wake-ups, its person's included,
and only its own copy changes if one is shared (shared_kin). Stopping one it made takes
it out; stopping one its person made switches it off.
"""

import datetime


def _line(i, e):
    """One wake-up, for the kin to read."""
    from cron_helpers import cron_entry_fire_times, say_days, say_once
    when = ", ".join(cron_entry_fire_times(e)) or "no time"
    day = say_once(e) or say_days(e.get("days"))
    words = " ".join(str(e.get("prompt") or "").split())
    if len(words) > 160:
        words = words[:157] + "..."
    return (f"{i}. {'on' if e.get('enabled') else 'OFF'}, {day} at {when}, "
            f"{'yours' if e.get('made_by') else 'set up by your person'}: "
            f"{words}")


def _times_a_day(entries):
    from cron_helpers import cron_entry_fire_times
    return sum(len(cron_entry_fire_times(e)) for e in entries
               if e.get("made_by") and e.get("enabled"))


def show(kin):
    from kin_persistence import load_agent_config
    entries = [e for e in (load_agent_config(kin).get("cron_entries") or [])
               if isinstance(e, dict)]
    shown = [_line(i, e) for i, e in enumerate(entries, 1) if not e.get("done")]
    return "\n".join(["Your wake-ups:"] + shown) if shown else (
        "You have no wake-ups. Make one with set_wakeup.")


def do(tool, kin, number=0, words="", times="", days="", once=""):
    """Make (no number), change (a number) or stop (tool "stop_wakeup") one."""
    if not kin:
        return f"{tool}: no kin context (framework bug)."
    import cron_helpers as ch
    from app_limits import limit
    from kin_persistence import load_agent_config, save_agent_config
    cfg = load_agent_config(kin)
    entries = [e for e in (cfg.get("cron_entries") or []) if isinstance(e, dict)]
    today = datetime.date.today()
    given = {}
    if str(words or "").strip():
        given["prompt"] = str(words).strip()
    if str(times or "").strip():
        said = [t for t in str(times).replace(" and ", ",").split(",") if t.strip()]
        read = [ch._norm_hhmm(t) for t in said]
        if not all(read):
            return (f"{tool}: couldn't read the time {said[read.index(None)].strip()!r}. "
                    "Write it like 9 am, 9:30 pm or 21:30. Nothing changed.")
        given["times"] = sorted(set(read))
    if str(days or "").strip():
        read = ch.read_days(days)
        if read is None:
            return (f"{tool}: couldn't read the days {str(days)!r}. Write "
                    "them like Sunday, or Monday, Thursday. Nothing changed.")
        given["days"] = read
    if str(once or "").strip():
        day = ch.read_day(once, today)
        if day is None:
            return (f"{tool}: couldn't read the day {str(once)!r}. Write it "
                    "like tomorrow, Friday or 3 January. Nothing changed.")
        given["once"] = day.isoformat()

    try:
        number = int(number or 0)
    except (TypeError, ValueError):
        number = -1
    if tool == "set_wakeup" and not number:
        action, at, old = "add", len(entries), {}
        if not given.get("prompt") or not given.get("times"):
            return (f"{tool}: to make one, give `words` (what you'll be told "
                    "when you wake) and `times`. Nothing changed.")
        entry = {"made_by": kin, "made_on": today.isoformat(), "enabled": True}
    else:
        at = number - 1
        if not 0 <= at < len(entries) or entries[at].get("done"):
            return (f"{tool}: which one? Give its `number` from this list. "
                    "Nothing changed.\n" + show(kin))
        old = entries[at]
        if tool == "set_wakeup":
            action, entry = "change", dict(old, enabled=True)
        else:
            action = "remove" if old.get("made_by") else "off"
            entry = dict(old, enabled=False)

    if tool == "set_wakeup":
        if "times" in given:
            for k in ("time", "every_minutes", "active_start", "active_end"):
                entry.pop(k, None)
        # One day, or some days: the newest said wins.
        if "once" in given:
            entry.pop("days", None)
            given.pop("days", None)
        elif "days" in given:
            entry.pop("once", None)
            if not given["days"]:
                given.pop("days")
                entry.pop("days", None)
        entry.update(given)
        if entry == old:
            return (f"{tool}: that one is on and says that already. Give what's "
                    "different: words, times, days or once. Nothing changed.")
    if entry.get("once") and entry.get("enabled"):
        when = ch.cron_entry_fire_times(entry)
        if len(when) > 1:
            return (f"{tool}: one for a single day needs a single time. "
                    "Nothing changed.")
        if when and entry["once"] == today.isoformat() and (
                when[0] <= datetime.datetime.now().strftime("%H:%M")):
            return (f"{tool}: {when[0]} today has gone already. Nothing "
                    "changed.")

    after = entries[:at] + ([] if action == "remove" else [entry]) + entries[at + 1:]
    # What's over and done with goes, now that the list is being written anyway.
    after = [e for e in after if not e.get("done")]
    most = limit("limit_own_wakeups")
    if most and _times_a_day(after) > max(most, _times_a_day(entries)):
        return (f"{tool}: that would wake you {_times_a_day(after)} times a "
                f"day by your own wake-ups, and {most} is the most your person "
                "has set. Stop one first, or ask them. "
                "Nothing changed.")

    does = {"add": "set itself a wake-up", "change": "changed a wake-up",
            "off": "switched a wake-up off",
            "remove": "took out a wake-up of its own"}[action]
    about = _line(0, old if action == "remove" else entry)[3:]
    sentence = f"{kin} {does}: {about}"
    cfg["cron_entries"] = after
    try:
        save_agent_config(kin, cfg, by=f"{kin} {does} itself")
    except Exception as e:
        return f"{tool}: couldn't save it ({e}). Nothing changed."
    problem = ""
    if ch.schtasks_supported():
        ok, errors = ch.schtasks_sync_kin(kin, after)
        if not ok:
            ch.log_cron_error(kin, tool,
                              "; ".join(f"{n}: {m}" for n, m in errors))
            problem = (" But Windows wouldn't take the time, so it may not wake "
                       "you until Hearthkin next starts. Your person can look in "
                       "cron_errors.log.")
    else:
        problem = (" But this computer has nothing to wake you with: that part "
                   "needs Windows.")
    import person_news
    person_news.tell(sentence)
    return (f"Done.{problem} Your person will hear about it.\n"
            + show(kin))
