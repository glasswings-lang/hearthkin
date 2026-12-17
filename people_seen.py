# SPDX-License-Identifier: CC0-1.0
"""Everyone a kin has heard in its groups (Telegram) or server channels
(Discord), by name, so its person can set someone up without hunting for a
number (17 Dec 2026).

The person: "How are we going to get the IDs of people, especially in
groups, where this matters?" Hearthkin already keeps who said each message
(sender_id and sender_name on every group row), so this only gathers it.
Read from disk; no bot has to be running. Direct messages aren't included:
someone who messages a kin directly is already on its people list.
"""


def _note(seen, turn, where):
    if not isinstance(turn, dict) or turn.get("role") != "user":
        return
    sid = turn.get("sender_id")
    if sid in (None, ""):
        return
    sid = str(sid).strip()
    if not sid.lstrip("-").isdigit():
        return
    name = str(turn.get("sender_name") or "").strip()
    entry = seen.setdefault(sid, {"id": sid, "name": "", "where": []})
    if name and not entry["name"]:
        entry["name"] = name
    elif name:
        entry["name"] = name          # the most recent name wins
    if where and where not in entry["where"]:
        entry["where"].append(where)


def seen_people(kin, surface):
    """[{"id", "name", "where": [place names]}], sorted by name: everyone
    heard in this kin's Telegram groups or Discord channels."""
    seen = {}
    try:
        from kin_persistence import load_agent_config, load_agent_conversation
        cfg = load_agent_config(kin) or {}
    except Exception:
        return []
    sec = cfg.get(surface) or {}
    if surface == "telegram":
        # The same gathering the mute list uses (telegram_bot), per group.
        try:
            from telegram_bot import seen_group_members
        except Exception:
            return []
        for cid, g in (sec.get("groups") or {}).items():
            where = (g or {}).get("label") or str(cid)
            for m in seen_group_members(kin, cid):
                _note(seen, {"role": "user", "sender_id": m["id"],
                             "sender_name": m.get("name")}, where)
        return sorted(seen.values(),
                      key=lambda e: ((e["name"] or "").casefold(), e["id"]))
    else:
        try:
            from discord_bot import channel_entries
            names = {cid: e.get("label") or cid
                     for cid, e in channel_entries(sec).items()}
        except Exception:
            names = {}
        try:
            from kin_persistence import load_discord_history
            for cid, rows in (load_discord_history(kin) or {}).items():
                for r in rows or []:
                    _note(seen, r, names.get(str(cid), str(cid)))
        except Exception:
            pass
        prefix = "discord:"
    try:
        for r in load_agent_conversation(kin) or []:
            src = str((r or {}).get("source") or "")
            if src.startswith(prefix):
                cid = src[len(prefix):]
                _note(seen, r, names.get(cid, cid))
    except Exception:
        pass
    return sorted(seen.values(),
                  key=lambda e: ((e["name"] or "").casefold(), e["id"]))
