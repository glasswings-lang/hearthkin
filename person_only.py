# SPDX-License-Identifier: CC0-1.0
"""Settings only the person decides, kept where no kin can reach (9 Dec 2026).

docs/design/person-only-settings.md, section 2, agreed key by key with the
person. The rule the person and Claude settled on that morning: lock what
something OUTSIDE the kin could use (a web page, a stranger in a group, a
model in a bad state acting through the kin); log, don't lock, what is the
kin's own self. So these move out of the kin's folder:

  * which tools it has (was tools.json), and the tools switched off on
    wake-ups and heartbeats;
  * running commands, and how trusted;
  * the fence switches (Telegram/Discord, wake-ups, heartbeats);
  * who can talk to it on Telegram and Discord and what each may do (the
    whole telegram and discord sections, tokens included until they move
    into the Windows credential store);
  * where its reach-outs may go, and its daily limit on letters to kin;
  * the caps on tool calls in a turn;
  * the park password (a secret).

Everything else stays in the kin's own config.json, the kin's to change, and
every change is written in the logbook (logbook.py). The machine a kin's
model runs on stays the kin's too, but only one on the person's list of
machines (kin_persistence.resolve_kin_ollama_host): any other address is
refused, because that one setting decides where the whole conversation is
sent.

Where: ~/.hearthkin/person-only/<kin>.json, the file that already holds the
kin's places (tools/_places.py). Hearthkin's file tools refuse that folder to
every kin on every surface. A kin's settings as the rest of Hearthkin sees
them are the kin's config.json with these laid over it (kin_persistence.
_load_agent_config_raw); a kin writing one of these into its own config.json
changes nothing, and the next save takes it back out.

An existing kin moves over once, the first time its settings are read: the
values are copied from its config.json and tools.json into the person-only
file, and copies of both old files are kept in person-only/backups/, where no
kin can read them (they hold tokens).

Expand, then contract (decided 9 Dec 2026, after two kin's wake-ups ran this
branch and then an older Hearthkin against the same folder). For now the old
places are still written as copies: every save puts the whole of a kin's
settings in its config.json and its tools in tools.json, as an older
Hearthkin expects, so opening one after this one still works. Only the
person-only file is trusted. A kin's edit to the copies changes nothing, is
logged, and is put back by the next save; tools.json is refused to the kin's
file tools outright. A later release stops writing the copies and scrubs
the tokens out of them, once the person says the change is staying.

A kin allowed to run commands at full trust can still reach all of this,
because full trust means everything the person's account can do. That limit
is in the design doc, section 6, and stays true.
"""

import copy
import datetime
import json
import shutil
import threading

from hearthkin_paths import config_dir, kin_dir

TOP_KEYS = (
    "tool_trust", "remote_unattended_exec",
    "remote_unconfined_files", "wakeup_unconfined_files",
    "heartbeat_unconfined_files", "desktop_confined_files",
    "cron_tools_off", "proactive_tools_off",
    "remote_max_tool_calls", "max_calls_per_round", "max_tool_iterations",
    "telegram", "discord",
    "park_password",
)
NESTED_KEYS = {
    "heartbeat": ("destination", "allowed_destinations",
                  "kin_messages_per_day"),
}

_LOCK = threading.RLock()


def folder():
    return config_dir() / "person-only"


def path_for(kin):
    return folder() / f"{kin}.json"


def is_person_only_key(key):
    """True for a top-level key, or "section.key" for a nested one."""
    if key in TOP_KEYS:
        return True
    head, _, tail = key.partition(".")
    return tail in NESTED_KEYS.get(head, ())


def _read(kin):
    p = path_for(kin)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write(kin, data):
    from kin_persistence import atomic_write_json
    p = path_for(kin)
    p.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(p, data)


def split(cfg):
    """(kin_part, person_part) of a whole settings dict. Neither shares
    nested objects with `cfg`."""
    kin_part = copy.deepcopy(dict(cfg or {}))
    person = {}
    for k in TOP_KEYS:
        if k in kin_part:
            person[k] = kin_part.pop(k)
    for section, subs in NESTED_KEYS.items():
        sec = kin_part.get(section)
        if isinstance(sec, dict):
            got = {s: sec.pop(s) for s in subs if s in sec}
            if got:
                person[section] = got
    return kin_part, person


def settings(kin):
    """The person-only settings as saved, {} before the move."""
    s = _read(kin).get("settings")
    return s if isinstance(s, dict) else {}


def tools(kin):
    """The kin's tools as its person set them, or None before the move."""
    t = _read(kin).get("tools")
    return list(t) if isinstance(t, list) else None


def moved(kin):
    return bool(_read(kin).get("settings_moved"))


