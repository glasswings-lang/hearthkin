# SPDX-License-Identifier: CC0-1.0
"""Things written once and ticked for several kin: wake-ups, heartbeats, parks.

The person, 29 Dec 2026: "not global, but global *capable*. Like I'd hate for
kin to lose the ability to connect to other parks, but at the same time I'd want
to be able to say, yes, this one and this other one can also connect to this
park."

So nothing here is global. Each kin still has its own wake-ups in its own
settings, and its own park, and everything that runs them is untouched. Sharing
is only this: one edit, written to every kin that's ticked.

WAKE-UPS. The copies of a shared wake-up carry the same `shared` id. A kin is
"on" it when its copy has that id AND still says the same thing. A copy changed
some other way (by the kin, by hand, by an older Hearthkin) has split off: it's
shown as having its own version, and an edit elsewhere leaves it alone unless
the person ticks it. So the id alone never lets one kin's file change another's.

What a shared wake-up doesn't share is what really differs between kin: the
model that runs it, and where its reply is posted (NOT_SHARED).

PARKS. The saved list is only names and addresses (person-only/parks.md, where no
kin's file tools reach). A kin is "in" a park when its own park_server is that
address: there's no second record to fall out of step. Passwords stay each kin's.

No windows in here. Pinned by tests/test_shared_kin.py.
"""

import copy
import uuid

import kin_persistence as kp

NOT_SHARED = ("model", "destinations")


# ---- wake-ups ------------------------------------------------------------

def says(entry):
    """What a wake-up does, in a form two copies can be compared by. Settings an
    older entry never had count as switched off, which is what they mean."""
    from cron_helpers import cron_entry_fire_times
    e = entry if isinstance(entry, dict) else {}
    days = sorted({d for d in (e.get("days") or [])
                   if isinstance(d, int) and 0 <= d <= 6})

    def number(key):
        try:
            return max(0, int(e.get(key) or 0))
        except (TypeError, ValueError):
            return 0
    return (tuple(cron_entry_fire_times(e)),
            tuple(days) if len(days) < 7 else (),
            _words(e), bool(e.get("enabled")), number("tend_retry"),
            bool(e.get("gesture_retry")), bool(e.get("only_if_tending")),
            bool(e.get("own_history")), number("history_tokens"),
            str(e.get("once") or ""))


def _words(entry):
    return " ".join(str((entry or {}).get("prompt") or "").split())


def _entries(cfg):
    got = cfg.get("cron_entries")
    return list(got) if isinstance(got, list) else []


def _find(entries, entry):
    """Where this wake-up is in another kin's list: (place, how), or (None, "").
    how: "on" (the same, and joined), "own" (joined once, since changed) or
    "words" (never joined, but the very same words)."""
    sid = (entry or {}).get("shared")
    if sid:
        for i, e in enumerate(entries):
            if isinstance(e, dict) and e.get("shared") == sid:
                return i, "on" if says(e) == says(entry) else "own"
    words = _words(entry)
    if words:
        for i, e in enumerate(entries):
            if isinstance(e, dict) and not e.get("shared") and _words(e) == words:
                return i, "words"
    return None, ""


def who_has(entry, this_kin):
    """{kin: "on" / "own" / "words" / ""} for every other kin, and this wake-up."""
    out = {}
    for kin in kp.list_agents():
        if kin != this_kin:
            try:
                out[kin] = _find(_entries(kp.load_agent_config(kin)), entry)[1]
            except Exception:
                out[kin] = ""
    return out


def shared_with(entry, this_kin):
    """The other kin this wake-up is shared with now, by name."""
    if not (isinstance(entry, dict) and entry.get("shared")):
        return []
    return [k for k, how in who_has(entry, this_kin).items() if how == "on"]


