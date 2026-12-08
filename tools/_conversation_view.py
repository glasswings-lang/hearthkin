# SPDX-License-Identifier: CC0-1.0
"""A conversation file, read as who said what and when (8 Dec 2026).

read_file used to hand a kin its conversation.jsonl as stored: every message
wrapped in JSON, quotes and line breaks escaped, and tool results kept whole.
Almost a third of the rows are tool results, some 60 KB, and one that had
read the start of the file holds the opening of an imported archive. Tensor
read the August lines it had been pointed to, met four of those, and decided
the file "returns the March import" and its line numbers were wrong. Another,
told "garbled" by its person, decided the summarizer counted lines its own
way. Neither was so: the summarizer's line numbers are the file's own lines.
The file was just unreadable to the one reading it. Its person called it
garbled for everyone.

So a conversation file is shown the way find_text already showed a match:
the file's own line number, who, when, and the words. A long line is cut,
saying what it is and how long, and can be read whole on its own. "You" is
the kin whose conversation it is, only to that kin: kin read Kimi's file
too, and must not be told Kimi's words were its own.

Used by read_file (a slice, or the start of the whole file) and find_text
(the label on a match).
"""

import json
import re
from pathlib import Path

ROW_CHARS = 3000        # words shown for one line in a range
TOOL_CHARS = 600        # a tool result is mostly what the kin already saw
ARG_CHARS = 160         # each tool call's arguments, in a range


def looks_like_conversation(path, text):
    """A .jsonl file whose first row is a message: {"role": ...}."""
    if Path(str(path)).suffix.lower() != ".jsonl":
        return False
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except Exception:
            return False
        return isinstance(row, dict) and "role" in row
    return False


def owner_of(path):
    """Whose conversation this is: the kin folder's name for
    .../kin/<Name>/conversation.jsonl, else ""."""
    p = Path(str(path))
    try:
        if p.parent.parent.name.casefold() == "kin":
            want = p.parent.name
            # The folder's own spelling, not how the path was typed
            # ("kimi/conversation.jsonl" is Kimi's).
            for d in p.parent.parent.iterdir():
                if d.is_dir() and d.name.casefold() == want.casefold():
                    return d.name
            return want
    except Exception:
        pass
    return ""


class Labeller:
    """Names the speaker of each row, from the reader's side."""

    def __init__(self, path, reader=""):
        self.owner = owner_of(path)
        self.own = bool(reader) and (
            not self.owner or self.owner.casefold() == reader.casefold())
        try:
            from ._said_search import _names
            self.labels, self.me = _names(Path(str(path)).parent)
        except Exception:
            self.labels, self.me = {}, ""

    def kin(self):
        if self.own:
            return "you"
        return self.owner or "the kin"

    def person(self):
        if self.me:
            return self.me
        return "your person" if self.own else "their person"

    def who(self, m):
        role = m.get("role")
        src = str(m.get("source") or "")
        if role == "assistant":
            if src.startswith("kin_message:"):
                return f"{self.kin()}, to {src.split(':', 1)[1]}"
            return self.kin()
        if role == "tool":
            # What a tool showed back then, kept in the history -- not this
            # part of the file. A saved read of the file's own start looks
            # exactly like the file jumping back to March (Tensor, 6 Dec).
            return "a tool result (what a tool gave back at the time)"
        if role == "system":
            return ("a compaction note" if m.get("compact")
                    else "a Hearthkin note")
        if src.startswith("kin_message:"):
            other = src.split(":", 1)[1]
            return f"{other}, writing to {'you' if self.own else self.owner or 'the kin'}"
        sid = m.get("sender_id")
        name = ""
        if sid is not None and str(sid) in self.labels:
            name = self.labels[str(sid)]
        if not name:
            name = str(m.get("speaker") or "").strip()
        if not name:
            name = str(m.get("sender_attribution") or "").strip().strip("[]")
        if not name:
            name = str(m.get("sender_name") or "").strip()
        name = name or self.person()
        if m.get("fronting"):
            name += f" ({m['fronting']} fronting)"
        return name


