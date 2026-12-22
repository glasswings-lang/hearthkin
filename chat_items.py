# SPDX-License-Identifier: CC0-1.0
"""A conversation as a list of messages (22 Dec 2026).

The main window and rooms were one read-only text box: lines, not messages.
This turns stored rows into items, one a message, for message_list.MessageList
to show. No window code here, so all of it can be checked without one.

What each says, and in what order, follows Telegram as heard in Unigram: the
name only where more than one can be speaking, then the words, the "used" and
"recalled" lines, and the time last.
"""

import datetime
import json
import os


class Item:
    """One thing in the list. `kind`: "message", "tool" (one tool call), or
    "note" (a line from Hearthkin itself, like "[stopped]")."""

    def __init__(self, kind, body="", who="", mine=False, ts=None, row=None,
                 named=False, used=(), recalled=(), pictures=(), thinking="",
                 full=""):
        self.kind, self.body, self.who, self.mine = kind, body, who, mine
        self.ts, self.row, self.named = ts, row, named
        self.used, self.recalled = list(used), list(recalled)
        self.pictures, self.thinking = list(pictures), thinking
        self.full = full        # a tool call's whole answer
        self.part = 0           # which tool call of its row

    @property
    def key(self):
        return (id(self.row) if self.row is not None else id(self),
                self.kind, self.part)

    def when(self):
        if not isinstance(self.ts, datetime.datetime):
            return ""
        clock = self.ts.strftime("%H:%M")
        if self.ts.date() == datetime.date.today():
            return clock
        day = f"{self.ts.day} {self.ts.strftime('%b')}"
        if self.ts.year != datetime.date.today().year:
            day += f" {self.ts.year}"
        return f"{day}, {clock}"

    def words(self):
        """The message with its footers, whole: what opening it shows."""
        parts = [f"[picture: {p}]" for p in self.pictures]
        body = (self.full or self.body or "").strip()
        if body:
            parts.append(body)
        if self.used:
            parts.append("used: " + ", ".join(self.used))
        if self.recalled:
            parts.append("recalled: " + ", ".join(self.recalled))
        return "\n\n".join(parts)

    def label(self):
        """What the list says for it. Never shortened: a message is read
        whole, however long it is."""
        if self.kind == "note":
            return self.body.strip()
        if self.kind == "tool":
            return (f"{self.who}: " if self.named and self.who else "") \
                + self.body.strip()
        out = f"{self.who}.\n" if self.named and self.who else ""
        out += self.words()
        when = self.when()
        if when:
            out += f"\n{'Sent' if self.mine else 'Received'} at {when}"
        return out


def parse_ts(ts):
    if isinstance(ts, datetime.datetime):
        return ts
    try:
        return datetime.datetime.fromisoformat(ts) if ts else None
    except (TypeError, ValueError):
        return None


def tool_line(name, args, result):
    """(what the list says for one tool call, all of it). The list gives the
    start of a long answer, as Telegram does; opening it gives the rest."""
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {"": args}
    try:
        full_args = ", ".join(f"{k}={v!r}" for k, v in (args or {}).items())
    except AttributeError:
        full_args = str(args)
    result = result if isinstance(result, str) else str(result or "")
    result = result or "[empty result]"
    short_args = full_args[:200] + ("..." if len(full_args) > 200 else "")
    short = result[:500] + ("\n... [open it for the rest]"
                            if len(result) > 500 else "")
    return (f"tool: {name}({short_args})\n{short}",
            f"tool: {name}({full_args})\n\n{result}")


def recalled_names(used):
    """The files recall drew on, each once, in order."""
    out = []
    for u in used or []:
        rel = (u.get("relpath") if isinstance(u, dict) else u) or ""
        if rel and rel not in out:
            out.append(str(rel))
    return out


def build(rows, kin="", own_name="", room=False, show_tools=True,
          show_used=True, show_recalled=True):
    """Stored rows -> the items to show, oldest first."""
    items, used, taken = [], {}, set()
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    answers = {}
    for i, r in enumerate(rows):
        if r.get("role") == "tool":
            answers.setdefault(r.get("tool_call_id"), []).append((i, r))
    for i, r in enumerate(rows):
        role, ts = r.get("role"), parse_ts(r.get("ts"))
        text = r.get("content")
        text = text if isinstance(text, str) else ""
        if role == "user":
            who = str(r.get("speaker") or "").strip()
            if not who or who == own_name:
                who = "You"
            mine = who == "You"
            if mine:
                used.clear()
            pics = [os.path.basename(p) or p for p in (r.get("attachments")
                    if isinstance(r.get("attachments"), list) else [])
                    if isinstance(p, str) and p]
            items.append(Item("message", text, who, mine, ts, r,
                              named=not mine, pictures=pics))
        elif role == "assistant":
            who = str(r.get("speaker") or kin or "Model")
            calls = r.get("tool_calls") or []
            mine_used = used.setdefault(who, [])
            if text.strip() and not r.get("said_below"):
                last = not calls
                items.append(Item(
                    "message", text, who, False, ts, r,
                    named=bool(room or (kin and who != kin)),
                    used=mine_used if last and show_used else (),
                    recalled=(recalled_names(r.get("recalled"))
                              if last and show_recalled else ()),
                    thinking=str(r.get("thinking") or "")))
                if last:
                    used[who] = []
            for n, tc in enumerate(calls):
                fn = (tc.get("function") if isinstance(tc, dict) else None) or {}
                name = str(fn.get("name") or "?")
                if name not in mine_used:
                    mine_used.append(name)
                if not show_tools:
                    continue
                # Its answer: the first one after it with its id.
                # (Local models give every call an empty id.)
                got = None
                for j, a in answers.get(tc.get("id"), []):
                    if j > i and j not in taken:
                        taken.add(j)
                        got = a
                        break
                line, full = tool_line(name, fn.get("arguments"),
                                       (got or {}).get("content"))
                it = Item("tool", line, who, False, ts, r, named=room,
                          full=full)
                it.part = n
                items.append(it)
    return items


def with_notes(items, notes):
    """`items` with Hearthkin's own lines put back where they happened."""
    out = list(items)
    for note in notes:
        at = len(out)
        if note.ts is not None:
            while at > 0 and out[at - 1].ts is not None \
                    and out[at - 1].ts > note.ts:
                at -= 1
        out.insert(at, note)
    return out