def share(before, after, others, this_kin):
    """Write an edited wake-up to the other kin it's for.

    `before` is the entry as it was when the window opened ({} for a new one),
    `after` as it is now, `others` the other kin ticked. Kin that were on it and
    aren't ticked now lose it. Returns (the entry to save for this kin,
    [other kin whose wake-ups changed], [kin it couldn't be saved for])."""
    others = [k for k in others if k != this_kin]
    after = copy.deepcopy(after)
    if others:
        after["shared"] = (before or {}).get("shared") or uuid.uuid4().hex[:12]
    else:
        after.pop("shared", None)
    changed, failed = [], []
    from cron_helpers import not_done
    for kin in kp.list_agents():
        if kin == this_kin:
            continue
        try:
            cfg = kp.load_agent_config(kin)
            entries = not_done(_entries(cfg))
            at, how = _find(entries, before) if before else (None, "")
            if at is None and kin in others:
                # Written in this window for the first time, or reworded into
                # something this kin has already.
                at, how = _find(entries, after)
            if kin in others:
                theirs = entries[at] if at is not None else {}
                new = {k: v for k, v in copy.deepcopy(after).items()
                       if k not in NOT_SHARED}
                new.update({k: copy.deepcopy(theirs[k]) for k in NOT_SHARED
                            if k in theirs})
                # A separate history that's already going keeps its name, or the
                # job would start again from nothing.
                name = theirs.get("own_history_name")
                if name and new.get("own_history"):
                    new["own_history"] = new["own_history_name"] = name
                if at is None:
                    entries.append(new)
                elif entries[at] == new:
                    continue
                else:
                    entries[at] = new
            elif how == "on":
                entries.pop(at)
            else:
                continue
            cfg["cron_entries"] = entries
            kp.save_agent_config(kin, cfg)
            changed.append(kin)
        except Exception as e:
            kp.append_failure_log("save_failures.log", kin, "shared_kin.share", e)
            failed.append(kin)
    return after, changed, failed


def let_go(entry, this_kin):
    """This kin is leaving a shared wake-up. If that leaves one kin with it, it
    isn't shared any more, and stops saying so. Returns nothing."""
    left = shared_with(entry, this_kin)
    if len(left) != 1:
        return
    cfg = kp.load_agent_config(left[0])
    entries = _entries(cfg)
    at, how = _find(entries, entry)
    if how == "on":
        entries[at] = {k: v for k, v in entries[at].items() if k != "shared"}
        cfg["cron_entries"] = entries
        kp.save_agent_config(left[0], cfg)


# ---- heartbeats ----------------------------------------------------------
#
# A kin has one heartbeat, so nothing is ever added or taken away: a kin that's
# unticked stops following the others and keeps what it has. Being set alike isn't
# enough to count as shared (every new kin's is alike, and off): somebody ticked it.

HB_NOT_SHARED = ("destination", "allowed_destinations")


def beats(hb):
    """What a heartbeat does, in a form two can be compared by."""
    from cron_helpers import _norm_hhmm, cron_entry_fire_times
    h = hb if isinstance(hb, dict) else {}

    def number(key, usual):
        try:
            return max(0, int(h.get(key, usual)))
        except (TypeError, ValueError):
            return usual
    times = h.get("times") if isinstance(h.get("times"), list) else []
    return (bool(h.get("enabled")), number("every_minutes", 120),
            _norm_hhmm(h.get("active_start")) or "09:00",
            _norm_hhmm(h.get("active_end")) or "22:00",
            tuple(cron_entry_fire_times({"times": times})),
            number("quiet_minutes", 0), number("history_tokens", 2500),
            number("kin_messages_per_day", 1), bool(h.get("house_news", True)))


def _follows(theirs, hb):
    sid = (hb or {}).get("shared")
    same = beats(theirs) == beats(hb)
    if sid and (theirs or {}).get("shared") == sid:
        return "on" if same else "own"
    return "same" if same else ""


def who_beats(hb, this_kin):
    """{kin: "on" / "own" / "same" / ""} for every other kin, and this heartbeat."""
    return {k: _follows(kp.load_agent_config(k).get("heartbeat") or {}, hb)
            for k in kp.list_agents() if k != this_kin}


def share_heartbeat(before, after, others, this_kin):
    """Write an edited heartbeat to the other kin ticked. Returns (the one to save
    for this kin, [other kin changed], [kin it couldn't be saved for])."""
    others = [k for k in others if k != this_kin]
    after = copy.deepcopy(after)
    if others:
        after["shared"] = (before or {}).get("shared") or uuid.uuid4().hex[:12]
    else:
        after.pop("shared", None)
    changed, failed = [], []
    for kin in kp.list_agents():
        if kin == this_kin:
            continue
        try:
            cfg = kp.load_agent_config(kin)
            theirs = cfg.get("heartbeat") or {}
            new = dict(copy.deepcopy(theirs))
            if kin in others:
                new.update({k: copy.deepcopy(v) for k, v in after.items()
                            if k not in HB_NOT_SHARED})
            elif _follows(theirs, before) == "on":
                new.pop("shared", None)
            if new != theirs:
                cfg["heartbeat"] = new
                kp.save_agent_config(kin, cfg)
                changed.append(kin)
        except Exception as e:
            kp.append_failure_log("save_failures.log", kin,
                                  "shared_kin.share_heartbeat", e)
            failed.append(kin)
    return after, changed, failed


