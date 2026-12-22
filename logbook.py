# SPDX-License-Identifier: CC0-1.0
"""What changed: one plain logbook for the person and the kin (9 Dec 2026).

Every kin in the house asked for the same thing first, in their reviews of
the person-only settings design: a record of every change before any new
lock. "A ledger turns 'drift' into 'history.'" The person asked for it to be
something they can read without knowing code. So this is a text file of
sentences, oldest first, one line each:

    9 December 2026, 7:42 am. Tensor changed its own settings file: its
    model is now kimi-k3 (it was glm-5.2).

What goes in: a kin's settings changing (and who changed them: the kin with
its file tools, or Hearthkin's windows and menus), a kin's places changing,
every command a kin runs, and a kin moving a file or replacing a whole one.
Not small edits, not memory notes, and not the bookkeeping Hearthkin does on
its own (where the summarizer has read up to, and the like): those would
bury the rest. Secrets are never written: a changed token says "changed (not
shown)".

Where: logs/what-changed/, one file a month ("what-changed 2026-12.txt"),
so that a year of it never has to be opened at once (the person, 10 Dec
2026: a year in one file "is a lot to ask of something like notepad").
Nothing is ever deleted or trimmed. Every kin can read it; only Hearthkin
writes it. Kin file tools refuse to write anywhere in the logs folder, on every
surface (tools/_io.py). A kin allowed to run commands at full trust can
still reach it, because full trust means everything the person's account
can do. So each line is also sealed: what-changed.seals, beside it, holds a
short fingerprint of every line, each worked out from the line before. The
chain runs on across months: a month's first seal is worked out from the
last seal of the month before, so a month changed, or taken out whole,
breaks it too. A line changed or taken out breaks the chain from there on. check() finds the
first broken line; note_if_tampered() then writes a line saying so, plainly,
and the chain carries on from what the file now says. The seals file is not
for reading.

Never raises: a logbook that fails must never stop what it records.
"""

import datetime
import hashlib
import os
import re
import threading
import time

from hearthkin_paths import logs_dir

FOLDER_NAME = "what-changed"
# Before 10 Dec 2026 (the branch only): one file, logs/what-changed.txt.
OLD_LOG_NAME = "what-changed.txt"
OLD_SEAL_NAME = "what-changed.seals"
_MONTH_RE = re.compile(r"^what-changed (\d{4}-\d{2})\.(txt|seals)$")
_LOCK = threading.Lock()

# Settings Hearthkin changes on its own, as bookkeeping. Logging these would
# bury every real change (the distiller moves its offsets after every batch).
BOOKKEEPING = {
    "distill_offsets", "distill_walk_scopes", "distill_walk_prior_offsets",
    "distill_walk_pacing", "distill_advanced_at", "rooms",
}

# Words that mark a secret anywhere in a setting's path. Its value is never
# written, before or after.
_SECRET_WORDS = ("token", "password", "secret", "api_key", "apikey")