def _where(m):
    src = str(m.get("source") or "")
    if src.startswith("telegram:group:"):
        return "in a Telegram group"
    if src.startswith("room:"):
        return "in a room"
    if src.startswith("discord:") and m.get("dm") is not True:
        return "in a Discord channel"
    return ""


def _when(m):
    return str(m.get("ts") or "")[:16].replace("T", " ")


def _text(m):
    c = m.get("content")
    if isinstance(c, list):
        c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    return c if isinstance(c, str) else ""


def match_label(raw, labeller):
    """(label, text) for find_text, or None when the line isn't a message."""
    try:
        m = json.loads(raw)
    except Exception:
        return None
    if not isinstance(m, dict) or "role" not in m:
        return None
    text = _text(m)
    if not text and m.get("content") not in ("", None):
        return None
    bits = [labeller.who(m)]
    if _where(m):
        bits.append(_where(m))
    if _when(m):
        bits.append(_when(m))
    return ", ".join(bits), text


def _calls(m, whole=False):
    out = []
    for tc in m.get("tool_calls") or []:
        fn = (tc or {}).get("function") or {}
        name = fn.get("name") or "a tool"
        args = fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                pass
        if isinstance(args, dict):
            parts = []
            for k, v in args.items():
                s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
                parts.append(f"{k}={s}")
            args = ", ".join(parts)
        args = str(args or "")
        if not whole and len(args) > ARG_CHARS:
            args = args[:ARG_CHARS] + "…"
        out.append((name, args))
    return out


def _size(n):
    return f"{n / 1024:.0f} KB" if n >= 1024 else f"{n:,} characters"


def render_line(n, raw, labeller, *, whole=False, tool_name=""):
    """One line of the file, as it reads to a person."""
    raw = raw.rstrip("\r\n")
    try:
        m = json.loads(raw)
    except Exception:
        m = None
    if not isinstance(m, dict) or "role" not in m:
        shown = raw if whole or len(raw) <= ROW_CHARS else raw[:ROW_CHARS] + "…"
        return f"line {n} (not a message, as stored):\n{shown}"
    head = [labeller.who(m)]
    if m.get("role") == "tool" and tool_name:
        head[0] = f"a tool result (what {tool_name} gave back at the time)"
    if _where(m):
        head.append(_where(m))
    if _when(m):
        head.append(_when(m))
    out = [f"line {n} — " + ", ".join(head) + ":"]
    text = _text(m)
    cap = TOOL_CHARS if m.get("role") == "tool" else ROW_CHARS
    if text:
        if whole or len(text) <= cap:
            out.append(text)
        else:
            out.append(text[:cap] + "…")
            out.append(f"[cut: this line is {_size(len(text))} in all. Read "
                       f"it alone (start_line={n}, line_count=1) to see all "
                       f"of it.]")
    calls = _calls(m, whole)
    for name, args in calls:
        out.append(f"(called {name}" + (f": {args}" if args else "") + ")")
    for a in m.get("attachments") or []:
        out.append(f"(with a picture or file: {a})")
    if not text and not calls and not m.get("attachments"):
        out.append("(nothing written)")
    return "\n".join(out)


def render(lines, start, end, labeller, *, whole_single=False):
    """Lines start..end-1 (0-based) of the file, readable, each under its own
    1-based line number. Tool results are named after the call they answer
    when that call is in view (or just before it)."""
    pending = []
    for raw in lines[max(0, start - 30):start]:
        pending = _advance(pending, raw)
    blocks = []
    for i in range(start, end):
        raw = lines[i]
        tool_name = ""
        try:
            m = json.loads(raw)
        except Exception:
            m = None
        if isinstance(m, dict) and m.get("role") == "tool" and pending:
            tool_name = pending.pop(0)
        blocks.append(render_line(i + 1, raw, labeller, whole=whole_single,
                                  tool_name=tool_name))
        pending = _advance(pending, raw, m)
    return "\n\n".join(blocks)


def _advance(pending, raw, m=None):
    if m is None:
        try:
            m = json.loads(raw)
        except Exception:
            return pending
    if not isinstance(m, dict):
        return pending
    if m.get("role") == "assistant" and m.get("tool_calls"):
        return [name for name, _ in _calls(m)]
    if m.get("role") == "tool":
        return pending
    return []