# ---- tools ---------------------------------------------------------------

def who_has_tool(tool):
    """{kin: whether it has this tool}, as each one's Tools tab would say."""
    import tool_list
    out = {}
    for k in kp.list_agents():
        if tool in tool_list.having("moment"):
            out[k] = tool in kp.proactive_on_for(kp.load_agent_config(k))
        else:
            out[k] = tool in (kp.load_kin_tools(k) or [])
    return out


def give_tool(kin, tool, have=True):
    """Tick or untick one tool for one kin, leaving the rest as they are. On for
    a kin is on for its person too, wherever they talk to it."""
    import tool_list
    if have:
        kp.tick_for_me(kin, [tool])
    if tool in tool_list.having("moment"):
        cfg = kp.load_agent_config(kin)
        off = set(cfg.get("proactive_tools_off") or []) - {tool}
        cfg["proactive_tools_off"] = sorted(off | (set() if have else {tool}))
        kp.save_agent_config(kin, cfg)
        return
    tools = [t for t in (kp.load_kin_tools(kin) or []) if t != tool]
    kp.save_kin_tools(kin, tools + [tool] if have else tools)


# ---- parks ---------------------------------------------------------------

_PARKS_HEADER = """\
# Parks you've saved
#
# One on each line: Name = address. Hearthkin writes this (Tools menu, Parks).
# Only names and addresses: each kin's password is in its own settings.

"""


def _parks_file():
    return kp.CONFIG_DIR / "person-only" / "parks.md"


def load_parks():
    """[(name, address)] in the order they were saved."""
    try:
        text = kp._read_text_tolerant(_parks_file())
    except Exception:
        return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("- "):
            line = line[2:]
        if line.startswith("#") or "=" not in line:
            continue
        name, url = (p.strip() for p in line.split("=", 1))
        if name and url and name not in [n for n, _u in out]:
            out.append((name, url))
    return out


def save_parks(parks):
    path = _parks_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    kp.atomic_write_text(path, _PARKS_HEADER + "".join(
        "- %s = %s\n" % (" ".join(n.replace("=", " ").split()), u)
        for n, u in parks))


def _address(cfg):
    return str(cfg.get("park_server") or "").strip().rstrip("/")


def who_goes(url):
    """The kin whose park this is now."""
    url = (url or "").strip().rstrip("/")
    return [k for k in kp.list_agents()
            if url and _address(kp.load_agent_config(k)) == url]


def seen_addresses():
    """Addresses kin already go to that aren't saved yet, so the window can offer
    them instead of asking for them to be typed again."""
    saved = {u.rstrip("/") for _n, u in load_parks()}
    out = []
    for k in kp.list_agents():
        url = _address(kp.load_agent_config(k))
        if url and url not in saved and url not in out:
            out.append(url)
    return out


def move_park(old, new):
    """The park's address changed: everyone who goes there follows it."""
    moved = who_goes(old) if old and old != new else []
    for kin in moved:
        cfg = kp.load_agent_config(kin)
        cfg["park_server"] = new
        kp.save_agent_config(kin, cfg)
    return moved


def go_to_park(kin, url, password=None, player=None):
    """Point one kin at a park. Its old password is kept if none is given. A kin
    whose park is switched off couldn't play in it, so it's switched to chat."""
    cfg = kp.load_agent_config(kin)
    cfg["park_server"] = url
    if str(cfg.get("park") or "off").strip().lower() == "off":
        cfg["park"] = "chat"
    if password is not None:
        cfg["park_password"] = password
    if player is not None:
        cfg["park_player"] = player
    kp.save_agent_config(kin, cfg)


def leave_park(kin, url):
    """Back to its own park, but only from this one. The password stays in its
    settings, so ticking it again later needs nothing typed."""
    cfg = kp.load_agent_config(kin)
    if _address(cfg) == (url or "").strip().rstrip("/"):
        cfg["park_server"] = ""
        kp.save_agent_config(kin, cfg)


def can_get_in(kin, url, password=None):
    """Whether a password (this kin's own, if none is given) works at a park.
    (how, message), as GameHost.try_door says it."""
    from tools import get_game
    if password is None:
        password = kp.load_agent_config(kin).get("park_password") or ""
    return get_game("tff").try_door(url, password)
