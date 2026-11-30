# SPDX-License-Identifier: CC0-1.0
"""One line asking a kin to jot something in its journal, after a few of its
person's messages with nothing written (30 Nov 2026).

A kin could talk for a whole conversation and write nothing down; its person
kept having to ask it to. Now, after `journal_nudge_every` of the person's
messages (default 6, 0 = off) with no write to memory.md or anything under
memory/ (the journal is there), the kin gets one line beside the person's
next message: if something mattered, put one line in today's journal with
`note`, then keep talking. A quick note, not tending.

The count is per kin, across every place it talks (desktop, Telegram,
Discord), kept in `journal_nudge.json` in the kin's folder so it survives a
restart. Any write resets it, so a kin that journals on its own never sees the
line. After the line is given the count starts again, so a kin that lets it
pass is asked again only after the same number of messages.

Only for a kin that has `note` on this send: the line names it.

`inject` follows `memory_recall.inject_into_messages`: never raises, returns
`messages` unchanged when there's nothing to add, and puts the line as its
own message just before the person's latest one (or onto the end of the
Hearthkin note already sitting there), so the person's words stay last and
the cached part of the conversation is untouched.
"""

import json

_STATE_FILE = "journal_nudge.json"


def _every(cfg):
    try:
        return max(0, int((cfg or {}).get("journal_nudge_every", 6) or 0))
    except (TypeError, ValueError):
        return 0


def _state_path(kin):
    from kin_persistence import agent_dir
    return agent_dir(kin) / _STATE_FILE


def _load(kin):
    try:
        data = json.loads(_state_path(kin).read_text(encoding="utf-8"))
        return float(data.get("last_write", -1)), int(data.get("count", 0))
    except Exception:
        return None, 0


def _save(kin, last_write, count):
    try:
        _state_path(kin).write_text(
            json.dumps({"last_write": last_write, "count": count}),
            encoding="utf-8")
    except Exception:
        pass


def _newest_write(kin):
    """When the kin last wrote to memory.md or anything under memory/ (the
    journal is there), or 0 if never. Compared with the last one seen, not
    with the clock: Windows can stamp a file a little ahead of time.time(),
    and comparing against the clock counted one write as several."""
    import os
    from kin_persistence import agent_dir
    base = agent_dir(kin)
    newest = 0.0
    try:
        mem = base / "memory.md"
        if mem.exists():
            newest = mem.stat().st_mtime
        logs = base / "memory"
        if logs.is_dir():
            for root, _dirs, files in os.walk(logs):
                for f in files:
                    try:
                        newest = max(newest,
                                     os.path.getmtime(os.path.join(root, f)))
                    except OSError:
                        continue
    except Exception:
        pass
    return newest


def due(kin, cfg):
    """Count one more message from the person. True when this is the one
    that gets the line. Also used by tests."""
    every = _every(cfg)
    if every <= 0 or not kin:
        return False
    newest = _newest_write(kin)
    last_write, count = _load(kin)
    if last_write is None or newest != last_write:
        count = 0      # first time, or the kin wrote something: start again
    count += 1
    if count >= every:
        _save(kin, newest, 0)
        return True
    _save(kin, newest, count)
    return False


def inject(messages, kin, cfg, tool_names=None):
    """`messages` with the journal nudge beside the person's latest message
    when it's due, else `messages` unchanged. Never raises."""
    try:
        if tool_names is None:
            from kin_persistence import load_kin_tools
            tool_names = load_kin_tools(kin) or []
        if "note" not in set(tool_names or ()):
            return messages
        last = None
        for i in range(len(messages) - 1, -1, -1):
            m = messages[i]
            if isinstance(m, dict) and m.get("role") == "user":
                last = i
                break
        if last is None or not due(kin, cfg):
            return messages
        from kin_persistence import load_app_prompt
        line = (load_app_prompt("journal_nudge", kin) or "").strip()
        if not line:
            return messages
        out = list(messages)
        prev = out[last - 1] if last > 0 else None
        if (isinstance(prev, dict) and prev.get("role") == "user"
                and isinstance(prev.get("content"), str)
                and prev["content"].lstrip().startswith("[hearthkin")):
            out[last - 1] = dict(prev, content=prev["content"] + "\n\n" + line)
        else:
            out.insert(last, {"role": "user", "content": line})
        return out
    except Exception:
        return messages
