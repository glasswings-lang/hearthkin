# SPDX-License-Identifier: CC0-1.0
"""House news: what a heartbeat tells a kin about the house since its last one.

22 Dec 2026. Asked what they'd change about heartbeats, a house of six kin
each said the same thing: every one began with rebuilding the house from
files. "Let a heartbeat carry the house to me." So a heartbeat opens with who
has been about and what they did, whether the person has been around, which of
the kin's rooms were active, what's new in the house folder, and any line
another kin left.

It's plain text put in front of the kin, and a line is left by writing a
```news block, so a kin without tools gets all of it and can answer it.

It never repeats anything anyone said. The doings are the outcomes in
logs/heartbeat.log and nothing more: a search or a file's name there could be
the person's private business. The only words in it are lines a kin chose to
leave. Those are kept in house-news.md in the house folder, which the person
can read, like everything kin write to each other.

A kin's own switch ("House news") takes it out both ways: it isn't told, and
the others aren't told about it.
"""

import datetime
import json
import re

FILE_NAME = "house-news.md"
_BLOCK = re.compile(r"```[ \t]*(?:house[ _-]?)?news[ \t]*\n(.*?)(?:```|\Z)",
                    re.IGNORECASE | re.DOTALL)
_LINE = re.compile(r"^- (\d{4}-\d\d-\d\d \d\d:\d\d), (.+?): (.*)$")
_WOKE = re.compile(r"^(\S+) kin=(.+) ([a-z-]+)$")
_DID = {
    "reached-out": "wrote to your person",
    "reached-out-after-nudge": "wrote to your person",
    "messaged-kin": "wrote to another kin",
    "worked-on-own": "worked on something of their own",
    "left-news": "left a line here",
    "silent": "rested",
    "silent-declined": "rested",
}
_TAIL_BYTES = 400_000
_NEW_KIN_HOURS = 24


def on_for(cfg):
    return bool(((cfg or {}).get("heartbeat") or {}).get("house_news", True))


def _on(kin):
    from kin_persistence import load_agent_config
    try:
        return on_for(load_agent_config(kin))
    except Exception:
        return True


def news_file():
    from tools._places import house_dir
    return house_dir() / FILE_NAME


def _state_file():
    from hearthkin_paths import config_dir
    return config_dir() / "house_news_seen.json"


