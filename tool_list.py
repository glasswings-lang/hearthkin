# SPDX-License-Identifier: CC0-1.0
"""Every tool a kin can have, and everything Hearthkin knows about each: one row.

The person, 29 Dec 2026: "don't forget to make that tool show up everywhere tools
*do*, IDK why *that* isn't a unified list so it *can't* drift."

It had been one list for the part that shows (tools._REGISTRY, which every
surface reads). What drifted was what's known ABOUT a tool, typed out by hand in
eight places: who had it under the old levels, whether it works on a wake-up,
whether it needs a model that can see, which are given by the moment and not by
the Tools tab. Miss one and the tool was quietly missing somewhere. (That's how
the park game went unseen on Telegram for an evening.) They're all worked out from
this now. A tool with no row can't be registered, and tests/test_tool_list.py
fails for a file in tools/ that has none.

ADDING A TOOL
  1. tools/<name>.py, with one function called <name>.
  2. A row here.
  3. One import line in tools/__init__.py. (PyInstaller has to see it.)
  4. A line about it in docs/kin_manual.md and docs/user-guide.html. The checks
     say so if you forget.

No imports of Hearthkin's own in here, so anything may import it.
"""

from collections import namedtuple

Tool = namedtuple("Tool", "level vision moment wake tending memory repeats did "
                          "did_bare")


def _t(level, *, vision=False, moment=False, wake=True, tending=False,
       memory=False, repeats=False, did="", did_bare=""):
    """level: the least of the old levels (read, write, full) that had it, or
        "ticked" for one nobody has on Telegram or Discord unless it's ticked for
        them by name. Only access saved before 17 Dec 2026 is read by it.
    vision: only for a model that can see pictures.
    moment: given by the moment (a heartbeat, a wake-up, its person talking to
        it), not by the kin's own tool list.
    wake: works with nobody there. False needs the open window, or the room.
    tending: the two that tend memory notes.
    memory: having it makes the memory part of the base prompt worth sending.
    repeats: the same call twice at once can mean two real things.
    did: what a kin is told it did on a heartbeat, "you ..."; {path}, {text},
        {query} and {url} are what it gave the tool. did_bare when it gave no
        path. Nothing: "you used <tool>"."""
    return Tool(level, vision, moment, wake, tending, memory, repeats, did,
                did_bare or did)


TOOLS = {
    "memory_search": _t("read", memory=True,
                        did='you searched your memory for "{query}"'),
    "read_file": _t("read", memory=True, did="you read {path}",
                    did_bare="you read a file"),
    "list_directory": _t("read", did="you looked through {path}",
                         did_bare="you looked through a folder"),
    "find_text": _t("read", did='you searched {path} for "{text}"',
                    did_bare='you searched for "{text}"'),
    "write_file": _t("write", memory=True, did="you wrote {path}",
                     did_bare="you wrote a file"),
    "edit_file": _t("write", memory=True, did="you edited {path}",
                    did_bare="you edited a file"),
    "move_file": _t("write"),
    # In write, not read: it adds to files in the kin's folder, and memory.md
    # rides every turn, so whoever can lead a kin to it can reach what the kin
    # carries from then on.
    "note": _t("write", memory=True),
    "fetch_url": _t("read", did="you read a web page ({url})"),
    "web_search": _t("read", did='you searched the web for "{query}"'),
    "exec": _t("full"),
    # What's running is held by the open window; a wake-up on its own can't see it.
    "list_processes": _t("read", wake=False),
    "kill_process": _t("full", wake=False),
    "context_status": _t("read"),
    "recent_thinking": _t("read"),
    # A person on Telegram also has their own webcam setting (ask, auto, deny).
    "use_webcam": _t("write", vision=True, wake=False, repeats=True),
    "read_staging": _t("read", tending=True, memory=True,
                       did="you read your staging notes"),
    "archive_staging": _t("write", tending=True, memory=True),
    # The park: it saves the kin's own game, and can't touch anybody's files.
    "tff": _t("write", repeats=True),
    "reach_out": _t("ticked", moment=True),
    "message_kin": _t("ticked", moment=True),
    # These three read files, by read_file's own rules, and change nothing.
    "analyze_sound": _t("read"),
    "listen": _t("read", did="you listened to {path}",
                 did_bare="you listened to something"),
    "look": _t("read", did="you looked at {path}",
               did_bare="you looked at a picture"),
    # Full, though they run no commands: on Telegram or Discord a stranger in a
    # group could otherwise talk a kin onto an expensive model, or into waking
    # up every hour. The kin on its own, and its person, aren't held by this.
    "switch_my_model": _t("full"),
    "set_wakeup": _t("full", did="you set yourself a wake-up"),
    "stop_wakeup": _t("full", did="you stopped one of your wake-ups"),
    "my_wakeups": _t("full", did="you looked at your wake-ups"),
}

LEVELS = ("read", "write", "full")


def having(what):
    """The tools with a mark: having("vision"), having("memory")..."""
    return frozenset(n for n, t in TOOLS.items() if getattr(t, what))


def up_to(level):
    """The tools an old level allowed, everything under it included."""
    ok = LEVELS[:LEVELS.index(level) + 1]
    return frozenset(n for n, t in TOOLS.items() if t.level in ok)


NOT_ON_WAKE_UPS = frozenset(TOOLS) - having("wake")
TICKED_ONLY = frozenset(n for n, t in TOOLS.items() if t.level == "ticked")


class _Blank(dict):
    def __missing__(self, key):
        return "something"


def what_it_did(name, args, path=""):
    """"you read chapter-3.md", for a heartbeat's own record. "" for the ones
    given by the moment, which are told another way."""
    t = TOOLS.get(name)
    if t is None:
        return f"you used {name}"
    if t.moment:
        return ""
    words = t.did if path and path != "." else t.did_bare
    return (words.format_map(_Blank(args or {}, path=path)) if words
            else f"you used {name}")