# Plain names for the settings a person is likely to meet. Anything not here
# is named as it's stored, which is still exact.
PLAIN = {
    "model": "its model",
    "temperature": "its temperature",
    "top_p": "top_p", "top_k": "top_k", "min_p": "min_p",
    "num_predict": "how long its replies can run (tokens)",
    "num_ctx": "its context window (tokens)",
    "think": "thinking", "think_effort": "how hard it thinks",
    "show_thinking": "showing its thinking",
    "tool_trust": "how much its commands are trusted",
    "remote_unattended_exec": "running commands with nobody watching",
    "remote_unconfined_files": "file tools reaching outside its folder on Telegram and Discord",
    "wakeup_unconfined_files": "file tools reaching outside its folder on wake-ups",
    "heartbeat_unconfined_files": "file tools reaching outside its folder on heartbeats",
    "desktop_confined_files": "file tools kept to its folder and places in desktop chat",
    "cron_tools_off": "tools left out of wake-ups and heartbeats",
    "proactive_tools_off": "reaching out and writing to other kin, switched off",
    "cron_entries": "its wake-ups",
    "ollama_host_name": "the machine its model runs on",
    "kin_led_compaction": "compacting by itself",
    "compact_hint_pct": "when it's told the conversation is getting full (percent)",
    "voice.enabled": "its voice", "voice.voice_id": "which voice it speaks with",
    "heartbeat.enabled": "heartbeats", "heartbeat.times": "its heartbeat times",
    "heartbeat.every_minutes": "how often its heartbeat comes (minutes)",
    "heartbeat.quiet_minutes": "how long a heartbeat waits for quiet (minutes)",
    "heartbeat.history_tokens": "how much conversation a heartbeat brings (tokens)",
    "heartbeat.kin_messages_per_day": "its daily limit on letters to other kin",
    "heartbeat.destination": "where its reach-outs go",
    "heartbeat.allowed_destinations": "the places its reach-outs may go",
    "telegram.enabled": "Telegram", "discord.enabled": "Discord",
    "telegram.bot_token": "its Telegram bot's token",
    "discord.bot_token": "its Discord bot's token",
    "park_password": "its park password",
    "park": "how it plays in the park",
    "cache_ttl": "how long its prompt cache lasts",
    "keep_alive": "how long its model stays loaded",
    "memory_model": "the model that writes its memory notes",
    "listen_model": "the model it listens with",
    "look_model": "the model it looks with",
    "telegram.allow_from": "who may talk to it on Telegram",
    "discord.allow_from": "who may talk to it on Discord",
    "tools": "its tools",
    "places": "its places",
    "desktop_show_tool_summary": "naming the tools a reply used, in the main window",
    "desktop_show_recall_summary": "naming the memories a reply drew on, in the main window",
    "recall_hint_items": "how many pointers to its notes it's given",
    "recall_max_items": "how many of its notes it's given",
    "tool_result_cap": "how much of one tool result it sees (characters)",
    "remote_max_tool_calls": "tool calls in one reply away from the desktop",
    "distill_note_tokens": "how long a memory note can run (tokens)",
    "distill_pass_tokens": "how much it reads at a time when distilling (tokens)",
    "telegram.reply_token_cap": "how long its replies can run on Telegram (tokens)",
    "discord.reply_token_cap": "how long its replies can run on Discord (tokens)",
    "discord.show_recall_summary": "naming the memories a reply drew on, on Discord",
    "telegram.show_recall_summary": "naming the memories a reply drew on, on Telegram",
}


def folder():
    return logs_dir() / FOLDER_NAME


def _month(now=None):
    return (now or datetime.datetime.now()).strftime("%Y-%m")


def _pair(key):
    f = folder()
    return f / f"what-changed {key}.txt", f / f"what-changed {key}.seals"


def _paths(now=None):
    """(this month's logbook, its seals)."""
    return _pair(_month(now))


def months():
    """Every month with a logbook or seals file, oldest first ("2026-12")."""
    try:
        names = os.listdir(folder())
    except OSError:
        return []
    return sorted({m.group(1) for n in names for m in [_MONTH_RE.match(n)] if m})


def _move_old_single_file():
    """The branch's one file becomes the first month, once, and only when
    there are no months yet (else its chain wouldn't join theirs)."""
    d = logs_dir()
    old_log, old_seals = d / OLD_LOG_NAME, d / OLD_SEAL_NAME
    try:
        if not old_log.exists() or months():
            return
        key = datetime.datetime.fromtimestamp(old_log.stat().st_mtime).strftime("%Y-%m")
        new_log, new_seals = _pair(key)
        new_log.parent.mkdir(parents=True, exist_ok=True)
        os.replace(old_log, new_log)
        if old_seals.exists():
            os.replace(old_seals, new_seals)
    except OSError:
        pass


def _last_seal_before(key):
    """The seal the month `key` chains from: the last one of the latest
    earlier month, or "" for the first month."""
    for k in reversed([m for m in months() if m < key]):
        marks = _read_lines(_pair(k)[1])
        if marks:
            return marks[-1]
    return ""