def overlay(merged, kin, defaults):
    """Lay the person-only settings over `merged` (the kin's config.json
    already merged with defaults), in place. What the kin's own file says
    about any of these keys is ignored: a key the person never set takes the
    default, not the kin's value."""
    s = settings(kin)
    for k in TOP_KEYS:
        if k in s:
            v = copy.deepcopy(s[k])
            if isinstance(v, dict) and isinstance(defaults.get(k), dict):
                v = {**copy.deepcopy(defaults[k]), **v}
            merged[k] = v
        elif k in defaults:
            merged[k] = copy.deepcopy(defaults[k])
        else:
            merged.pop(k, None)
    for section, subs in NESTED_KEYS.items():
        sec = merged.get(section)
        if not isinstance(sec, dict):
            continue
        mine = s.get(section) if isinstance(s.get(section), dict) else {}
        dsec = defaults.get(section) if isinstance(defaults.get(section), dict) else {}
        for sub in subs:
            if sub in mine:
                sec[sub] = copy.deepcopy(mine[sub])
            elif sub in dsec:
                sec[sub] = copy.deepcopy(dsec[sub])
            else:
                sec.pop(sub, None)
    return merged


def save_person_part(kin, person_part):
    """Write the person-only half of a save. Returns the old half, for the
    logbook."""
    with _LOCK:
        data = _read(kin)
        old = data.get("settings") if isinstance(data.get("settings"), dict) else {}
        data["settings"] = copy.deepcopy(person_part)
        data["settings_moved"] = True
        _write(kin, data)
        return old


def save_tools(kin, enabled):
    with _LOCK:
        data = _read(kin)
        old = data.get("tools") if isinstance(data.get("tools"), list) else []
        data["tools"] = sorted({str(t) for t in (enabled or [])})
        data["settings_moved"] = True
        _write(kin, data)
        write_tools_copy(kin, data["tools"])
    try:
        import logbook
        had, has = set(old), set(data["tools"])
        bits = []
        if has - had:
            bits.append("switched on " + ", ".join(sorted(has - had)))
        if had - has:
            bits.append("switched off " + ", ".join(sorted(had - has)))
        if bits:
            logbook.record(f"{kin}'s tools were changed in Hearthkin: "
                           + "; ".join(bits) + ".")
    except Exception:
        pass


def write_tools_copy(kin, enabled):
    """The copy of a kin's tools in its own tools.json, for an older
    Hearthkin (expand, then contract). Never read by this one."""
    try:
        from tools import save_agent_tools_file
        home = kin_dir(kin)
        if home.is_dir():
            save_agent_tools_file(home / "tools.json", list(enabled or []))
    except Exception:
        pass


def move_over(kin):
    """Copy an existing kin's person-only settings out of its folder, once.
    Safe to call every load: does nothing after the first time. The old
    files are left as they are, for an older Hearthkin (see the top)."""
    with _LOCK:
        if moved(kin):
            return False
        home = kin_dir(kin)
        cfg_path = home / "config.json"
        tools_path = home / "tools.json"
        try:
            raw = (json.loads(cfg_path.read_text(encoding="utf-8"))
                   if cfg_path.exists() else {})
            if not isinstance(raw, dict):
                return False
        except Exception:
            return False          # an unreadable file is left for the loader
        try:
            tools_raw = (json.loads(tools_path.read_text(encoding="utf-8"))
                         if tools_path.exists() else {})
            enabled = list((tools_raw or {}).get("enabled") or [])
        except Exception:
            enabled = []
        # Copies of what's being moved, where no kin can read them.
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        bdir = folder() / "backups" / f"{kin}-before-the-move-{stamp}"
        try:
            bdir.mkdir(parents=True, exist_ok=True)
            for p in (cfg_path, tools_path):
                if p.exists():
                    shutil.copy2(p, bdir / p.name)
        except OSError:
            return False          # no copy, no move
        _kin_part, person_part = split(raw)
        data = _read(kin)
        data["settings"] = person_part
        data["tools"] = sorted({str(t) for t in enabled})
        data["settings_moved"] = True
        _write(kin, data)
        try:
            import logbook
            if not person_part and not enabled:
                return True       # nothing was there to move; nothing to say
            logbook.record(
                f"Hearthkin copied {kin}'s person-only settings out of its "
                f"folder, to where only you can change them: its tools, "
                f"commands, folder fences, Telegram and Discord, where it "
                f"may post, its tool-call limits and its park password. "
                f"From now on only your copy counts. The old copy stays in "
                f"its folder so an older Hearthkin still works. Nothing "
                f"about them changed.")
        except Exception:
            pass
        return True


def rename(old, new):
    """A kin renamed keeps its person-only file (settings, tools, places).
    Before 9 Dec 2026 a rename left its places behind under the old name."""
    with _LOCK:
        src, dst = path_for(old), path_for(new)
        try:
            # The old file is the real one. Anything under the new name can
            # only be a blank made by a read between the folder's rename and
            # this one, so it's replaced.
            if src.exists():
                src.replace(dst)
                return True
        except OSError:
            pass
        return False
