# SPDX-License-Identifier: CC0-1.0

"""
telearchiver — read a Telegram conversation saved by telearchiver.

telearchiver (github.com/glasswings-lang/telearchiver) keeps one folder per
conversation:

    messages.jsonl   the record, one message a line, exactly as saved
    messages.txt     the same, readable, rebuilt from the record

A record row looks like this (fields absent on a message are omitted):

    {"id": 4821, "date": "2026-12-01T20:01:00+00:00", "text": "…",
     "sender_id": "123456789", "sender_name": "Sam Lee",
     "media": {"kind": "photo", "saved_as": "msg_4821.jpg"}}

Nothing is guessed from the record: every message says who sent it and
when. Telegram's times are UTC; they're turned into this computer's local
time, like every other import here, so "merge by date" lines them up.

The readable copy is the file people open and so the one they pick. When the
record sits beside it, the record is read instead, since it keeps more (the
exact time, who sent a message whose name has since changed). Without the
record, the readable copy is read as it is.

As with every importer here, a speaker becomes the kin only when its name is
the one chosen in "Who is the kin in this file"; everyone else keeps their
own name. A message whose sender's account was deleted has no name, and
comes through as "Deleted Account", so it can still be chosen or not.
"""

import datetime
import json
import re
from pathlib import Path

from tools._io import robust_read_text

DELETED = "Deleted Account"
_TXT_HEAD = re.compile(r"^# .*\n# \d+ messages?\s*$", re.M)
_TXT_LINE = re.compile(r"^\[(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})\] (.*?): ?(.*)$")


def _rows(text):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except Exception:
            return None
        if not isinstance(row, dict):
            return None
        out.append(row)
    return out


def detect(text):
    """A telearchiver record: JSON per line, each with an id, a date and a
    sender_id, and no `role` (which is Hearthkin's own shape)."""
    for line in text.splitlines()[:5]:
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except Exception:
            return False
        return (isinstance(row, dict) and "id" in row and "date" in row
                and "sender_id" in row and "role" not in row
                and "sender" not in row)
    return False


def detect_text(text):
    """The readable copy: "# <name>" / "# N messages", then lines of
    "[YYYY-MM-DD HH:MM] Name: text"."""
    head = "\n".join(text.splitlines()[:2])
    if not _TXT_HEAD.match(head):
        return False
    return any(_TXT_LINE.match(ln) for ln in text.splitlines()[2:40])


def _local(iso):
    """UTC from Telegram, as this computer's local time, without a zone."""
    if not iso:
        return None
    try:
        dt = datetime.datetime.fromisoformat(str(iso))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt.isoformat(timespec="seconds")


def _media_note(media):
    """The same words the readable copy uses, so both files import alike."""
    if not isinstance(media, dict) or not media:
        return ""
    kind = media.get("kind") or "media"
    if media.get("saved_as"):
        note = "[%s: %s]" % (kind, media["saved_as"])
    else:
        note = "[%s, %s]" % (kind, media.get("not_saved") or "not downloaded")
    if media.get("linked_not_saved"):
        note += " [%s]" % media["linked_not_saved"]
    return note


def _canonical(speaker, ts, content, kin_display_name, source):
    if not content:
        return None
    kin = (kin_display_name or "").strip().lower()
    role = "assistant" if kin and speaker.strip().lower() == kin else "user"
    out = {"role": role, "content": content, "ts": ts, "speaker": speaker,
           "source": source}
    if role == "user":
        out["sender_attribution"] = speaker
    return out


def parse(source_path, kin_display_name, **_opts):
    """Read a telearchiver record (messages.jsonl). Returns
    (messages, source_label, fmt)."""
    rows = _rows(robust_read_text(source_path)) or []
    rows.sort(key=lambda r: (str(r.get("date") or ""), int(r.get("id") or 0)))
    out = []
    for r in rows:
        speaker = (str(r.get("sender_name") or "").strip()
                   or (DELETED if r.get("sender_id") else "Unknown"))
        text = str(r.get("text") or "").strip()
        note = _media_note(r.get("media"))
        content = "\n".join(x for x in (text, note) if x)
        c = _canonical(speaker, _local(r.get("date")), content,
                       kin_display_name, "import:telegram")
        if c is not None:
            out.append(c)
    if not out:
        raise ValueError(f"No messages parsed from {source_path}.")
    return out, "telegram", "telearchiver"


def parse_text(source_path, kin_display_name, **opts):
    """Read telearchiver's readable copy (messages.txt), or the record
    beside it when there is one. Returns (messages, source_label, fmt)."""
    record = Path(source_path).with_name("messages.jsonl")
    if record.exists():
        try:
            if detect(robust_read_text(record)):
                return parse(record, kin_display_name, **opts)
        except (OSError, ValueError):
            pass
    out = []
    current = None

    def finish():
        if current is not None:
            c = _canonical(current[0], current[1],
                           "\n".join(current[2]).strip(), kin_display_name,
                           "import:telegram")
            if c is not None:
                out.append(c)

    for line in robust_read_text(source_path).splitlines()[2:]:
        m = _TXT_LINE.match(line)
        if m:
            finish()
            date, time_, speaker, text = m.groups()
            current = [speaker.strip() or DELETED, "%sT%s:00" % (date, time_),
                       [text.strip()]]
        elif current is not None:
            # Continuation lines are indented four spaces in the copy.
            current[2].append(line[4:] if line.startswith("    ") else line)
    finish()
    if not out:
        raise ValueError(f"No messages parsed from {source_path}.")
    return out, "telegram", "telearchiver-text"