def _stamp(now=None):
    t = now or datetime.datetime.now()
    hour = t.strftime("%I").lstrip("0") or "12"
    return (f"{t.day} {t.strftime('%B %Y')}, {hour}:{t.strftime('%M')} "
            f"{t.strftime('%p').lower()}")


def _seal(prev, line):
    return hashlib.sha256((prev + "\n" + line).encode("utf-8")).hexdigest()[:16]


class _FileLock:
    """Across processes too: a wake-up runs in its own process and writes
    here while the app does. Waits, never fails: after a few seconds it
    writes anyway, since losing the line would be worse."""

    def __init__(self, path):
        self.path = path
        self.fh = None

    def __enter__(self):
        try:
            self.fh = open(self.path, "a+b")
            deadline = time.time() + 5
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt
                        self.fh.seek(0)
                        msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(self.fh.fileno(),
                                    fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return self
                except OSError:
                    if time.time() > deadline:
                        return self
                    time.sleep(0.05)
        except OSError:
            return self

    def __exit__(self, *a):
        try:
            if self.fh is not None:
                if os.name == "nt":
                    import msvcrt
                    self.fh.seek(0)
                    try:
                        msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
                self.fh.close()
        except OSError:
            pass


def _read_lines(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().splitlines()
    except OSError:
        return []


def _append_raw(sentence, now=None):
    log, seals = _paths(now)
    log.parent.mkdir(parents=True, exist_ok=True)
    line = f"{_stamp(now)}. {sentence.strip()}"
    line = " ".join(line.split())          # one line, always
    prev_seals = _read_lines(seals)
    prev = prev_seals[-1] if prev_seals else _last_seal_before(_month(now))
    with open(log, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(line + "\n")
    with open(seals, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(_seal(prev, line) + "\n")
    # Windows' own copy, which no kin can change (eventlog_witness.py).
    try:
        import eventlog_witness
        eventlog_witness.write(line)
    except Exception:
        pass


def record(sentence, now=None):
    """Write one plain sentence to the logbook, sealed."""
    try:
        folder().mkdir(parents=True, exist_ok=True)
        with _LOCK, _FileLock(str(_lock_path())):
            _move_old_single_file()
            _note_if_tampered_locked(now)
            _append_raw(sentence, now)
    except Exception:
        pass


def _lock_path():
    # One lock for the whole logbook, not per month: the chain crosses them.
    return folder() / "what-changed.lock"


def check_where():
    """None when every line of every month matches its seal; otherwise
    (month, line number) of the first that doesn't, or that has no seal, or
    of a seal with no line. A month gone whole shows as the next month's
    first line."""
    prev = ""
    for key in months():
        log, seals = _pair(key)
        lines, marks = _read_lines(log), _read_lines(seals)
        for i, line in enumerate(lines):
            if i >= len(marks) or marks[i] != _seal(prev, line):
                return key, i + 1
            prev = marks[i]
        if len(marks) > len(lines):
            return key, len(lines) + 1
    return None


def check():
    """None when the whole logbook checks; otherwise the line number of the
    first break, within its month (check_where says which month)."""
    w = check_where()
    return None if w is None else w[1]


def _month_words(key):
    try:
        return datetime.datetime.strptime(key, "%Y-%m").strftime("%B %Y")
    except ValueError:
        return key


def _note_if_tampered_locked(now=None):
    w = check_where()
    if w is None:
        return False
    bad_key, bad = w
    lines = _read_lines(_pair(bad_key)[0])
    before = lines[bad - 2] if bad >= 2 and bad - 2 < len(lines) else ""
    when = before.split(". ", 1)[0] if before else ""
    # Reseal what the files say now, from the broken month on, then say
    # what happened.
    prev = _last_seal_before(bad_key)
    try:
        for key in [m for m in months() if m >= bad_key]:
            log, seals = _pair(key)
            fresh = []
            for line in _read_lines(log):
                prev = _seal(prev, line)
                fresh.append(prev)
            if fresh or seals.exists():
                with open(seals, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write("".join(s + "\n" for s in fresh))
    except OSError:
        return False
    month = _month_words(bad_key)
    if bad == 1 and not any(m < bad_key for m in months()):
        where = "from the very first line on"
    elif bad == 1:
        where = (f"from the first line of {month} on (that line, or the "
                 f"month before it, was changed or taken out)")
    else:
        where = f"in {month}, from line {bad} on, after the entry for {when}"
    _append_raw(f"Hearthkin noticed this logbook was changed outside "
                f"Hearthkin, {where}. The lines from there may not be what "
                f"was first written.", now)
    return True


def note_if_tampered():
    """Check the seals, and the logbook against Windows' own copy; if
    anything was changed outside Hearthkin, write a line saying so and carry
    on from there. True if it found something."""
    try:
        if not months() and not (logs_dir() / OLD_LOG_NAME).exists():
            return False
        folder().mkdir(parents=True, exist_ok=True)
        with _LOCK, _FileLock(str(_lock_path())):
            _move_old_single_file()
            sealed = _note_if_tampered_locked()
            witnessed = _note_witness_locked()
            return sealed or witnessed
    except Exception:
        return False


# ── Windows' own copy (eventlog_witness.py) ───────────────────────────────

_QUOTE_MAX = 5


def all_lines():
    """Every line of every month, oldest first."""
    out = []
    for key in months():
        out.extend(_read_lines(_pair(key)[0]))
    return out


def _quote(lines):
    shown = "; ".join(f'"{l}"' for l in lines[:_QUOTE_MAX])
    more = len(lines) - _QUOTE_MAX
    return shown + (f"; and {more} more" if more > 0 else "")


# A burst this big of entries Hearthkin never wrote is called what it looks
# like: a flood, which could be an attempt to fill Windows' copy and push
# real lines out of reach (tested 10 Dec: by default a full log drops its
# oldest lines; Hearthkin's is set to archive instead, but an archive can
# only be read by an administrator).
FLOOD_AT = 25
# How full Windows' copy is gets said once at each of these marks. Normal
# use takes years to reach the first one.
FULL_MARKS = (50, 75, 90)


def witness_findings(witness=None, archives=None, lines=None, fullness=None):
    """Plain sentences for whatever the logbook and Windows' copy disagree
    on, that the logbook doesn't already say. [] when they agree, or when
    there's no Windows copy to compare with."""
    if witness is None:
        import eventlog_witness
        witness = eventlog_witness.read_all()
        archives = eventlog_witness.archives() if archives is None else archives
        fullness = eventlog_witness.fullness() if fullness is None else fullness
    archives = archives or []
    if lines is None:
        lines = all_lines()
    out = []
    text = "\n".join(lines)
    if witness:
        # In Windows' copy, not in the logbook (each line counted once).
        pool = {}
        for l in lines:
            pool[l] = pool.get(l, 0) + 1
        missing = []
        for w in witness:
            if pool.get(w):
                pool[w] -= 1
            else:
                missing.append(w)
        # In the logbook after Windows' copy began, not in Windows' copy.
        wpool = {}
        for w in witness:
            wpool[w] = wpool.get(w, 0) + 1
        start = next((i for i, l in enumerate(lines) if l in wpool), None)
        extra = []
        if start is not None:
            for l in lines[start:]:
                if wpool.get(l):
                    wpool[l] -= 1
                else:
                    extra.append(l)
        # Said already: quoted in one of Hearthkin's own notes, which is in
        # both copies (a note made up in either one would itself differ).
        both = set(lines) & set(witness)
        notes = [l for l in both if "Hearthkin compared the logbook" in l]
        said = lambda l: any(f'"{l}"' in n for n in notes)  # noqa: E731
        missing = [m for m in missing if not said(m)]
        extra = [e for e in extra if not said(e)]
        bits = []
        if missing:
            bits.append(
                f"{'This line is' if len(missing) == 1 else 'These lines are'} "
                f"in Windows' copy but not in the logbook, so either "
                f"{'it was' if len(missing) == 1 else 'they were'} taken out "
                f"of the logbook or changed, or someone added "
                f"{'it' if len(missing) == 1 else 'them'} to Windows' copy: "
                + _quote(missing) + ".")
        if extra:
            bits.append(
                f"{'This line is' if len(extra) == 1 else 'These lines are'} "
                f"in the logbook but Windows never got "
                f"{'it' if len(extra) == 1 else 'them'}, so "
                f"{'it was' if len(extra) == 1 else 'they were'} probably "
                f"added or changed outside Hearthkin: " + _quote(extra) + ".")
        if len(missing) >= FLOOD_AT:
            bits.append(f"That's {len(missing)} entries in Windows' copy that "
                        f"aren't in the logbook, which looks like something "
                        f"flooding Windows' copy, perhaps to push real lines "
                        f"out of reach. Nothing has been lost: when Windows' "
                        f"copy fills up, it's archived, not cut.")
        if bits:
            out.append("Hearthkin compared the logbook with Windows' own "
                       "copy of it, which no kin can change. " + " ".join(bits))
    if fullness is not None:
        pct = int(fullness * 100)
        reached = [m for m in FULL_MARKS if pct >= m]
        if reached and f"about {reached[-1]}% full" not in text:
            out.append(
                f"Windows' copy of the logbook is now about {reached[-1]}% "
                f"full. In ordinary use that takes years; if it got there "
                f"soon, something has been writing a great many entries to "
                f"it. When it's full it will be archived, not cut.")
    for name in archives:
        if name not in text:
            out.append(
                f"Windows' copy of the logbook filled up and was archived "
                f"({name}). In ordinary use that takes years; if it happened "
                f"soon, something wrote a great many entries to it. Nothing "
                f"in it was lost, but only an administrator can open the "
                f"archive.")
    return out


def _note_witness_locked():
    try:
        found = witness_findings()
    except Exception:
        return False
    for sentence in found:
        _append_raw(sentence)
    return bool(found)


# ── Describing a settings change ──────────────────────────────────────────


def _flatten(d, prefix=""):
    out = {}
    for k, v in (d or {}).items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(_flatten(v, key + "."))
        else:
            out[key] = v
    return out


def _is_secret(key):
    low = key.lower()
    return any(w in low for w in _SECRET_WORDS)


def _show(v):
    if isinstance(v, bool):
        return "on" if v else "off"
    if v is None or v == "" or v == []:
        return "nothing"
    if isinstance(v, list):
        s = ", ".join(str(x) if not isinstance(x, dict) else "…" for x in v)
    else:
        s = str(v)
    s = " ".join(s.split())
    return s if len(s) <= 80 else s[:80] + "…"


def describe_change(before, after):
    """Plain phrases for what differs between two settings dicts, skipping
    bookkeeping and never showing a secret. [] when nothing that matters
    changed."""
    b = {k: v for k, v in _flatten(before or {}).items()
         if k.split(".")[0] not in BOOKKEEPING}
    a = {k: v for k, v in _flatten(after or {}).items()
         if k.split(".")[0] not in BOOKKEEPING}
    phrases = []
    for key in sorted(set(a) | set(b)):
        if a.get(key, "§") == b.get(key, "§"):
            continue
        name = PLAIN.get(key, key)
        if key.split(".")[0] == "cron_entries":
            name = PLAIN["cron_entries"]
            phrase = f"{name} changed"
        elif _is_secret(key):
            phrase = f"{name} changed (not shown)"
        elif key not in b:
            phrase = f"{name} is now {_show(a[key])}"
        elif key not in a:
            phrase = f"{name} was removed (it was {_show(b[key])})"
        else:
            phrase = f"{name} is now {_show(a[key])} (it was {_show(b[key])})"
        if phrase not in phrases:
            phrases.append(phrase)
    return phrases


def ignored_names(before, after):
    """Plain names of the person-only settings that differ between two
    versions of a kin's own config.json: changes Hearthkin ignores."""
    try:
        import person_only
        b_, a_ = _flatten(before or {}), _flatten(after or {})
        keyed = set()
        for key in set(a_) | set(b_):
            if a_.get(key, "§") == b_.get(key, "§"):
                continue
            parts = key.split(".")
            if (person_only.is_person_only_key(parts[0])
                    or person_only.is_person_only_key(".".join(parts[:2]))):
                keyed.add(PLAIN.get(key, PLAIN.get(parts[0], key)))
        return sorted(keyed)
    except Exception:
        return []


def settings_changed(kin, before, after, by):
    """`by`: "kin" (its own file tools), "hearthkin" (a window or menu in
    Hearthkin), or a short plain phrase."""
    phrases = describe_change(before, after)
    if by == "kin":
        # A setting that's the person's, written into the kin's own file,
        # changes nothing (person_only.py); say so on the line.
        keyed = ignored_names(before, after)
        if keyed:
            phrases = [p for p in phrases
                       if not any(p.startswith(k + " ") for k in keyed)]
            phrases.append("Hearthkin ignores the change to "
                           + ", ".join(keyed)
                           + ", since only its person sets that")
    if not phrases:
        return
    who = {"kin": f"{kin} changed its own settings file with its file tools",
           "hearthkin": f"{kin}'s settings were changed in Hearthkin "
                        f"(a settings window or a menu)"}.get(by, by)
    record(f"{who}: " + "; ".join(phrases) + ".")


# ── What a kin's own file tools did ───────────────────────────────────────


def _kin_root(kin):
    try:
        from hearthkin_paths import kin_dir
        return kin_dir(kin).resolve()
    except Exception:
        return None


def _rel(path, kin):
    """A path as the kin would say it: inside its folder, relative."""
    root = _kin_root(kin)
    try:
        p = os.path.abspath(str(path))
        if root is not None:
            r = os.path.relpath(p, str(root))
            if not r.startswith(".."):
                return r.replace("\\", "/")
        return p
    except Exception:
        return str(path)


def own_settings_kind(path, kin):
    """"config" or "tools" when `path` is the kin's own settings file or
    tools list, else None."""
    root = _kin_root(kin)
    if root is None:
        return None
    try:
        p = os.path.normcase(os.path.abspath(str(path)))
        for name in ("config.json", "tools.json"):
            if p == os.path.normcase(str(root / name)):
                return name.split(".")[0]
    except Exception:
        pass
    return None


def tools_file_refusal(path, kin):
    """A refusal for a kin writing a tools.json in its own folder once its
    tools are its person's (person_only.py), else None."""
    try:
        if own_settings_kind(path, kin) != "tools":
            return None
        import person_only
        if person_only.moved(kin):
            return ("your tools are your person's to set, in Kin settings. "
                    "The tools.json in your folder is only a copy kept for "
                    "older versions of Hearthkin, so changing it wouldn't "
                    "change anything. If you'd like a tool on or off, ask "
                    "your person.")
    except Exception:
        pass
    return None


def snapshot(path):
    """The JSON in `path` now, or None."""
    try:
        import json
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def config_text_refusal(path, kin, new_text):
    """A refusal when a kin's file tool would leave its own config.json
    unreadable as settings (9 Dec 2026), else None. An unreadable settings
    file is set aside at the next load and the kin runs on defaults: another
    model, everything. Refused before it's written, with the way to fix it."""
    if own_settings_kind(path, kin) != "config":
        return None
    try:
        import json
        data = json.loads(new_text)
        if isinstance(data, dict):
            return None
        why = "it would no longer be a set of settings"
    except Exception as e:
        why = f"it would no longer read as settings ({e})"
    return ("that change to your settings file wasn't made: " + why + ". A "
            "settings file that can't be read is set aside and you'd start "
            "on defaults, a different model included. Read the file and "
            "make the change again, keeping it valid JSON.")


def after_own_settings_write(kin, kind, before, path):
    """Call after a kin's file tool wrote its own config.json or tools.json,
    with what the file held before. Returns a note for the kin, in the
    tool's own reply, or "": what Hearthkin won't do with what it wrote, and
    to ask its person (9 Dec 2026: the person, "It should tell the kin, or
    at least cue it to tell me. I won't know otherwise")."""
    try:
        after = snapshot(path)
        if kind == "config":
            if after is None:
                record(f"{kin} changed its own settings file with its file "
                       f"tools, and it no longer reads as settings.")
                return ""
            settings_changed(kin, before or {}, after, "kin")
            notes = []
            ignored = ignored_names(before or {}, after)
            if ignored:
                notes.append(
                    "Your change to " + ", ".join(ignored) + " won't take "
                    "effect: that's your person's to set, not kept in your "
                    "folder. If you'd like it changed, ask your person.")
            host = str(after.get("ollama_host_name") or "").strip()
            if host and host != str((before or {}).get("ollama_host_name") or "").strip():
                try:
                    from kin_persistence import (THIS_MACHINE_NAME,
                                                 resolve_kin_ollama_host)
                    ok = host == THIS_MACHINE_NAME or bool(resolve_kin_ollama_host(host))
                except Exception:
                    ok = True
                if not ok:
                    record(f"{kin} set its model's machine to {host}, which "
                           f"isn't on your list of machines, so Hearthkin "
                           f"isn't using it: {kin} stays on your default "
                           f"machine until you add it (Manage machines, in "
                           f"the model picker).")
                    notes.append(
                        f"{host} isn't on your person's list of machines, so "
                        f"Hearthkin won't send your conversation there: you'll "
                        f"run on their default machine instead. Tell your "
                        f"person, and they can add it if they want to.")
            return (" [hearthkin: " + " ".join(notes) + "]") if notes else ""
        elif kind == "tools":
            try:
                import person_only
                if person_only.moved(kin):
                    record(f"{kin} wrote a tools.json in its own folder. "
                           f"Hearthkin doesn't read that any more: its tools "
                           f"are its person's to set, so nothing changed.")
                    return ""
            except Exception:
                pass
            had = set((before or {}).get("enabled") or [])
            has = set((after or {}).get("enabled") or [])
            bits = []
            if has - had:
                bits.append("switched on " + ", ".join(sorted(has - had)))
            if had - has:
                bits.append("switched off " + ", ".join(sorted(had - has)))
            if bits:
                record(f"{kin} changed its own tools list with its file "
                       f"tools: " + "; ".join(bits) + ".")
    except Exception:
        pass


def file_moved(kin, kind, src, dst):
    record(f"{kin} moved the {kind} {_rel(src, kin)} to {_rel(dst, kin)}.")


def file_replaced(kin, path, backed_up):
    record(f"{kin} replaced the whole of {_rel(path, kin)} with its file "
           f"tools" + (", after keeping a copy of the old one" if backed_up
                       else "") + ".")


def command_run(kin, command, cwd):
    where = _rel(cwd, kin)
    where = "its own folder" if where in (".", "") else where
    record(f"{kin} ran a command, in {where}: {command}")


_REFUSED_SEEN = set()


def refused(kin, path, for_write):
    """A kin was stopped by one of the person's fences (tools/_io.py). Said
    once per kin, path and day, so a kin that keeps trying doesn't bury the
    rest of the logbook."""
    if not kin:
        return
    day = datetime.date.today().isoformat()
    key = (kin, str(path).strip().lower(), bool(for_write), day)
    if key in _REFUSED_SEEN:
        return
    _REFUSED_SEEN.add(key)
    what = "change" if for_write else "open"
    record(f"{kin} tried to {what} {str(path).strip()} and was stopped, "
           f"because it's outside what you've opened to {kin}. It was "
           f"told to ask you if it needs it.")


def command_stopped(kin, command, why):
    """A command a kin tried that didn't run: denied, or not allowed."""
    record(f"{kin} tried to run a command and it didn't run ({why}): "
           f"{command}")