def _seen():
    try:
        data = json.loads(_state_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def mark_given(kin, when):
    """This kin has had the news up to `when`. Called once its heartbeat has
    worked, so one that broke doesn't lose it the news."""
    try:
        from kin_persistence import atomic_write_json
        data = _seen()
        data[str(kin).casefold()] = when.isoformat(timespec="seconds")
        atomic_write_json(_state_file(), data)
    except Exception:
        pass


def _since(kin, now):
    try:
        return datetime.datetime.fromisoformat(_seen()[str(kin).casefold()])
    except Exception:
        return now - datetime.timedelta(hours=_NEW_KIN_HOURS)


def _tail(path):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            start = max(0, f.tell() - _TAIL_BYTES)
            f.seek(start)
            lines = f.read().decode("utf-8", "replace").splitlines()
        return lines[1:] if start else lines
    except OSError:
        return []


def _when(t, now):
    days = (now.date() - t.date()).days
    day = ("today" if days <= 0 else "yesterday" if days == 1
           else t.strftime("%A") if days < 7 else t.strftime("%d %B"))
    return f"{day} at {t.strftime('%H:%M')}"


def _doings(kin, since, now):
    """One line for each other kin whose heartbeats did something."""
    from hearthkin_paths import logs_dir
    from kin_persistence import list_agents
    here = {k.casefold(): k for k in list_agents()
            if k.casefold() != kin.casefold() and _on(k)}
    did = {}
    for line in _tail(logs_dir() / "heartbeat.log"):
        m = _WOKE.match(line)
        if not m or m.group(2).casefold() not in here or m.group(3) not in _DID:
            continue
        try:
            t = datetime.datetime.fromisoformat(m.group(1))
        except ValueError:
            continue
        if since < t <= now:
            did.setdefault(here[m.group(2).casefold()], {})[_DID[m.group(3)]] = t
    out = []
    for who in sorted(did, key=str.casefold):
        parts = [f"{what} ({_when(t, now)})" for what, t in
                 sorted(did[who].items(), key=lambda x: x[1])]
        out.append(f"{who} " + ", ".join(parts) + ".")
    return out


def _person(now):
    import heartbeat_clock
    times = (heartbeat_clock._load().get("person_spoke") or {}).values()
    last = max((float(t) for t in times), default=0)
    if not last:
        return []
    return ["Your person last talked with someone here "
            + _when(datetime.datetime.fromtimestamp(last), now) + "."]


def _rooms(kin, since, now):
    from kin_persistence import ROOMS_DIR, load_room_config
    out = []
    for d in sorted(p for p in ROOMS_DIR.glob("*") if p.is_dir()):
        try:
            members = load_room_config(d.name).get("members") or []
            t = datetime.datetime.fromtimestamp(
                (d / "conversation.json").stat().st_mtime)
        except Exception:
            continue
        if kin.casefold() in {str(m).casefold() for m in members} and t > since:
            out.append(f"{d.name} ({_when(t, now)})")
    return ["Rooms you're in that were active: " + ", ".join(out) + "."
            ] if out else []


def _files(since, most):
    found = []
    try:
        for p in news_file().parent.iterdir():
            if (p.is_file() and p.name != FILE_NAME
                    and not p.name.startswith((".", "~"))):
                t = p.stat().st_mtime
                if t > since.timestamp():
                    found.append((t, p.name))
    except OSError:
        return []
    found.sort(reverse=True)
    names = [n for _t, n in found]
    if most and len(names) > most:
        names = names[:most] + [f"and {len(names) - most} more"]
    return ["New or changed in the house folder: " + ", ".join(names) + "."
            ] if names else []


def _left(kin, since, now, most):
    from kin_persistence import list_agents
    off = {k.casefold() for k in list_agents() if not _on(k)}
    rows = []
    for line in _tail(news_file()):
        m = _LINE.match(line.strip())
        if not m or m.group(2).casefold() in off | {kin.casefold()}:
            continue
        try:
            t = datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        # The file keeps minutes; a line from the same minute is still new.
        if t >= since.replace(second=0, microsecond=0) and t <= now:
            rows.append(f"- {m.group(2)}, {_when(t, now)}: {m.group(3)}")
    more = len(rows) - most if most else 0
    if more > 0:
        rows = rows[-most:]
        rows.insert(0, f"({more} earlier, in {FILE_NAME} in the house folder)")
    return ["Lines the others left:"] + rows if rows else []


def block(kin, cfg, now=None):
    """The news for this kin's heartbeat, and how to leave a line. "" when
    it's switched off, or the kin lives alone."""
    from app_limits import limit
    from kin_persistence import fill_place_paths, list_agents, load_app_prompt
    if not on_for(cfg):
        return ""
    if not [k for k in list_agents() if k.casefold() != kin.casefold()]:
        return ""
    now = now or datetime.datetime.now()
    since = _since(kin, now)
    most = limit("limit_house_news_lines")
    news = []
    for part in (lambda: _person(now), lambda: _doings(kin, since, now),
                 lambda: _rooms(kin, since, now), lambda: _files(since, most),
                 lambda: _left(kin, since, now, most)):
        try:
            news += part()
        except Exception:
            continue                # one part unreadable: the rest still comes
    return (fill_place_paths(load_app_prompt("house_news", kin), kin)
            .replace("{since}", _when(since, now))
            .replace("{news}", "\n".join(news) or "Nothing new."))


def without(reply):
    """The reply with its news blocks taken out."""
    return _BLOCK.sub("", reply or "").strip()


def leave(kin, cfg, reply, now=None):
    """Keep the line a kin left in its reply. Returns the line, or ""."""
    if not on_for(cfg):
        return ""
    from app_limits import limit
    said = " ".join(" ".join(_BLOCK.findall(reply or "")).split())
    if not said:
        return ""
    most = limit("limit_house_news_chars")
    if most and len(said) > most:
        said = said[:most].rsplit(" ", 1)[0].rstrip() + "..."
    now = now or datetime.datetime.now()
    path = news_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", encoding="utf-8") as f:
        if new:
            f.write("# House news\n\nLines the kin here left for each other "
                    "on their heartbeats.\n\n")
        f.write(f"- {now.strftime('%Y-%m-%d %H:%M')}, {kin}: {said}\n")
    return said
