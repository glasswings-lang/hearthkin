# SPDX-License-Identifier: CC0-1.0

"""Cron subprocess entry point. Invoked by Windows Task Scheduler
(or a manual CLI run) to fire a scheduled wake-up for a single kin.

Lives outside `hearthkin.pyw` so it can start fast — no wxPython
import, no GUI, no main-frame construction. The whole life of this
process is: parse args, check the lock, either drop a request file
(if Hearthkin is up) or run the LLM call ourselves (if it's not),
write journal + Telegram on isolated runs, exit.

Usage:
    python hearthkin_cron.py --kin <kin> --entry-index 0
    python hearthkin_cron.py --kin <kin> --entry-index 0 --run-now

`--entry-index` selects which entry in the kin's `cron_entries` config
list to fire. Task Scheduler entries are created with a fixed index
per-row when the user configures cron in Settings.

`--run-now` bypasses the `cron_entries[index].enabled` check so you
can test even when the toggle is off. Used by the Settings dialog's "Test
wake-up now" button and by manual debugging."""

import argparse
import datetime
import json
import re
import sys
import threading
import time
import traceback
from pathlib import Path


def _add_repo_to_path():
    # When Task Scheduler invokes us, cwd is the system32 default. Make
    # sure the repo dir (where this file lives) is on sys.path so
    # relative imports of kin_persistence/llm_backend/cron_helpers work.
    here = Path(__file__).resolve().parent
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))


_add_repo_to_path()

import llm_backend
import cron_helpers
import turn_steering
from hearthkin_paths import logs_dir
import tools as kin_tools
from chat_helpers import extract_inline_thinking
from kin_persistence import (
    CONFIG_FILE,
    LOGS_DIR,
    tool_result_cap_of,
    agent_dir,
    append_agent_conversation_turn,
    build_system_prompt,
    load_agent_config,
    load_agent_conversation,
    load_json,
    load_kin_tools,
    load_memory,
    load_memory_for_prompt,
    load_soul,
    resolve_kin_ollama_host,
)


# Tools we refuse to expose to the cron subprocess. The cron path runs
# unattended, possibly while the operator is asleep — tools that need
# UI approval, that hold open processes, or that capture the user's
# webcam can't safely fire from here.
#
# - exec: allowed since 12 Nov 2026, under its own rule; see
#   _wrap_cron_exec below.
# - kill_process / list_processes: the process tracking set is held on
#   the running frame; a cron subprocess has no access to it.
# - use_webcam: captures from the user's webcam. Not appropriate
#   unattended.
#
# Everything else (read_file, write_file, edit_file, note, read_staging,
# archive_staging, memory_search, context_status, fetch_url, web_search,
# recent_thinking) is safe-for-cron and is exactly the set the kin's
# nightly tending prompt expects to use.
_CRON_TOOL_DENYLIST = frozenset({
    "kill_process", "list_processes", "use_webcam",
})

# exec on a wake-up (12 Nov 2026, at the operator's asking: "doing stuff on
# wake-ups is the entire point of wake-ups"). It used to be taken away here
# while the SAME wake-up, delivered into the open desktop chat, kept it. Now a
# wake-up gets it either way, under the desktop's own rule, minus the parts
# that need someone there:
#   - never-run list: refused (nobody is watching to catch it);
#   - a command the operator remembered for this kin: runs;
#   - kin trust "full" or "trusted": runs;
#   - otherwise: not run, and the kin is told nobody was there to ask, so it
#     doesn't report a refusal that never happened;
#   - background=True: refused, because this process ends with the wake-up
#     and nothing could track or stop what it started.
_CRON_EXEC_NOT_ASKED = (
    "[NOT RUN — this is a {occasion} and this kin's commands need "
    "approval, but nobody was there to ask. Nobody refused it. Mention the "
    "command next time you talk to them if it still matters.]"
)
_CRON_EXEC_NO_BACKGROUND = (
    "[NOT RUN — background commands can't run on a {occasion}: "
    "nothing would be left to watch or stop them. Run it without "
    "background (up to 10 minutes) instead.]"
)


def _wrap_cron_exec(kin, raw_exec, occasion="scheduled wake-up"):
    from tools._exec_denylist import match_denylist
    from tools._exec_state import is_in_allowlist

    def _wrapped(args):
        args = args if isinstance(args, dict) else {}
        command = args.get("command") or ""
        if not command:
            return ("exec: no command provided — nothing to run. Pass the "
                    "shell command in the `command` argument.")
        hit = match_denylist(command)
        if hit:
            _stopped(kin, command, "it matches the list of commands that "
                                   "never run on their own")
            return f"[denied by denylist: {hit}] If you need it, tell your person what it was for; this was noted in the logbook."
        if args.get("background"):
            _stopped(kin, command, f"a background command can't run on a "
                                   f"{occasion}")
            return _CRON_EXEC_NO_BACKGROUND.format(occasion=occasion)
        if is_in_allowlist(kin, command):
            return raw_exec(args)
        try:
            trust = (load_agent_config(kin) or {}).get("tool_trust")
        except Exception:
            trust = None
        if trust in ("full", "trusted"):
            return raw_exec(args)
        _stopped(kin, command, f"it needed your yes, and it was a {occasion} "
                               f"with nobody there to ask")
        return _CRON_EXEC_NOT_ASKED.format(occasion=occasion)

    return _wrapped


def _stopped(kin, command, why):
    try:
        import logbook
        logbook.command_stopped(kin, command, why)
    except Exception:
        pass


# --- Stop and limit for every model call in a wake-up (12 Nov 2026) ---
#
# A wake-up running on its own used to have no stop at all, and no limit on
# tool calls. Every model call here goes through these two wrappers:
#   - before a call, and before each tool call inside one, a stop asked for
#     from the app (Ctrl+Shift+X) ends the wake-up (cron_helpers'
#     wakeup_stop_requested). The half-finished reply is not delivered.
#   - the kin's "Most tool calls in one reply" setting applies, as it does on
#     Telegram and Discord (operator's decision: wake-ups get the kin's limit).

class WakeStopped(BaseException):
    """The operator asked for this wake-up to stop. A BaseException, like
    KeyboardInterrupt, on purpose: the wake-up code has broad `except
    Exception` handlers that log a failure and carry on to deliver, and a
    stop must go straight past them to main()."""


_WAKE_STARTED = None        # set in main(); None = never stop (tests, imports)
_WAKE_TOOL_CAP = None       # the kin's limit, set once the config is loaded


# The same two, per thread, for wake-ups the desktop app runs on worker
# threads (several kins at once). Those never went through main(), so they
# had no tool-call limit and Ctrl+Shift+X couldn't stop them (audit, 20 Nov
# 2026). Set by in_app_wake_limits.
_WAKE_LOCAL = threading.local()


def _wake_started():
    return getattr(_WAKE_LOCAL, "started", None) or _WAKE_STARTED


def _wake_tool_cap(kin=None):
    """The most tool calls this run may make (0 = no limit): what the wake-up
    was started with, else the kin's own setting, so a heartbeat or a
    compaction started from the open app is held to it too (22 Dec 2026)."""
    cap = getattr(_WAKE_LOCAL, "cap", None)
    if cap is None:
        cap = _WAKE_TOOL_CAP
    if cap is None and kin:
        try:
            cap = max(0, int((load_agent_config(kin) or {}).get(
                "remote_max_tool_calls", 15)))
        except (TypeError, ValueError):
            cap = 15
    return cap or 0


class in_app_wake_limits:
    """Context manager: give a wake-up run on this thread the limit and the
    stop a subprocess wake-up gets from main()."""

    def __init__(self, cfg):
        try:
            self.cap = max(0, int((cfg or {}).get("remote_max_tool_calls", 15)))
        except (TypeError, ValueError):
            self.cap = 15

    def __enter__(self):
        import time as _time
        _WAKE_LOCAL.started = _time.time()
        _WAKE_LOCAL.cap = self.cap
        return self

    def __exit__(self, *exc):
        _WAKE_LOCAL.started = None
        _WAKE_LOCAL.cap = None
        return False


def _cron_should_stop():
    started = _wake_started()
    if started is None:
        return False
    return cron_helpers.wakeup_stop_requested(started)


# Per-thread: the desktop app runs isolated wake-ups on worker threads, so two
# kins' wake-ups can be in flight at once and must not post into each other's
# chats. Set by _wake_tool_lines; read by _cron_tool_loop.
_WAKE_LINES = threading.local()


def _cron_tool_loop(*args, **kwargs):
    if _cron_should_stop():
        raise WakeStopped()
    kwargs.setdefault("should_stop", _cron_should_stop)
    sink = getattr(_WAKE_LINES, "sink", None)
    if sink is not None:
        prior = kwargs.get("on_tool_call")

        def _both(name, args_, result, is_error):
            if prior is not None:
                try:
                    prior(name, args_, result, is_error)
                except Exception:
                    pass
            sink(name, args_, result, is_error)
        kwargs["on_tool_call"] = _both
    _cap = _wake_tool_cap(kwargs.get("kin_name"))
    if _cap:
        kwargs.setdefault("max_tool_calls", _cap)
    result = llm_backend.run_tool_loop(*args, **kwargs)
    if getattr(result, "stopped", False) and _cron_should_stop():
        raise WakeStopped()
    return result


def _cron_chat(*args, **kwargs):
    if _cron_should_stop():
        raise WakeStopped()
    return llm_backend.chat(*args, **kwargs)


def entry_model(entry):
    """The model a cron entry names for itself ("model"), or "" for the
    kin's own. Added 15 Nov 2026: a kin's chat model looped on tool calls
    at its wake-ups, and its person wanted wake-ups handed to another model
    while chat stays where it is."""
    if not isinstance(entry, dict):
        return ""
    m = entry.get("model")
    return m.strip() if isinstance(m, str) else ""


def cfg_for_entry(cfg, entry):
    """The kin's config as this wake-up should see it: its own model in
    place of the kin's when the entry names one, and how much recent
    conversation it brings. A copy; never changes cfg."""
    m = entry_model(entry)
    out = dict(cfg, model=m) if m else cfg
    h = entry_history_tokens(entry)
    if h:
        out = dict(out, _wake_history_tokens=h)
    return out


def entry_history_tokens(entry):
    """How much recent conversation this wake-up brings, in tokens; 0 means
    all of it that fits, which is how wake-ups have always worked.

    A pickable size (6 Dec 2026). Heartbeats already had one, kept in the
    kin's file where nobody could see it; wake-ups had none. The person:
    "that's a little bit weird that it's different in that way, and I didn't
    know until just now."""
    try:
        return max(0, int((entry or {}).get("history_tokens", 0) or 0))
    except (TypeError, ValueError, AttributeError):
        return 0


def wake_confine(cfg, heartbeat=False):
    """True when a wake-up's or heartbeat's file tools stay inside the kin's
    own folder (23 Nov 2026). Nobody is there to watch either one, and a
    wake-up can carry fetch_url beside the file tools, so a page read on the
    web could steer a kin into reading any file on the computer and sending
    it out (a friend's review, "priority one"). Each has its own box, side by
    side in Tool settings ("Let file tools on wake-ups / on heartbeats reach
    outside the kin folder"), off by default; NOT Telegram's box, since the
    person uses direct paths in chat but a kin "shouldn't be reaching on its
    own". The kin inbox stays reachable (tools/_io.py).
    Fenced, the value is tools/_io.UNATTENDED (truthy, like True), so the
    places the person opened only while talking stay shut (12 Dec 2026)."""
    key = "heartbeat_unconfined_files" if heartbeat else "wakeup_unconfined_files"
    if bool((cfg or {}).get(key)):
        return False
    from tools._io import UNATTENDED
    return UNATTENDED


def _load_cron_tools(kin, model=None):
    """Load the kin's enabled tools, filter out the unsafe-for-cron set,
    and build (schemas, executor) ready for run_tool_loop. Returns
    (schemas, executor, enabled_names_after_filter) so the caller can
    decide whether to run the tool loop or fall through to plain chat()
    when no safe tools remain.

    Returns ([], {}, []) when the kin has no tools enabled or every
    enabled tool is on the cron denylist."""
    try:
        enabled = load_kin_tools(kin) or []
    except Exception:
        enabled = []
    cfg = load_agent_config(kin) or {}
    # Tools this kin keeps in chat but not at wake-ups ("cron_tools_off").
    # On 14 Nov 2026 a kin's tending wake-ups spent their calls on dozens of
    # exec searches of its own log, which tending never needs, while exec
    # stayed wanted in chat. Unknown names are ignored.
    off = cfg.get("cron_tools_off") or []
    off = set(off) if isinstance(off, (list, tuple)) else set()
    safe_names = [n for n in enabled if n not in _CRON_TOOL_DENYLIST and n not in off]
    if not safe_names:
        return [], {}, []
    chat_model = (model or cfg.get("model") or "").strip()
    try:
        schemas, executor = kin_tools.load_tools(
            safe_names,
            context={"agent_name": kin,
                     "confine_paths": wake_confine(cfg)},
            model=chat_model,
            cron_turn=True,  # a scheduled tend always gets its staging tools
            # The leave-out list also reaches reach_out and message_kin,
            # which the wake-up grants itself (23 Nov 2026).
            exclude=off,
        )
    except Exception as e:
        cron_helpers.log_cron_error(
            kin, "load_cron_tools",
            f"failed to build cron tool environment: {e}",
        )
        return [], {}, []
    if "exec" in executor:
        executor = dict(executor)
        executor["exec"] = _wrap_cron_exec(kin, executor["exec"])
    return schemas, executor, safe_names


def _log_empty_cron_reply(kin, surface, model, raw_content):
    """Always-on diagnostic for empty cron replies. Parallel to
    Hearthkin._log_empty_reply on the desktop and TelegramBot's on the
    Telegram surfaces. Without this, a cron wake-up that returns empty
    content gets persisted as "[no reply produced]" with no log entry —
    the operator has no way to tell whether the model returned nothing
    or something else broke. Especially important for the nightly
    tending cron, where a silent failure means a day's staging notes
    go untended."""
    try:
        path = LOGS_DIR / "empty_replies.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().isoformat(timespec="seconds")
        with open(path, "a", encoding="utf-8") as f:
            f.write(
                f"{ts} [{kin}] surface={surface} model={model} "
                f"raw={raw_content!r}\n"
            )
    except Exception:
        pass


def _parse_args(argv):
    p = argparse.ArgumentParser(
        prog="hearthkin_cron",
        description="Fire a scheduled wake-up for a single kin.",
    )
    p.add_argument("--kin", required=True, help="Kin name (folder under ~/.hearthkin/kin/).")
    p.add_argument(
        "--entry-index",
        type=int,
        default=0,
        help="Which entry in the kin's cron_entries list to fire. Defaults to 0.",
    )
    p.add_argument(
        "--run-now",
        action="store_true",
        help="Bypass the cron_entries[index].enabled check. Used by the Test Now button.",
    )
    p.add_argument(
        "--time-label",
        default=None,
        help="The scheduled HH:MM this fire is for (journal label). A multi-time "
             "entry has no single `time` field, so the scheduler passes the "
             "specific fire-time here. Optional; falls back to the entry's time "
             "or the wall clock.",
    )
    return p.parse_args(argv)


def _resolve_entry(cfg, index):
    """Return the (entry_dict, time_label, prompt) tuple for the given
    index in cfg["cron_entries"], or (None, None, None) if out of range
    or malformed."""
    entries = cfg.get("cron_entries") or []
    if not isinstance(entries, list):
        return None, None, None
    if index < 0 or index >= len(entries):
        return None, None, None
    entry = entries[index]
    if not isinstance(entry, dict):
        return None, None, None
    time_label = str(entry.get("time", "") or "").strip()
    prompt = str(entry.get("prompt", "") or "").strip()
    return entry, time_label, prompt


def own_history_path(kin, entry, index):
    """Where a scheduled job with its OWN history keeps it, or None.

    By default a wake-up reads the kin's whole conversation and is saved back
    into it, which is how self-directed wake-ups keep continuity. For some
    jobs that is exactly wrong. A fiction-writing job carried the person's
    real life into its fiction (it is handed all of it), and its prompts and
    entries landed in the chat history as turns in the person's slot -- a
    third of one kin's recent history, which it then could not tell apart
    from the person.

    `own_history` on the entry opts a job out of both directions: it reads
    only its own history and writes only to it. A string names the file
    (`"story-journal"` -> cron_history/story-journal.jsonl); `true`
    names it after the entry's position.
    """
    if not isinstance(entry, dict):
        return None
    val = entry.get("own_history")
    if not val:
        return None
    if not (isinstance(val, str) and val.strip()):
        # `true` -- use the name the job dialog keeps for it, if any.
        val = entry.get("own_history_name")
    if isinstance(val, str) and val.strip():
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", val.strip()).strip("-.") or None
    else:
        name = None
    name = name or f"entry-{int(index)}"
    try:
        from hearthkin_paths import kin_dir as _kin_dir
        return Path(_kin_dir(kin)) / "cron_history" / f"{name}.jsonl"
    except Exception:
        return None


def _load_own_history(path):
    """Read a job's own history file; [] when it doesn't exist yet."""
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    m = json.loads(line)
                except Exception:
                    continue
                if isinstance(m, dict):
                    out.append(m)
    except FileNotFoundError:
        pass
    except Exception:
        pass
    return out


def _append_own_history(path, msg):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(msg, ensure_ascii=False) + "\n")


def _est_tokens(text):
    """Rough token count, shared with the rest of the app. Falls back to a
    character heuristic rather than raising -- a sizing helper must never be
    the reason a wake-up fails."""
    try:
        from chat_helpers import estimate_tokens
        return estimate_tokens(text or "")
    except Exception:
        return max(1, len(text or "") // 4)


def _build_messages(kin, user_turn_text, enabled_tools=None, history_tokens=0,
                    history_path=None):
    """`history_path`: a job with its own history (see own_history_path)
    reads that file as its middle instead of the kin's conversation.

    Build the message list for the cron call: soul + memory as the
    system prompt, the kin's conversation history as the middle,
    `user_turn_text` as a final user turn. Filters tool-role turns out
    of history (cron doesn't run tools; passing them through can
    confuse providers that expect tool messages to be paired with
    active tool contexts).

    `enabled_tools` is the cron-safe tool set for this wake-up (from
    _load_cron_tools); it gates the base prompt's tool/memory
    scaffolding so a tool-less wake-up doesn't carry tending
    instructions it can't act on. Pass None to keep the whole base
    prompt (legacy / unknown).

    `user_turn_text` is the already-framed wake-up prompt. The caller
    runs the framing once (via cron_helpers.frame_wake_up_prompt) and
    passes the same string both here and to the persistence layer, so
    the model context, conversation.jsonl, and any kin re-reading her
    own history later all see consistent text.

    `history_tokens` caps the SIZE of the recent tail that comes along; 0
    means all of it, which is what a scheduled wake-up wants. A HEARTBEAT
    does not.
    A heartbeat asks one question -- do you feel like saying something? --
    and the honest answer is usually no, yet it was carrying the kin's
    entire conversation to ask it: measured at 22,000 tokens, roughly 280
    seconds of prefill, for a call that most often produces nothing. At 28%
    of all model calls on this install that was the single largest consumer
    of a machine somebody was waiting on.

    A heartbeat needs to know who it is and what has just been happening,
    not everything that ever happened. Capping the tail also makes the
    prompt small and stable, which is exactly the shape that stays warm in
    a context slot between heartbeats -- a huge prompt that changes every
    time can never be reused.

    Budgeted by tokens rather than turn count deliberately. Turn count is a
    proxy that fails exactly where it matters: a kin being fed long passages
    has turns of 1,200+ tokens, so a twelve-turn cap was still 20,000 of
    them."""
    soul = (load_soul(kin) or "").strip()
    # for_prompt: this subprocess is where a kin's nightly tending writes its
    # depth logs, and nothing here ever rebuilt the index that points at them.
    memory = load_memory_for_prompt(kin) or ""
    sys_content = build_system_prompt(soul, memory, enabled_tools=enabled_tools,
                                      kin_name=kin)
    # Name the tools this wake-up may actually call. Every conversational
    # surface does this and cron never did, which had it exactly backwards:
    # a scheduled tend is the LEAST supervised turn this app takes, so it got
    # the least steering, and a kin that narrates using a tool instead of
    # calling one is only found out in the morning when the note it described
    # writing turns out not to exist.
    # ...but not at a model that has been probed and does not call tools.
    # Measured 2026-08-22: three models, nine conditions, and this text moved
    # nothing in any of them -- the ones that call tools call them without it,
    # and the one that doesn't isn't rescued by it. Repeating an instruction a
    # model cannot follow is not steering, it is noise in the most expensive
    # position in the prompt, and such a model is routed to the text path
    # instead (see toolless_memory.use_text_memory_path).
    #
    # The authoring-bridge hint below deliberately STAYS: that one teaches the
    # fenced-block write, which is the road this model is now being sent down.
    _on_text_path = False
    if enabled_tools:
        try:
            import toolless_memory
            from kin_persistence import load_agent_config
            _on_text_path = toolless_memory.use_text_memory_path(
                enabled_tools, (load_agent_config(kin).get("model") or "").strip())
        except Exception:
            _on_text_path = False
    # What to teach comes from the one place every surface asks (block_hints,
    # 22 Nov 2026). A kin with no tools used to be taught nothing here unless
    # staging happened to be pending. On the text path the tool list is left
    # out (above) but the file-saving block is still taught, since that's the
    # road such a model is sent down.
    try:
        import block_hints
        if enabled_tools and not _on_text_path:
            sys_content = (sys_content or "") + block_hints.for_turn(
                kin, "wake_up", list(enabled_tools))
        else:
            sys_content = (sys_content or "") + block_hints.for_turn(
                kin, "wake_up", [])
            if enabled_tools and ({"write_file", "edit_file"}
                                  & set(enabled_tools)):
                from kin_persistence import load_app_prompt
                sys_content += load_app_prompt("authoring_bridge_hint", kin)
    except Exception:
        pass
    if history_path:
        convo = _load_own_history(history_path)
    else:
        convo = load_agent_conversation(kin) or []
        # A wake-up is the private side: its own rows, the desktop's, shared
        # DMs', and only the groups and channels switched on for it, marked
        # with where they were said. It used to get every row, groups
        # included, whatever they were set to (chat_helpers.visible_rows,
        # 20 Nov 2026).
        try:
            from chat_helpers import PRIVATE, visible_rows
            from kin_persistence import load_agent_config
            convo = visible_rows(convo, PRIVATE, load_agent_config(kin) or {})
        except Exception:
            pass
    # A compacted conversation is sent from its latest note onward, as on
    # every other surface (20 Nov 2026: wake-ups ignored compaction and sent
    # the whole window). The note itself comes along, as the kin's own.
    from chat_helpers import view_after_compaction
    _was_compacted = any(isinstance(m, dict) and m.get("compact")
                         for m in convo)
    convo = view_after_compaction(convo)
    if _was_compacted and convo and isinstance(convo[0], dict):
        # view_after_compaction hands the note back as a plain system row;
        # tag it so it is sent (below) and kept by the size budget.
        convo[0] = dict(convo[0], compact=True)
    # A job that keeps its own history never sees the kin's main
    # conversation, or its compaction note, so it starts from the kin's last
    # compaction note instead (24 Nov 2026, from an outside review: start
    # every new context oriented). Sent like a compaction note, at the front.
    # How the kin is (now.md) already rides in its system prompt since
    # 1 Dec 2026, so it isn't added here again.
    if history_path:
        try:
            from kin_persistence import (load_kin_own_file, COMPACT_NOTE_FILE,
                                         migrate_now_md)
            migrate_now_md(kin)
            _last = (load_kin_own_file(kin, COMPACT_NOTE_FILE) or "").strip()
        except Exception:
            _last = ""
        if _last:
            convo = [{"role": "system", "compact": True, "content":
                      "[hearthkin: this job keeps its own history, so you "
                      "don't see your main conversation here. This is your "
                      "last compaction note from it:]\n\n" + _last}
                     ] + list(convo)
    if history_tokens and history_tokens > 0:
        # Budget by SIZE, not turn count. Counting turns sounds equivalent and
        # is not: a kin being fed long passages has turns of 1,200+ tokens, so
        # "the last twelve" was still 20,000 of them -- capping the number
        # while leaving the cost unbounded. Walk backwards until the budget is
        # spent, so the ceiling holds whoever the kin is and whatever they have
        # been talking about.
        readable = [m for m in convo
                    if isinstance(m, dict)
                    and (m.get("role") in ("user", "assistant")
                         or m.get("compact"))
                    and isinstance(m.get("content"), str)]
        kept, spent = [], 0
        for m in reversed(readable):
            cost = _est_tokens(m["content"])
            # Always keep at least one turn, even if it alone blows the
            # budget: a heartbeat with no idea what just happened is worse
            # than a slightly expensive one.
            if kept and spent + cost > history_tokens:
                break
            kept.append(m)
            spent += cost
        # The compaction note is the oldest row, so the walk used to drop it
        # first; it's what stands in for everything before it.
        from chat_helpers import keep_compaction_note
        convo = keep_compaction_note(readable, list(reversed(kept)))

    messages = []
    if sys_content:
        messages.append({"role": "system", "content": sys_content})
    try:
        from kin_persistence import load_agent_config as _lac_names
        _kin_cfg = _lac_names(kin) or {}
    except Exception:
        _kin_cfg = {}
    for m in convo:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        content = m.get("content")
        if not isinstance(content, str):
            continue
        if m.get("compact"):
            # The compaction note: a harness row ("[hearthkin: ... compacted
            # here ...]" then the kin's own note). Sent as a turn, not as a
            # system message -- providers hoist system messages to the front.
            messages.append({"role": "user", "content": content})
            continue
        if role not in ("user", "assistant"):
            continue
        if role == "user":
            # "[time] [Name] words", as on every surface: a wake-up used to
            # get people's words with no name and no time, so a group
            # message read as the kin's own person's (audit, 20 Nov 2026).
            from chat_helpers import person_row_text
            content = person_row_text(m, _kin_cfg)[0]
        messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_turn_text})
    return messages


def _maybe_post_telegram(kin, cfg, text):
    """Post `text` to every Telegram user who has 'Mirror desktop
    messages to my Telegram chat' enabled for this kin. Cron wake-ups
    are structurally desktop activity (kin acting on its own), so the
    mirror-to-telegram opt-in is the right gate for who receives them
    — same rule the active-kin chat path uses via
    Hearthkin._maybe_mirror_to_telegram, so all three cron delivery
    paths (subprocess-only, isolated-worker, active-kin) reach the
    same recipients regardless of which path fires.

    Prior shape posted to "first numeric entry in allow_from", which
    diverged from the active-kin path's mirror-to-telegram check. If
    you had cron + share-desktop on but mirror-to-telegram off, the
    cron reply landed on Telegram via paths 1/3 but vanished into
    desktop chat via path 2 — inconsistent and confusing. Now: same
    recipient rule everywhere.

    No-ops cleanly when Telegram is off, the bot token is missing, or
    no user has mirror-to-telegram enabled. Failures get logged to
    telegram_failures.log so the user can tell why a cron post didn't
    land. The reply is still journaled locally regardless — Telegram
    is best-effort delivery for cron."""
    # Discord's half of the same mirror box (12 Nov 2026): everyone with
    # "Mirror desktop messages" on in their Discord window gets it too.
    try:
        import discord_mirror
        discord_mirror.mirror(cfg, kin, [text], timeout=20)
    except Exception:
        pass
    tg = cfg.get("telegram") or {}
    if not isinstance(tg, dict):
        return
    if not tg.get("enabled"):
        return
    # Config key is "bot_token" everywhere else (telegram_bot.py,
    # dialogs.py, hearthkin.pyw _maybe_mirror_to_telegram). This
    # function read "token" since it was added — a one-char typo
    # that meant `tg.get("token")` always returned "" and the early
    # return at the next line silently no-op'd every cron post.
    # That's why path-1 and path-3 cron deliveries to Telegram
    # never landed; path-2 worked because Hearthkin's mirror helper
    # used the correct key. Fixed now.
    token = (tg.get("bot_token") or "").strip()
    if not token:
        return
    mirror_map = tg.get("user_mirror_to_telegram") or {}
    if not isinstance(mirror_map, dict):
        return
    targets = [str(uid) for uid, on in mirror_map.items() if on]
    if not targets:
        return
    try:
        from telegram_bot import telegram_api_call
    except Exception:
        return
    for target in targets:
        try:
            # Chunk if needed — Telegram's per-message text cap is
            # 4096 chars. Round down to 4000 to leave headroom for
            # any protocol overhead the SDK might add.
            for chunk_start in range(0, len(text), 4000):
                chunk = text[chunk_start: chunk_start + 4000]
                telegram_api_call(
                    token,
                    "sendMessage",
                    {"chat_id": target, "text": chunk},
                    timeout=20,
                )
        except Exception as e:
            # Was silently swallowed in the older shape. Log so a
            # missing cron post is debuggable. The reply is still in
            # the journal and conversation.jsonl regardless.
            try:
                from kin_persistence import append_failure_log
                append_failure_log(
                    "telegram_failures.log",
                    kin,
                    f"cron wake-up Telegram post chat_id={target}",
                    e,
                )
            except Exception:
                pass


def _deliver_to_destinations(kin, cfg, text, destinations):
    """Send a cron reply to the destinations the operator set on the cron
    entry — the 'where does this go' addressing. Each item is a dict
    ``{"surface": <a reach_places surface> | "desktop", "id": <id>}``:
    Telegram people and groups, and since 12 Nov 2026 Discord people and
    channels, all sent through reach_places.deliver. `desktop` sends nothing
    outward: the reply is already recorded in the kin's conversation.jsonl +
    journal, which IS the desktop record. A place whose app is off or has no
    token is skipped cleanly. This is the addressed counterpart to
    _maybe_post_telegram's legacy mirror-to-DM behavior."""
    import reach_places
    for d in (destinations or []):
        if not isinstance(d, dict):
            continue
        surface = d.get("surface")
        if not surface or surface == "desktop":
            continue    # conversation.jsonl covers it
        # Only a place the person's own settings name (9 Dec 2026): a kin
        # may change its wake-ups, and a wake-up's destinations with them,
        # but not post where its person never opened. reach_places.
        # place_rows reads the Telegram and Discord sections, which are the
        # person's (person_only.py).
        pid = str(d.get("id", "")).strip()
        known = {(r["surface"], str(r["id"])) for r in reach_places.place_rows(cfg)}
        if (surface, pid) not in known:
            try:
                import logbook
                where = {"telegram_dm": "a Telegram person",
                         "telegram_group": "a Telegram group",
                         "discord_dm": "a Discord person",
                         "discord_channel": "a Discord channel"}.get(
                             surface, surface)
                logbook.record(
                    f"A wake-up of {kin}'s tried to post to {where} ({pid}), "
                    f"which isn't one of the places in its settings, so "
                    f"nothing was sent there.")
            except Exception:
                pass
            continue
        reach_places.deliver(kin, cfg, surface, pid, text)


def _is_person_place(surface):
    """A person's own DM, as opposed to a group or channel."""
    return surface in ("telegram_dm", "discord_dm")


def _wake_tool_line_chats(cfg, destinations):
    """Telegram chats that should see this wake-up's tool steps as they
    happen: only when the kin's Telegram "Show tool calls in chat" is on, and
    only people, never groups -- the same people the reply itself goes to.
    Unaddressed (legacy) wake-ups go to the mirror-enabled people, as their
    reply does (_maybe_post_telegram)."""
    tg = (cfg or {}).get("telegram") or {}
    if not isinstance(tg, dict) or not tg.get("show_tool_calls"):
        return []
    if not tg.get("enabled") or not (tg.get("bot_token") or "").strip():
        return []
    if destinations is None:
        mirror = tg.get("user_mirror_to_telegram") or {}
        if not isinstance(mirror, dict):
            return []
        return [str(uid) for uid, on in mirror.items() if on]
    return [str(d.get("id", "")).strip() for d in destinations
            if isinstance(d, dict) and d.get("surface") == "telegram_dm"
            and str(d.get("id", "")).strip()]


def _tool_line_args(args):
    """Same one-line shape as Telegram chat's tool lines."""
    if not isinstance(args, dict) or not args:
        return ""
    parts = []
    for k, v in args.items():
        s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        if len(s) > 200:
            s = s[:200] + "…"
        parts.append(f"{k}={s}")
    return ", ".join(parts)


def _tool_line_preview(result):
    s = (result if isinstance(result, str) else str(result)).strip()
    if not s:
        return "(no output)"
    if len(s) > 400:
        s = s[:400] + " …(truncated for display; model sees full output)"
    return s


class _wake_tool_lines:
    """While a wake-up runs, post each tool step to the people it reports to,
    in the form Telegram chat uses ("🔧 name(args)" then "→ result"). Restored
    18 Nov 2026: since wake-ups gained destinations (12 Nov) their person saw
    no trace of what a wake-up did. Best-effort; a failed post never touches
    the wake-up."""

    def __init__(self, kin, cfg, destinations):
        self.kin = kin
        self.cfg = cfg or {}
        self.chats = _wake_tool_line_chats(cfg, destinations)

    def _post(self, name, args_, result, is_error):
        import reach_places
        for chat in self.chats:
            try:
                reach_places.deliver(self.kin, self.cfg, "telegram_dm", chat,
                                     f"🔧 {name}({_tool_line_args(args_)})")
                reach_places.deliver(self.kin, self.cfg, "telegram_dm", chat,
                                     ("⚠️ " if is_error else "→ ")
                                     + _tool_line_preview(result))
            except Exception:
                pass

    def __enter__(self):
        self._before = getattr(_WAKE_LINES, "sink", None)
        if self.chats:
            _WAKE_LINES.sink = self._post
        return self

    def __exit__(self, *exc):
        _WAKE_LINES.sink = self._before
        return False


def _append_to_conversation(kin, prompt, reply, intermediate_turns=None,
                            history_path=None):
    """Append the wake-up user turn + (any tool round-trips) + final
    assistant reply to the kin's persisted conversation. Only call
    this when Hearthkin is NOT running (lock absent) — otherwise the
    GUI's in-memory copy would overwrite us on its next save. The
    request-file path handles the running-Hearthkin case.

    `intermediate_turns` is `result.messages_added` from a tool-loop
    run (assistant-with-tool_calls turns + role=tool result turns,
    in order). Passed through verbatim between the user prompt and
    the final reply so the kin's next read sees the full round-trip
    record — same shape the desktop path uses via
    `_pending_tool_history`. Empty/None for plain (no-tools) cron
    runs.

    Uses append_agent_conversation_turn so the cost is constant
    regardless of total conversation length (was O(N) under the old
    load + modify + save shape — meaningful for kin with hundreds of
    turns)."""
    now_iso = datetime.datetime.now().isoformat(timespec="seconds")
    if history_path:
        # A job with its own history (own_history_path): saved there and
        # nowhere else, so it never lands in the person's chat.
        try:
            _append_own_history(history_path, {"role": "user", "content": prompt, "ts": now_iso})
            for turn in (intermediate_turns or []):
                if isinstance(turn, dict):
                    _append_own_history(history_path, turn)
            _append_own_history(history_path, {"role": "assistant", "content": reply, "ts": now_iso})
        except Exception as e:
            cron_helpers.log_cron_error(kin, "own_history_write", str(e))
        return
    try:
        # raise_on_failure: the append helper logs-and-swallows by
        # default, which made this whole except block dead code (audit
        # DH6) — a disk-full / permission failure was already logged
        # once by the helper but never reached the cron-specific
        # logging below, so the canonical cron log had no trace of the
        # wake-up vanishing from chat history.
        append_agent_conversation_turn(
            kin, {"role": "user", "content": prompt, "ts": now_iso},
            raise_on_failure=True,
        )
        for turn in (intermediate_turns or []):
            # _clean_chat_message inside append normalizes the shape;
            # malformed turns are dropped, valid ones are persisted.
            append_agent_conversation_turn(kin, turn, raise_on_failure=True)
        if reply == "[no reply produced]":
            # Never saved as the kin's words; a note that it came back empty
            # instead, as on Telegram and Discord (audit, 20 Nov 2026).
            from kin_persistence import load_app_prompt
            append_agent_conversation_turn(
                kin, {"role": "system", "ts": now_iso,
                      "content": load_app_prompt("empty_reply_note", kin)},
                raise_on_failure=True,
            )
        else:
            append_agent_conversation_turn(
                kin, {"role": "assistant", "content": reply, "ts": now_iso},
                raise_on_failure=True,
            )
    except Exception as e:
        # If conversation.jsonl can't be written, the wake-up is
        # effectively lost from the kin's perspective on next launch.
        # Used to fall through silently; now logs so the user can
        # find out why their cron isn't visible in chat history.
        # (Stakes are lower than the Telegram migrations' equivalent —
        # the journal write still carries the reply.)
        try:
            from kin_persistence import append_failure_log
            append_failure_log(
                "save_failures.log",
                kin,
                f"cron append_conversation prompt_len={len(prompt or '')}",
                e,
            )
        except Exception:
            pass
        try:
            cron_helpers.log_cron_error(
                kin, "conversation_append_failed",
                f"wake-up turns not persisted to conversation.jsonl: {e}",
            )
        except Exception:
            pass


def _cron_tool_receipt_footer(cfg, result, tools_were_available):
    """Operator-facing receipt appended to a cron wake-up's Telegram post.

    Cron posts otherwise carry only the kin's reply text — nothing that
    says whether tools actually fired. So a real tending run and a model
    that merely *narrated* tending ("*reads staging notes*") look
    identical on Telegram. One kin narrates tool actions under the
    roleplay register without issuing structured calls; another tends for
    real but the proof never reaches the operator. The bare cron post hides
    both. This
    footer is the unfakeable receipt, built from the tool-loop's actual
    round-trips (result.messages_added), not the model's prose:

      - tools fired                 -> "_used: read_staging, edit_file_"
      - tools available, none fired -> "_(no tools called)_"   <- gesture
      - no tools available          -> ""  (nothing to report)

    Gated on cfg.telegram.show_tool_summary (default True), mirroring the
    live Telegram footer (TelegramBot._build_tool_summary_footer). Plain
    text, no emoji — reads cleanly under NVDA.
    """
    tg = (cfg or {}).get("telegram") or {}
    if not tg.get("show_tool_summary", True):
        return ""
    names = []
    try:
        from chat_helpers import scan_intermediate_tool_content
        _, names = scan_intermediate_tool_content(
            getattr(result, "messages_added", None) or [])
    except Exception:
        names = []
    if names:
        return "\n\n_used: " + ", ".join(names) + "_"
    if tools_were_available:
        return "\n\n_(no tools called)_"
    return ""


# What a wake-up's reply blocks did, waiting for its post (one wake-up runs
# per process; popped by the post so it can never ride a later one).
_BLOCK_LINES = {}


def _block_lines_for(kin, cfg, surface):
    """The block lines for a post to `surface` ("telegram" or "discord"),
    under that surface's "Show what reply blocks did" switch."""
    lines = [l for l in (_BLOCK_LINES.get(kin) or []) if l]
    if not lines:
        return ""
    try:
        import reply_actions
        if not reply_actions.block_lines_on((cfg or {}).get(surface) or {}):
            return ""
    except Exception:
        pass
    return "\n\n" + "\n".join(lines)


def _post_cron_reply_to_telegram(kin, cfg, reply, result, schemas, destinations=None):
    """Post a cron reply to Telegram. Strips any model-emitted `_used: ..._`
    line from the reply first — defense-in-depth so the receipt the operator
    sees was built by the harness from the actual tool-loop, not faked by a kin
    that picked up the pattern (the exact `**Tool call:** ...` markdown
    hallucination Mistral-era kin produce under the roleplay register).

    Routing:
      - `destinations is None` (legacy cron entries with no addressing): the
        reply goes to the mirror-enabled DM users (historic behavior), WITH the
        unfakeable tool-receipt footer (see _cron_tool_receipt_footer) — that
        footer is for the *operator*.
      - `destinations` is a list (the operator addressed this cron somewhere
        specific): the reply goes to exactly those places WITHOUT the receipt
        footer — a group's members want the message, not a '_used: ..._' trace.
    """
    clean = reply
    try:
        from chat_helpers import strip_tool_summary_footer
        clean = strip_tool_summary_footer(reply)
    except Exception:
        clean = reply
    footer = _cron_tool_receipt_footer(cfg, result, bool(schemas))
    if destinations is None:
        _maybe_post_telegram(kin, cfg, clean + footer
                             + _block_lines_for(kin, cfg, "telegram"))
        _BLOCK_LINES.pop(kin, None)
    else:
        # A person's own DM gets the receipt, as an unaddressed wake-up's
        # people always did; a group or channel does not (18 Nov 2026: the
        # footer had been dropped for DMs too, so a wake-up's person lost
        # every trace of what it did).
        people = [d for d in destinations
                  if isinstance(d, dict) and _is_person_place(d.get("surface"))]
        others = [d for d in destinations
                  if not (isinstance(d, dict)
                          and _is_person_place(d.get("surface")))]
        for _surf in ("telegram", "discord"):
            _mine = [d for d in people
                     if str(d.get("surface", "")).startswith(_surf)]
            if _mine:
                _deliver_to_destinations(
                    kin, cfg, clean + footer
                    + _block_lines_for(kin, cfg, _surf), _mine)
        _rest = [d for d in people if not str(d.get("surface", "")).startswith(
            ("telegram", "discord"))]
        if _rest:
            _deliver_to_destinations(kin, cfg, clean + footer, _rest)
        _BLOCK_LINES.pop(kin, None)
        if others:
            _deliver_to_destinations(kin, cfg, clean, others)


def _read_staging_fired(result):
    """Did read_staging actually fire in this tool-loop result? Ground truth
    from the loop's round-trips — no gesture-pattern matching. Returns True on
    any uncertainty so we never falsely nag a kin that did tend."""
    try:
        from chat_helpers import scan_intermediate_tool_content
        _, names = scan_intermediate_tool_content(
            getattr(result, "messages_added", None) or [])
        return "read_staging" in names
    except Exception:
        return True


def _tools_known_dead(model):
    """True when this model is on record as not calling tools. Then a tend
    is already on the text path (toolless_memory), and re-prompting it to
    call a tool only produces invented transcripts: prose can't change a
    capability (24 Nov 2026, from an outside review; measured 22 Aug 2026)."""
    try:
        import model_utils
        return model_utils.probed_tool_calling(model) is False
    except Exception:
        return False


def _learn_tool_verdict(model, result, staging_had_work, schemas):
    """Learn from a real tend whether this model calls tools (24 Nov 2026).

    The verdict used to come only from the Test button or a model swap, so a
    model that never calls tools kept being pushed harder every night. Now a
    tend that had work, offered tools, and got a real reply teaches it:
    any tool call at all means "calls tools"; none at all, on a model with
    no verdict yet, means "does not". An empty or stopped reply teaches
    nothing (a network blip must not become a permanent verdict), and an
    existing verdict is only ever overwritten by a real call."""
    if not (schemas and staging_had_work) or result is None:
        return
    if getattr(result, "stopped", False):
        return
    try:
        import model_utils
        from chat_helpers import scan_intermediate_tool_content
        _, names = scan_intermediate_tool_content(
            getattr(result, "messages_added", None) or [])
        if names:
            model_utils._save_probe_verdict(model, True)
        elif ((getattr(result, "content", "") or "").strip()
              and model_utils.probed_tool_calling(model) is None):
            model_utils._save_probe_verdict(model, False)
    except Exception:
        pass


def conversation_fill_pct(kin, cfg):
    """How full the kin's main conversation is, as sent, in percent of its
    window: an estimate (this subprocess has no provider count), corrected by
    the kin's measured token ratio. 0 when it can't tell."""
    try:
        from chat_helpers import PRIVATE, visible_rows, view_after_compaction
        convo = visible_rows(load_agent_conversation(kin) or [], PRIVATE, cfg)
        convo = view_after_compaction(convo)
        est = sum(_est_tokens(str(m.get("content") or ""))
                  for m in convo if isinstance(m, dict))
        est += _est_tokens(build_system_prompt(
            load_soul(kin) or "", load_memory_for_prompt(kin) or "",
            kin_name=kin))
        try:
            est = int(est * llm_backend.token_calibration_ratio(kin))
        except Exception:
            pass
        num_ctx = int(cfg.get("num_ctx", 8192) or 8192)
        return int(est * 100 / max(512, num_ctx - 2000))
    except Exception:
        return 0


def maybe_kin_led_compaction(kin, cfg, occasion="wake-up"):
    """The kin compacts its own conversation, at a quiet moment (24 Nov
    2026, from an outside review; the person had been compacting by hand, or
    missing the mark and letting the window roll, which trims the oldest
    turns with nothing in the kin's words covering the gap).

    Runs after a wake-up, only when the kin's "kin_led_compaction" switch is
    on and its conversation is past compact_hint_pct. Three steps: a memory
    pass WITH tools (keep what matters in its own files), then its note (the
    same request the person's compaction uses, no tools), then the
    compaction row, appended to the conversation (nothing deleted). A model
    on record as not calling tools skips the memory pass. Returns a one-line
    account for the journal, or "" when nothing ran."""
    if not cfg.get("kin_led_compaction"):
        return ""
    try:
        mark = int(cfg.get("compact_hint_pct", 70) or 0)
    except (TypeError, ValueError):
        mark = 0
    if mark <= 0:
        return ""
    pct = conversation_fill_pct(kin, cfg)
    if pct < mark:
        return ""
    from kin_persistence import load_app_prompt, save_compaction_note, now_iso
    from chat_helpers import (compact_marker, compact_keep_count,
                              compact_options)
    model = (cfg.get("model") or "").strip()
    host = resolve_kin_ollama_host(cfg.get("ollama_host_name", ""))
    options = {"temperature": cfg.get("temperature", 0.8),
               "num_ctx": cfg.get("num_ctx", 8192),
               "num_predict": cfg.get("num_predict", 2000)}
    max_ctx = max(2048, int(cfg.get("num_ctx", 8192) or 8192) - 2000)
    # 1. The memory pass, with tools.
    schemas, executor, safe = _load_cron_tools(kin, model)
    memory_pass = False
    if schemas and not _tools_known_dead(model):
        ask = load_app_prompt("kin_compaction_memory_pass", kin).replace(
            "{pct}", str(min(pct, 100)))
        msgs = _build_messages(kin, ask, enabled_tools=safe)
        memory_pass = True
        _cron_tool_loop(
            model, msgs, tools=schemas, tool_executor=executor,
            options=options, max_context_tokens=max_ctx, kin_name=kin,
            surface="kin-compaction-memory",
            tool_result_cap=int(tool_result_cap_of(cfg)),
            max_iterations=int(cfg.get("max_tool_iterations", 8) or 8),
            ollama_host=host)
    # 2. The note, as the person's compaction asks for it.
    user = (load_json(CONFIG_FILE, {}).get("user_name", "") or "").strip() \
        or "the person you talk with"
    req = load_app_prompt("compact_request", kin).replace("{user}", user)
    msgs = _build_messages(kin, req, enabled_tools=[])
    res = _cron_chat(model, msgs, options=compact_options(options, cfg),
                     stream=False, max_context_tokens=max_ctx, kin_name=kin,
                     surface="kin-compaction-note", ollama_host=host)
    note = (getattr(res, "content", "") or "").strip()
    try:
        note = extract_inline_thinking(note)[0].strip()
    except Exception:
        pass
    if not note:
        return ("Kin-led compaction: the conversation was %d%% full, but no "
                "note came back, so nothing was compacted." % pct)
    # 3. The compaction itself: one row appended; nothing deleted.
    keep = compact_keep_count(cfg)
    preface = (load_app_prompt("compact_marker_by_kin", kin)
               .replace("{pct}", str(min(pct, 100)))
               .replace("{when}", "on a wake-up" if occasion == "wake-up"
                        else "during a conversation"))
    row = dict(compact_marker(note, keep, ts=now_iso(), preface=preface,
                              kin=kin),
               source="wake-up" if occasion == "wake-up" else "kin-led")
    append_agent_conversation_turn(kin, row, raise_on_failure=True)
    save_compaction_note(kin, note)
    # Says the memory pass happened only when it did (accuracy audit, 24 Nov
    # 2026: "kept what mattered" was said even when the pass was skipped for
    # a kin with no tools, or a model on record as not calling them).
    return ("Kin-led compaction: the conversation was %d%% full; %s %swrote "
            "its note, and the conversation was compacted. Nothing was "
            "deleted."
            % (pct, kin, "had a memory pass with its tools, " if memory_pass
               else ""))


# Kin-led compaction after a reply, not only after a wake-up (1 Dec 2026).
# Its person let a conversation run to 160 percent to see whether the kin
# would act, and had to compact by hand: the kin was only checked after a
# wake-up, and a long talk between wake-ups went unchecked. Now every surface
# whose history is the kin's main conversation calls this after a reply. One
# at a time per kin; runs in the background so the reply already sent isn't
# held up; tells the person through `on_done(line)`.
_LIVE_COMPACTING = set()
_LIVE_LOCK = threading.Lock()


def start_live_kin_led_compaction(kin, cfg, on_done=None):
    """Start kin-led compaction in the background when the kin's switch is
    on and its main conversation is past its mark. True when started."""
    try:
        if not (kin and cfg and cfg.get("kin_led_compaction")):
            return False
        mark = int(cfg.get("compact_hint_pct", 70) or 0)
        if mark <= 0 or conversation_fill_pct(kin, cfg) < mark:
            return False
    except Exception:
        return False
    with _LIVE_LOCK:
        if kin in _LIVE_COMPACTING:
            return False
        _LIVE_COMPACTING.add(kin)

    def run():
        try:
            try:
                line = maybe_kin_led_compaction(kin, cfg, occasion="live")
            except Exception as e:
                cron_helpers.log_cron_error(kin, "kin_led_compaction", str(e))
                line = ("Kin-led compaction didn't finish (%s: %s), so nothing "
                        "was compacted." % (type(e).__name__, e))
        finally:
            with _LIVE_LOCK:
                _LIVE_COMPACTING.discard(kin)
        if line and on_done is not None:
            try:
                on_done(line)
            except Exception:
                pass

    threading.Thread(target=run, daemon=True,
                     name=f"kin-led-compaction-{kin}").start()
    return True


def start_kin_led_compaction_of(kin, cfg, place, pct, write_note,
                                apply_note, on_done=None):
    """Kin-led compaction for a conversation that ISN'T the kin's main one
    (1 Dec 2026): a Telegram or Discord chat kept separate, a group or
    channel, a kin's history in a room. Its person: "if a non-tech savvy
    friend who just wants to talk to an AI for a minute doesn't know, then
    that could be costing me money... The kin needs to be proactive there,
    especially there."

    The surface passes how full that conversation was on its last send
    (`pct`), `write_note()` (asks the kin for its note from that
    conversation; the surface's existing /compact code) and
    `apply_note(note)` (puts the marker into that conversation's own history;
    True when saved). There's no memory pass here: someone else's chat
    reaches the kin's memory through staging and tending, under its person's
    sharing switches, not by being written straight in. The note stays with
    that conversation and never becomes now.md.

    Runs in the background, one at a time per kin and place. True when
    started."""
    try:
        if not (kin and cfg and cfg.get("kin_led_compaction")):
            return False
        mark = int(cfg.get("compact_hint_pct", 70) or 0)
        if mark <= 0 or int(pct or 0) < mark:
            return False
    except Exception:
        return False
    key = f"{kin}|{place}"
    with _LIVE_LOCK:
        if key in _LIVE_COMPACTING:
            return False
        _LIVE_COMPACTING.add(key)

    def run():
        try:
            try:
                note = (write_note() or "").strip()
                if not note:
                    line = (f"{kin}'s conversation here was {pct}% full, but "
                            f"no note came back, so nothing was compacted.")
                elif apply_note(note) is False:
                    line = (f"{kin} wrote its note, but it couldn't be saved "
                            f"into this conversation, so nothing was "
                            f"compacted.")
                else:
                    line = (f"{kin}'s conversation here was {pct}% full, so "
                            f"{kin} wrote itself a note and compacted it. "
                            f"Nothing was deleted.")
            except Exception as e:
                cron_helpers.log_cron_error(kin, "kin_led_compaction", str(e))
                line = ("Kin-led compaction didn't finish (%s: %s), so nothing "
                        "was compacted." % (type(e).__name__, e))
        finally:
            with _LIVE_LOCK:
                _LIVE_COMPACTING.discard(key)
        if on_done is not None:
            try:
                on_done(line)
            except Exception:
                pass

    threading.Thread(target=run, daemon=True,
                     name=f"kin-led-compaction-{key}").start()
    return True


def kin_led_preface(kin, pct):
    """The line in front of the kin's note where it compacted a conversation
    for itself, after a reply."""
    from kin_persistence import load_app_prompt
    return (load_app_prompt("compact_marker_by_kin_chat", kin)
            .replace("{pct}", str(min(int(pct or 0), 100))))


def live_compaction_running(kin):
    with _LIVE_LOCK:
        return kin in _LIVE_COMPACTING


# How long a message waits for a compaction already running, at most. A
# memory pass plus a note took about 35 seconds on a 200,000-token history
# (19 Dec 2026); this leaves plenty of room without hanging forever if a
# compaction ever wedges.
# The number is the person's: app_limits "limit_compaction_wait_secs".
def live_compaction_wait_secs():
    """How long, in seconds; infinity when they've said to wait for it."""
    import app_limits
    return app_limits.limit("limit_compaction_wait_secs") or float("inf")


def wait_for_live_compaction(kin, on_wait=None,
                             timeout=None, poll=0.5,
                             place=None):
    """If `kin` is compacting the conversation a message is about to be
    answered from, wait for it to finish, then return, so the caller reads
    the conversation fresh, compaction included. Returns True when it had to
    wait.

    `place` None means the kin's main conversation. Otherwise it's the same
    place name start_kin_led_compaction_of was given for a conversation kept
    apart: "room:<name>", "telegram:<user id>", "group:<chat id>",
    "discord:<channel id>". Each place compacts on its own, so a message in
    one only waits for that one.

    WHY (19 Dec 2026). A message arriving mid-compaction was answered from
    the conversation as it stood a moment before, still full, so the reply
    went out at nearly the whole window (217,000 tokens) and set off the
    "please compact" again, the compaction it had just done counting for
    nothing and the person paying for the full-size request. This existed
    as live_compaction_running() and nothing asked it.

    `on_wait()` is called once, before waiting, so the person can be told
    in one line why the answer is a moment coming. Call this from a worker
    thread, never the UI thread: it sleeps."""
    key = kin if not place else f"{kin}|{place}"
    if not kin or not live_compaction_running(key):
        return False
    if on_wait is not None:
        try:
            on_wait()
        except Exception:
            pass
    deadline = time.monotonic() + max(0.0, float(
        live_compaction_wait_secs() if timeout is None else timeout))
    while live_compaction_running(key) and time.monotonic() < deadline:
        time.sleep(poll)
    return True


def compaction_wait_line(kin):
    """The one line said while a message waits for a compaction."""
    return (f"{kin} is compacting the conversation right now and will answer "
            f"as soon as that's done.")


def _after_wake_compaction(kin, cfg, time_label):
    """Run kin-led compaction after a successful wake-up, and tell the person
    in one line (journal, and Telegram where wake-ups post). Never raises: a
    compaction that fails must not turn a good wake-up into a failed one.
    One at a time per kin: a compaction already running after a reply
    (start_live_kin_led_compaction) means this one doesn't start."""
    with _LIVE_LOCK:
        if kin in _LIVE_COMPACTING:
            return
        _LIVE_COMPACTING.add(kin)
    try:
        line = maybe_kin_led_compaction(kin, cfg)
    except WakeStopped:
        return
    except Exception as e:
        cron_helpers.log_cron_error(kin, "kin_led_compaction", str(e))
        line = ("Kin-led compaction didn't finish (%s: %s), so nothing was "
                "compacted." % (type(e).__name__, e))
    finally:
        with _LIVE_LOCK:
            _LIVE_COMPACTING.discard(kin)
    if not line:
        return
    try:
        cron_helpers.append_journal(kin, time_label or "(no time)",
                                    "(kin-led compaction)", line)
    except Exception:
        pass
    try:
        _maybe_post_telegram(kin, cfg, "🗜️ " + line)
    except Exception:
        pass


DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
             "Saturday", "Sunday"]


def entry_days(entry):
    """The days a wake-up runs, as numbers (Monday 0 .. Sunday 6), or None
    for every day (1 Dec 2026: a weekly wake-up). Anything unreadable means
    every day, never no day."""
    days = entry.get("days") if isinstance(entry, dict) else None
    if not isinstance(days, list):
        return None
    out = sorted({d for d in days if isinstance(d, int) and 0 <= d <= 6})
    return out if out and len(out) < 7 else None


def not_its_day(entry, today=None):
    """True when this wake-up runs only on some days and today isn't one.
    The task still fires daily; this stops it before the model is called."""
    days = entry_days(entry)
    if days is None:
        return False
    import datetime as _dt
    wd = (today or _dt.date.today()).weekday()
    return wd not in days


def nothing_to_tend(kin, entry):
    """True when this wake-up asked to run only if memory notes are waiting
    ("only_if_tending") and none are, so it can be skipped without calling
    the model (24 Nov 2026, from an outside review: a plain check, not a
    model, decides whether there's work)."""
    if not (isinstance(entry, dict) and entry.get("only_if_tending")):
        return False
    try:
        from kin_persistence import list_staging_files
        return not list_staging_files(kin)
    except Exception:
        return False


def gesture_retry_enabled(entry):
    """Is "one more try if no tool runs" switched on for this scheduled job?
    Off unless the job says so."""
    return bool(isinstance(entry, dict) and entry.get("gesture_retry"))


# Said to the kin when a job meant to use tools ended without any. Plain on
# purpose: the kin has no one to ask, so it needs to know exactly what did and
# didn't happen, and that "nothing to do" is an acceptable answer.
NO_TOOL_RAN_NOTE = (
    "[hearthkin: this scheduled run ended without any tool actually running. "
    "If your reply said you would write, read, check or save something, it "
    "did not happen -- nothing was written or read. Do it now with a real "
    "tool call. If there is genuinely nothing to do this time, say so in one "
    "line.]"
)


def _maybe_gesture_retry(kin, result, messages, safe_tools, model, rerun):
    """Give a scheduled job ONE more go when it ended without any tool
    running, for a job whose operator has said it is meant to use them.

    The tending retry only knew one shape -- staging had work and
    read_staging never fired. Any other job could narrate and do nothing: on
    11 Nov 2026 a journal job replied "Let me check the journal and write
    February 26" and called no tool, and nobody was awake to notice.

    This judges by OUTCOME, not by matching the reply's wording. That exact
    sentence slipped past every gesture detector we have -- it names no tool
    and acts nothing out -- and there will always be another phrasing. "Did
    any tool run?" can't be talked round. The detectors still help: when one
    recognises the shape, its more specific note is used instead of the
    general one.

    Opt-in per job, because a job that just chats has nothing to retry, and
    the reminder says plainly that "nothing to do" is an acceptable answer.
    One retry only, not a loop -- a kin that misses twice running needs a
    person, not a third prod in the small hours. `rerun(messages)` re-runs
    the job's own tool loop with the same settings. Returns the result to
    keep: the retry's if one ran, else the original."""
    try:
        if not safe_tools:
            return result
        added = getattr(result, "messages_added", None) or []
        import turn_steering
        if turn_steering._real_tools_fired(added):
            return result
        reply = (getattr(result, "content", "") or "").strip()
        # A file written out as a fenced block in the reply IS the work: the
        # authoring bridge saves it after this. Prodding the kin to "use a
        # tool" there would ask it to do the same thing twice.
        if reply:
            try:
                import authoring_bridge
                if authoring_bridge.extract_authoring_writes(reply):
                    return result
            except Exception:
                pass
        note = ""
        if reply:
            note = turn_steering.roleplay_corrective_note(
                kin, reply, safe_tools, added,
                surface="cron-gesture-retry", model=model)
            if not note:
                note = turn_steering.read_gesture_note(
                    kin, reply, safe_tools, added)
        retry_messages = (list(messages) + list(added)
                          + [{"role": "system",
                              "content": note or NO_TOOL_RAN_NOTE}])
        return rerun(retry_messages)
    except Exception as e:
        try:
            cron_helpers.log_cron_error(kin, "gesture_retry", str(e))
        except Exception:
            pass
        return result


def _inject_staging_status(kin, messages, safe_tools=None, model=None):
    """Insert an ephemeral system note (not persisted) telling the kin the
    current staging state, right before the final user turn. Lets the kin
    answer 'nothing to tend' on an empty staging without fishing, and know
    there's real work when there is.

    For a kin with NO tools this is not enough and is arguably cruel: it is
    woken at 3am, told two scopes are pending, given a prompt that says to
    call `read_staging`, and has no way to do any of it. Such a kin gets the
    notes THEMSELVES inlined instead, plus the `toolless_tend_note`
    correction saying which part of the wake-up doesn't apply tonight. See
    toolless_memory.py.

    Returns ``(had_work, shown_scopes)`` — `had_work` captured BEFORE the loop
    (a successful tend archives the files), `shown_scopes` non-empty only on
    the tool-less path, for the archive-after-write step.
    """
    from kin_persistence import (
        list_staging_files, load_app_prompt, staging_status_line,
    )
    had_work = bool(list_staging_files(kin))
    try:
        import toolless_memory
        if toolless_memory.use_text_memory_path(safe_tools, model):
            # tending=True: a scheduled wake-up IS the tending moment. On the
            # conversational surfaces the notes only appear when the person
            # asks, so ordinary chat never carries them.
            new_messages, shown = toolless_memory.inject(
                messages, kin, safe_tools, tending=True, model=model)
            if shown:
                messages[:] = new_messages
                note = load_app_prompt("toolless_tend_note", kin)
                messages.insert(max(0, len(messages) - 1),
                                {"role": "system", "content": note})
                return had_work, shown
            # Nothing pending: fall through to the ordinary empty-staging line,
            # which exists to stop a kin miming a tend it has no work for.
    except Exception:
        pass
    status = staging_status_line(kin)
    if status and messages:
        # Before the last message (the framed user turn).
        messages.insert(max(0, len(messages) - 1),
                        {"role": "system", "content": status})
    return had_work, []


def _toolless_memory_cron(kin, reply, safe_tools, shown_scopes,
                          model=None):
    """Write side of the no-tools memory loop on a scheduled wake-up.

    Same ``(kin_note, operator_confirm)`` contract as the authoring bridge
    below: the kin-facing note carries full paths and is appended to
    conversation.jsonl so the kin's next read is accurate; the operator-facing
    line is basenames only and joins the journal entry. Never raises — a
    memory-plumbing failure must not sink an unattended run."""
    try:
        if not reply:
            return None, None
        import os
        import toolless_memory
        results, archived = toolless_memory.commit(
            kin, reply, safe_tools, shown_scopes=shown_scopes or [],
            model=model)
        note = toolless_memory.receipt(kin, results, archived)
        if not note:
            # Nothing landed. Unattended is exactly where a silent miss does
            # the most damage — nobody is there to notice the kin thanking
            # itself for a save that didn't happen. The kin-facing note goes
            # into its history; the operator sees it in the journal too,
            # because a tend that kept nothing is worth knowing about.
            nudge = toolless_memory.missed_write_nudge(kin, reply, results)
            if not nudge:
                return None, None
            return nudge, "[no-tools memory] nothing was saved this wake-up"
        oks = [(p, d) for (p, ok, d) in results if ok]
        errs = [p for (p, ok, _d) in results if not ok]
        if errs:
            from kin_persistence import append_failure_log as _afl
            for (_p, _ok, _d) in results:
                if not _ok:
                    _afl("save_failures.log", kin,
                         "no-tools memory file: %s" % _p, _d)
        conf_bits = []
        if oks:
            conf_bits.append("saved " + ", ".join(
                f"{os.path.basename(str(p))} ({n} bytes)" for p, n in oks))
        if errs:
            conf_bits.append(f"{len(errs)} file(s) couldn't be saved (see "
                             f"logs/save_failures.log)")
        if archived:
            conf_bits.append(f"tended {len(archived)} staging scope(s)")
        return note, ("[no-tools memory] " + "; ".join(conf_bits)
                      if conf_bits else None)
    except Exception:
        return None, None


def _maybe_roleplay_corrective_cron(kin, reply, safe_tools, added_turns, model):
    """Notice a kin ACTING OUT a tool call on a scheduled wake-up.

    The judgement lives in turn_steering, shared with the other surfaces —
    whether a kin gestured has no business varying by where it was talking,
    and three copies of that rule is how they drift apart. What stays here is
    only the surface label for the log."""
    import turn_steering
    return turn_steering.roleplay_corrective_note(
        kin, reply, safe_tools, added_turns,
        surface="cron-subprocess", model=model)


def _maybe_read_nudge_cron(kin, reply, safe_tools, added_turns):
    """Notice a kin narrating a read it never made. Shared judgement; see
    _maybe_roleplay_corrective_cron above."""
    import turn_steering
    return turn_steering.read_gesture_note(
        kin, reply, safe_tools, added_turns)


def _maybe_authoring_bridge_cron(kin, reply, safe_tools, shown_scopes=(),
                                 model=None, heartbeat=False):
    """Authoring bridge on the isolated cron path — tending is the surface
    most prone to write-gesturing (the kin is asked to write memory files
    and, under load, narrates the write instead of issuing it). If the kin
    authored file content in text — a ```write:<path>``` fence, or a *writes
    X* emote followed by a plain fenced block — perform the write. Gated on
    write tools being cron-safe-enabled. See authoring_bridge.py.

    Returns ``(kin_note, operator_confirm)``: kin_note (full paths) is
    appended to conversation.jsonl so the kin's next read knows what landed;
    operator_confirm (basename-only) is appended to the journal entry the
    operator reviews. Either may be None. Never raises — a bridge failure
    must not sink the cron run. No gesture-nudge here: cron's outcome-based
    tend_retry already handles 'narrated tending instead of doing it'."""
    try:
        if not reply:
            return None, None
        if not ({"write_file", "edit_file"} & set(safe_tools or [])):
            # A kin with no tools tends over the text channel or not at all —
            # and an unattended wake-up is the one it can't ask anyone about.
            return _toolless_memory_cron(kin, reply, safe_tools,
                                         shown_scopes, model)
        import os
        import authoring_bridge
        writes = authoring_bridge.extract_authoring_writes(reply)
        if not writes:
            return None, None
        # Same fence as the wake-up's file tools (wake_confine): a block
        # written out in the reply must not reach where write_file can't.
        results = authoring_bridge.commit_authoring_writes(
            kin, writes, confine=wake_confine(load_agent_config(kin),
                                              heartbeat=heartbeat))
        oks = [(p, d) for (p, ok, d) in results if ok]
        errs = [(p, d) for (p, ok, d) in results if not ok]
        note_bits, conf_bits = [], []
        if oks:
            note_bits.append("saved from your reply: " + ", ".join(
                f"{p} ({n} bytes)" for p, n in oks))
            conf_bits.append("saved " + ", ".join(
                f"{os.path.basename(str(p))} ({n} bytes)" for p, n in oks))
        for p, e in errs:
            note_bits.append(f"could NOT save {p!r} — {e}")
        if errs:
            from kin_persistence import append_failure_log as _afl
            for _p, _e in errs:
                _afl("save_failures.log", kin, "file from a reply: %s" % _p, _e)
            conf_bits.append(f"{len(errs)} file(s) couldn't be saved (see "
                             f"logs/save_failures.log)")
        from kin_persistence import load_app_prompt
        note = (load_app_prompt("authoring_bridge_result", kin)
                .replace("{results}", "; ".join(note_bits))
                if note_bits else None)
        conf = "[authoring bridge] " + "; ".join(conf_bits) if conf_bits else None
        return note, conf
    except Exception:
        return None, None


def _run_isolated(kin, cfg, time_label, prompt, tend_retry=0, destinations=None,
                  history_path=None, gesture_retry=False):
    """Announce this run to the desktop app, then do it.

    A wake-up here happens in a SEPARATE PROCESS from Hearthkin, sharing no
    state with it. So the confirm-on-close dialog could not see it: you could
    quit mid-wake-up, be told nothing was in flight, and abandon the turn —
    which is exactly what happened on 2026-07-27. A marker file is the only
    channel two processes have here.

    The marker is released in a `finally`, and readers sweep markers whose pid
    is gone, so neither a crash nor a kill can leave something that claims to
    be working forever.
    """
    # A compaction of this kin's conversation running in the app right now
    # (one a conversation set off): wait it out, so the wake-up reads the
    # compacted conversation, not the full one (19 Dec 2026; see
    # wait_for_live_compaction). Run as its own program there's nothing in
    # this process to wait for, and this returns at once.
    wait_for_live_compaction(kin)
    marker = None
    try:
        marker = cron_helpers.mark_cron_running(kin, time_label)
    except Exception:
        pass
    try:
        with _wake_tool_lines(kin, cfg, destinations):
            return _run_isolated_inner(
                kin, cfg, time_label, prompt,
                tend_retry=tend_retry, destinations=destinations,
                history_path=history_path, gesture_retry=gesture_retry)
    finally:
        try:
            cron_helpers.clear_cron_running(marker)
        except Exception:
            pass


def _run_isolated_inner(kin, cfg, time_label, prompt, tend_retry=0,
                        destinations=None, history_path=None,
                        gesture_retry=False):
    """Lock-absent path: run the LLM call directly from this subprocess,
    persist the result everywhere (conversation + journal + Telegram).

    `destinations` (from the cron entry): where the reply is sent outward.
    None = legacy mirror-to-DM behavior; a list = the operator-addressed
    surfaces (specific DMs / groups). Threaded into _post_cron_reply_to_telegram.

    `tend_retry` (from the cron entry): when staging had pending work but the
    kin's reply called no tools, re-prompt with the editable tend_missed_call
    corrective up to this many times. Outcome-based — judged by whether
    read_staging actually fired, not by matching gesture prose.

    The wake-up prompt is framed (via cron_helpers.frame_wake_up_prompt)
    before going into both the model context and conversation.jsonl —
    same string in both places, so the kin's own history scan later
    surfaces the time/date anchor and the "this was scheduled, not from
    a user" signal. The journal entry keeps the raw prompt since
    `append_journal` already adds its own date header and "Cron
    wake-up" section title; the inline framing would be redundant
    there."""
    model = (cfg.get("model") or "").strip()
    if not model:
        raise RuntimeError("no model configured for kin")
    fired_at = datetime.datetime.now()
    framed_prompt = cron_helpers.frame_wake_up_prompt(
        prompt, time_label, fired_at=fired_at, kin_name=kin
    )
    # Resolve the cron-safe tool set before building messages so the base
    # prompt's tool/memory scaffolding is fenced to what this wake-up can
    # actually run (see _load_cron_tools / build_system_prompt).
    schemas, executor, safe_tools = _load_cron_tools(kin, model=model)
    messages = _build_messages(kin, framed_prompt, enabled_tools=safe_tools,
                                history_path=history_path,
                                history_tokens=int(cfg.get("_wake_history_tokens", 0) or 0))
    # Park keeper: for a keeper kin a wake-up IS a park turn. Show the park as it stands
    # plus the one salient move, and ask for a `> command` we run after the
    # reply. Injected as an ephemeral turn (not baked into framed_prompt), so
    # the recorded prompt stays clean. Gated per-kin; best-effort — a game hiccup
    # must never break the wake-up.
    try:
        import park_keeper as _PK
        if _PK.kin_park_mode(kin) == "keeper":
            from tools import get_game
            _host = get_game("tff")
            # Don't wake a kin into a park that isn't there. If the park can't
            # be reached, this wake-up is simply not a park turn: no keeper
            # framing, no park state, no request for a move — so the kin is
            # never asked to tend somewhere it cannot get to, and never has to
            # sit alone with a shut door five times a day. The operator gets
            # the always-on log entry instead, which is whose problem it is.
            if _host is not None:
                _ok, _why = _host.reachable(kin)
                if not _ok:
                    _host.log_unreachable(kin, _why, "cron wake-up")
                    _host = None
            if _host is not None:
                _look = _host.run(kin, "look")
                # Ask the HOST, not the save file. On a served park there is no
                # local save, and save_path() quietly returns the kin's own
                # private one -- which produced a confident hint about a park
                # the kin wasn't playing. GameHost.hint knows which kind of
                # park this is and asks the right thing.
                _hint = _host.hint(kin)
                # What the operator (or another player) did in this park since
                # the kin's last turn — so a keeper on cron can see you tending
                # alongside it, not just a park that mysteriously changed.
                _others = _host.unseen_moves(kin)
                # The editable versions (Prompts tab). They were registered
                # and shown as editable but never loaded, so editing them did
                # nothing (found 22 Nov 2026).
                from kin_persistence import load_app_prompt
                _mech = load_app_prompt("park_mechanism", kin) or _PK.MECHANISM
                _ask = load_app_prompt("park_turn_instruction", kin) or None
                messages.append({
                    "role": "user",
                    "content": _mech + "\n"
                    + _PK.build_turn_message(_look, _hint, others=_others,
                                             instruction=_ask),
                })
    except Exception:
        pass
    # Tell the kin what's in staging up front (ephemeral note); capture whether
    # there was real work, for the outcome-based retry below.
    staging_had_work, toolless_scopes = _inject_staging_status(
        kin, messages, safe_tools, model)
    # Per-turn memory recall — surface the kin's own relevant depth on this
    # wake-up (no tool call), the same mechanism the conversational surfaces
    # use. Fail-soft: a recall problem must never break a cron run. The lazy
    # import keeps the cron subprocess's cold start fast.
    try:
        from memory_recall import inject_into_messages
        messages, _ = inject_into_messages(
            messages, kin,
            num_ctx=int(cfg.get("num_ctx", 8192) or 8192), cfg=cfg,
            tool_names=safe_tools)
    except Exception:
        pass
    options = {
        "temperature": cfg.get("temperature", 0.8),
        "top_p": cfg.get("top_p", 0.9),
        "top_k": cfg.get("top_k", 40),
        "min_p": cfg.get("min_p", 0.0),
        "repeat_penalty": cfg.get("repeat_penalty", 1.1),
        "presence_penalty": cfg.get("presence_penalty", 0.0),
        "frequency_penalty": cfg.get("frequency_penalty", 0.0),
        "num_ctx": cfg.get("num_ctx", 8192),
        # The desktop's reply cap: a wake-up is part of the desktop
        # conversation. It had no cap at all, so a model that started
        # cascading ran until the context ceiling (21 Nov 2026).
        "num_predict": cfg.get("num_predict", 2000),
    }
    cache = bool(cfg.get("cache", True))
    cache_ttl = str(cfg.get("cache_ttl", "auto"))
    # Non-streaming for cron — we want the whole reply atomic so journal
    # write + Telegram post happen once.
    show_thinking = bool(cfg.get("show_thinking", False))
    # Input-context truncation: like every other conversational surface
    # (desktop / room / Telegram DM / Telegram group / tool-loop), cron
    # must pass max_context_tokens or llm_backend.chat() won't truncate
    # oversized history. Without this, a long-running kin's cron wake-up
    # ships the entire conversation.jsonl regardless of num_ctx — which
    # produced a 280k-token send against Anthropic's 200k hard
    # limit, failing the wake-up entirely. See
    # CLAUDE.md "Input-context truncation is per-surface" — cron was
    # the last surface that hadn't been wired up.
    max_ctx = max(2048, int(cfg.get("num_ctx", 8192) or 8192) - 2000)
    # Per-kin Ollama machine: route this kin's model to its chosen host.
    # "" falls back to the app-default host the subprocess already set
    # via set_ollama_host (config.json -> ollama_host). Ignored for
    # OpenRouter-routed kin.
    _kin_host = resolve_kin_ollama_host(cfg.get("ollama_host_name", ""))
    _max_iter = int(cfg.get("max_tool_iterations", 8) or 8)

    # If the kin has safe-for-cron tools enabled, route through
    # run_tool_loop so the model can actually invoke them. Without this,
    # a tending prompt that says "call read_staging, then write to
    # memory/<topic>.md" has no way to execute — the model would
    # roleplay-narrate the actions and produce a text reply describing
    # what it would have tended, instead of actually tending: the
    # prompt expected tools, the cron path passed no tools=, and
    # tending was architecturally impossible.
    # (schemas/executor/safe_tools resolved above, before _build_messages.)
    if schemas:
        result = _cron_tool_loop(
            model, messages,
            tools=schemas, tool_executor=executor,
            options=options, cache=cache, cache_ttl=cache_ttl,
            show_thinking=show_thinking,
            max_context_tokens=max_ctx,
            tool_result_cap=int(tool_result_cap_of(cfg)),
            kin_name=kin, surface="cron-subprocess-tools",
            max_iterations=_max_iter,
            ollama_host=_kin_host,
        )
    else:
        result = _cron_chat(
            model, messages,
            options=options, stream=False,
            cache=cache, cache_ttl=cache_ttl,
            show_thinking=show_thinking,
            max_context_tokens=max_ctx,
            kin_name=kin, surface="cron-subprocess",
            ollama_host=_kin_host,
        )
    # Outcome-based tend recovery: staging had real work but read_staging never
    # fired = the kin narrated tending instead of doing it. Re-prompt with the
    # editable tend_missed_call corrective up to `tend_retry` times. No
    # gesture-pattern matching — judged purely by whether the tool fired.
    if (schemas and tend_retry > 0 and staging_had_work
            and not _read_staging_fired(result)
            and not _tools_known_dead(model)):
        from kin_persistence import load_app_prompt
        attempt = 0
        while attempt < tend_retry and not _read_staging_fired(result):
            attempt += 1
            retry_messages = (
                list(messages)
                + (getattr(result, "messages_added", None) or [])
                + [{"role": "system",
                    "content": load_app_prompt("tend_missed_call", kin)}]
            )
            result = _cron_tool_loop(
                model, retry_messages,
                tools=schemas, tool_executor=executor,
                options=options, cache=cache, cache_ttl=cache_ttl,
                show_thinking=show_thinking,
                max_context_tokens=max_ctx,
                tool_result_cap=int(tool_result_cap_of(cfg)),
                kin_name=kin, surface="cron-tend-retry",
                max_iterations=_max_iter,
                ollama_host=_kin_host,
            )
    _learn_tool_verdict(model, result, staging_had_work, schemas)
    # Any job: one more go if the reply only described an action.
    if schemas and gesture_retry:
        result = _maybe_gesture_retry(
            kin, result, messages, safe_tools, model,
            lambda msgs: _cron_tool_loop(
                model, msgs,
                tools=schemas, tool_executor=executor,
                options=options, cache=cache, cache_ttl=cache_ttl,
                show_thinking=show_thinking,
                max_context_tokens=max_ctx,
                tool_result_cap=int(tool_result_cap_of(cfg)),
                kin_name=kin, surface="cron-gesture-retry",
                max_iterations=_max_iter,
                ollama_host=_kin_host,
            ))
    # Asked before the finishing steps, which may call a model again.
    from chat_helpers import take_cut_off, cut_off_note_row
    _cut_off = take_cut_off()
    reply, bridge_note, bridge_confirm, steer_notes = _finish_cron_reply(
        kin, result, messages, model, options, cache, cache_ttl,
        show_thinking, max_ctx, _kin_host, safe_tools, toolless_scopes,
        "cron-subprocess")
    if _cut_off and reply and reply != "[no reply produced]":
        # Stopped at its length cap: the kin is told, as everywhere.
        steer_notes = list(steer_notes) + [
            cut_off_note_row(kin)["content"]]
    # Persist tool round-trips (if any) so the kin's next read of
    # conversation.jsonl sees what they actually did. Without this the
    # kin would only see the final text reply on the next session and
    # lose the record of which tools fired with what arguments and
    # what came back.
    _append_to_conversation(
        kin, framed_prompt, reply,
        intermediate_turns=getattr(result, "messages_added", None) or [],
        history_path=history_path,
    )
    # Tell the app these turns happened. This branch only runs with Hearthkin
    # CLOSED, so there is no in-memory counter to tick and the "every N
    # messages" distillation trigger could never see a night's tending. The
    # percentage trigger reads the conversation off disk and always could —
    # which is why this went unnoticed: whether a kin kept remembering
    # depended on which of the two settings its person had chosen.
    try:
        if not history_path:  # own-history turns aren't chat turns
            # One per reply, as every other place counts (21 Nov 2026; this
            # counted two, so wake-ups set off summaries twice as often).
            cron_helpers.note_unattended_turns(kin, "desktop", 1)
    except Exception:
        pass
    # Notes about this run go where the run itself was saved.
    def _note_turn(content):
        msg = {"role": "system", "content": content,
               "ts": datetime.datetime.now().isoformat(timespec="seconds")}
        if history_path:
            _append_own_history(history_path, msg)
        else:
            append_agent_conversation_turn(kin, msg)
    # Kin-facing bridge note (full paths) appended AFTER the assistant reply
    # it describes, so the kin's next read knows what actually landed.
    if bridge_note:
        try:
            _note_turn(bridge_note)
        except Exception:
            pass
    for _note in steer_notes:
        try:
            _note_turn(_note)
        except Exception:
            pass
    # Operator-facing confirmation (basenames) rides into the journal entry.
    journal_reply = reply + (("\n\n" + bridge_confirm) if bridge_confirm else "")
    cron_helpers.append_journal(kin, time_label or "(no time)", prompt, journal_reply)
    _post_cron_reply_to_telegram(kin, cfg, reply, result, schemas, destinations=destinations)
    return reply


def _finish_cron_reply(kin, result, messages, model, options, cache,
                       cache_ttl, show_thinking, max_ctx, kin_host,
                       safe_tools, toolless_scopes, surface):
    """Everything a wake-up's reply goes through between the model and the
    record, in one place for BOTH ways a wake-up runs on its own (Hearthkin
    closed, or open with wake-ups not sent into the chat). The second one used
    to skip all of it, so its reply could reach Telegram and the journal with
    stray thinking text or in another kin's voice, a file the kin wrote out
    was never saved, and the kin was never told it only described an action
    (12 Nov 2026).

    Steps: strip inline thinking; anti-impersonation cleanup; park keeper
    moves; rescue an empty reply from what the kin said before its last tool
    call, as every other surface does; save fenced files (or tool-less memory
    notes); steering notes.

    Returns (reply, bridge_note, bridge_confirm, steer_notes)."""
    reply = (result.content or "").strip()
    # Pull any inline <thinking>...</thinking> markup out of content
    # before persistence / journal / Telegram post. The other four
    # send surfaces (1-on-1, room, Telegram DM, Telegram group) do
    # this in their done-handlers; cron's isolated path skips them
    # so needs its own call. See chat_helpers.extract_inline_thinking
    # for why some models (Haiku 4.5 inline, MiMo, R1 distills) leak
    # reasoning into content rather than via the structured channel.
    reply, _thinking = extract_inline_thinking(reply, "")
    # Anti-impersonation cleanup. Every other surface has run this for a long
    # time and cron never did, on the surface where it matters most: a
    # scheduled reply goes to the journal, into the conversation the kin reads
    # back as its own words, and — when configured — straight out to a
    # Telegram group. So the one turn nobody is awake to read was the one that
    # could post another kin's name into a room full of people, and then teach
    # itself from the record that it had said it.
    #
    # `impersonated` means the model opened by speaking AS someone else, which
    # is not cosmetic: the whole reply is in that voice and stripping the label
    # only hides it. Unattended, there is nobody to re-roll it, so the honest
    # move is to keep the cleaned text and record the fault where the operator
    # will find it.
    try:
        from chat_helpers import clean_kin_reply
        try:
            from chat_helpers import speakers_shown
            _shown = speakers_shown(load_agent_conversation(kin)[-200:],
                                    kin_cfg=load_agent_config(kin))
        except Exception:
            _shown = set()
        reply, _impersonated = clean_kin_reply(reply, kin,
                                               known_speakers=_shown)
        reply = (reply or "").strip()
        if _impersonated:
            cron_helpers.log_cron_error(
                kin, "impersonation",
                "the scheduled reply opened in another speaker's voice; the "
                "tag was stripped but the turn may still be in that voice")
    except Exception as e:
        cron_helpers.log_cron_error(kin, "reply_cleanup", str(e))
    # Park keeper: run the `> command` the kin chose, and -- for a keeper's
    # own turn -- keep going until it stops (see _run_cron_park_turn).
    # Best-effort; never breaks the run.
    try:
        reply, _turn = _run_cron_park_turn(
            kin, reply, messages, model, options, cache, cache_ttl,
            show_thinking, max_ctx, kin_host)
        # Nobody watches a cron run land in real time, so a turn that
        # actually looped needs a trace an operator could find later --
        # reuse the always-on cron log rather than a new file.
        if _turn is not None and _turn.taken > 1:
            cron_helpers.log_cron_error(
                kin, "park_turn",
                f"{_turn.taken} move(s) this wake-up (asked {_turn.asked}x)"
                + (", stopped at the move ceiling"
                   if _turn.spent_allowance else ""))
    except Exception:
        pass
    if not reply and not getattr(result, "stopped", False):
        # Rescue: what the kin said alongside its last tool call is usually
        # what it meant; every other surface keeps it rather than going
        # silent (12 Nov 2026).
        try:
            from chat_helpers import (scan_intermediate_tool_content,
                                      strip_tool_summary_footer)
            _mid, _names = scan_intermediate_tool_content(
                getattr(result, "messages_added", None) or [])
            _mid, _t = extract_inline_thinking((_mid or "").strip(), "")
            _mid = strip_tool_summary_footer(_mid).strip()
            if _mid:
                reply = _mid
                surface = surface + "-salvaged"
        except Exception:
            pass
    if not reply or surface.endswith("-salvaged"):
        _log_empty_cron_reply(
            kin, surface, model,
            getattr(result, "content", None) or "")
    if not reply:
        reply = "[no reply produced]"
    # Authoring bridge: if the kin authored file content in text (a fenced
    # write / *writes X* emote) instead of a write_file call it froze on,
    # perform the write. Gated on write tools being cron-safe-enabled.
    bridge_note, bridge_confirm = _maybe_authoring_bridge_cron(
        kin, reply, safe_tools, toolless_scopes, model)
    # A ```to:Name block writes to another kin (kin_mail); what went and what
    # didn't is told to the kin with the other notes.
    # A ```manual block asks for part of the kin manual. Both via
    # reply_actions, the one place every surface acts on them.
    _mail_notes = []
    _lines = [bridge_confirm] if bridge_confirm else []
    try:
        import reply_actions
        _mail_notes, _ = reply_actions.after_reply(kin, reply,
                                                   kin_mail_ok=True,
                                                   shown=_lines)
    except Exception as e:
        cron_helpers.log_cron_error(kin, "kin_message", str(e))
    # What the blocks did, for the person, in the post (23 Nov 2026).
    _BLOCK_LINES[kin] = _lines
    _mail_note = "\n\n".join(_mail_notes)
    # Steering notes for a turn nobody was awake to read. Both are appended to
    # the kin's own history AFTER the reply they describe, so the correction
    # arrives in the same place the kin will next look — not to the operator,
    # who cannot do anything about a model gesturing at 4am anyway. The
    # authoring bridge above runs FIRST on purpose: if it managed to commit
    # the write the kin only described, there is nothing left to correct.
    _added = getattr(result, "messages_added", None) or []
    steer_notes = []
    if not bridge_note:
        note = _maybe_roleplay_corrective_cron(
            kin, reply, safe_tools, _added, model)
        if note:
            steer_notes.append(note)
    note = _maybe_read_nudge_cron(kin, reply, safe_tools, _added)
    if note:
        steer_notes.append(note)
    if _mail_note:
        steer_notes.append(_mail_note)
    # "Show reasoning" (12 Nov 2026): the reasoning behind a wake-up's reply
    # was pulled out and dropped. With the kin's box ticked it now rides into
    # the journal entry (the operator-facing record), never into the reply
    # that's posted onward or stored as the kin's words.
    if show_thinking:
        try:
            import turn_steering
            _all_thinking = "\n\n".join(
                t for t in ((getattr(result, "thinking", "") or "").strip(),
                            (_thinking or "").strip()) if t)
            from kin_persistence import load_agent_config as _lac
            _block = turn_steering.reasoning_block(
                _all_thinking, cfg=_lac(kin))  # its own length setting
            if _block:
                bridge_confirm = ((bridge_confirm + "\n\n") if bridge_confirm
                                  else "") + _block
        except Exception:
            pass
    return reply, bridge_note, bridge_confirm, steer_notes


def _run_cron_park_turn(kin, reply, messages, model, options, cache,
                        cache_ttl, show_thinking, max_ctx, kin_host):
    """A keeper kin's whole park turn for this wake-up: the `> command`
    already in `reply`, then -- as long as it keeps writing one -- the next
    move, through the shared ``park_keeper.play_turn`` loop the desktop and
    Telegram DM already use. So a multi-step walkthrough (making a new
    species is twelve questions) finishes in one wake-up instead of crawling
    one step per scheduled fire.

    Cron is unattended -- nobody is there to press Cancel mid-run -- so this
    leans entirely on play_turn's own bounds (the kin's ``park_moves_max``,
    the hard stop, and the kin's own "no `>` line" stop) rather than adding
    an interrupt channel nothing here could ever use.

    Returns ``(reply, turn)``. ``turn`` is the ``park_keeper.TurnResult``, or
    ``None`` when this wasn't a keeper turn at all (mode off, no park, or the
    park unreachable) -- distinct from a turn that ran and took one move, so
    a caller can tell "nothing to log" from "one ordinary move ran".

    Split out from ``_run_isolated_inner`` so the loop itself can be tested
    without the rest of a wake-up's machinery (the tool loop, staging,
    memory recall, ...). Never raises -- a game hiccup must never break the
    wake-up; the caller still wraps this best-effort, since a network error
    from the model call itself can come from further down."""
    import park_keeper as _PK
    if not (reply and _PK.kin_park_mode(kin) == "keeper"):
        return reply, None
    from tools import get_game
    host = get_game("tff")
    if host is None:
        return reply, None
    # Same gate on the way out. A kin can still write a `>` line on a
    # wake-up that wasn't a park turn (it has its own reasons to reach for
    # its park), and running it against a park that's down would hand back
    # the raw connection error as the kin's own ground truth -- which is
    # exactly the text that teaches a kin it is locked out.
    ok, why = host.reachable(kin)
    if not ok:
        host.log_unreachable(kin, why, "cron `>` line")
        return reply, None
    # The same messages this wake-up's own reply was produced from (the
    # keeper framing/park-state turn was appended to `messages` earlier in
    # _run_isolated_inner), plus the reply itself -- mirrors how the desktop
    # and Telegram build their continuation context.
    turn_msgs = list(messages) + [{"role": "assistant", "content": reply}]
    moves = []      # (command, result) for everything that ran

    def _run_move(text):
        cmd, res = _PK.route_reply(
            text, lambda c, s="": host.run(kin, c, say=s),
            moves_max=_PK.kin_park_moves(kin))
        if not res:
            return False
        moves.append((cmd, res))
        turn_msgs.append({
            "role": "system", "content": _PK.feedback_note(cmd, res)})
        return True

    def _ask():
        # No tools offered here, on purpose -- same as the desktop and
        # Telegram continuations: this is asking for the next move in a
        # game, not a work session.
        r = _cron_chat(
            model, turn_msgs,
            options=options, stream=False,
            cache=cache, cache_ttl=cache_ttl,
            show_thinking=show_thinking,
            max_context_tokens=max_ctx,
            kin_name=kin, surface="cron-park-turn",
            ollama_host=kin_host,
        )
        nxt = (getattr(r, "content", "") or "").strip()
        if not nxt:
            return ""
        nxt, _ = extract_inline_thinking(nxt, "")
        try:
            from chat_helpers import clean_kin_reply as _ckr
            nxt, _ = _ckr(nxt, kin)
        except Exception:
            pass
        nxt = (nxt or "").strip()
        if not nxt:
            return ""
        turn_msgs.append({"role": "assistant", "content": nxt})
        return nxt

    turn = _PK.play_turn(kin, reply, run_move=_run_move, ask=_ask,
                         awaiting=lambda: host.awaiting_answer(kin))
    if moves:
        reply = reply + "\n\n🌳 " + "\n\n".join(
            res if len(moves) == 1 else "park: %s\n%s" % (cmd, res)
            for cmd, res in moves)
    return reply, turn


# Heartbeat tools: reach_out (the point) + a couple of read-only tools so the
# kin can reflect before deciding whether it has anything to say. Small and
# fixed — a heartbeat is a quiet moment, not a work session.
# A heartbeat's tools: since 10 Dec 2026, what a wake-up gets (the kin's own,
# minus _CRON_TOOL_DENYLIST and its "Leave these tools out" list), with
# reach_out and message_kin granted by the heartbeat itself. See run_heartbeat.


def _log_heartbeat(kin, outcome):
    """Always-on one-line diagnostic (logs/heartbeat.log): fired-vs-silent, so
    the operator can see the cadence and confirm silence really is silent —
    without any user-facing clutter."""
    try:
        logdir = logs_dir()
        logdir.mkdir(parents=True, exist_ok=True)
        with open(logdir / "heartbeat.log", "a", encoding="utf-8") as f:
            f.write(
                f"{datetime.datetime.now().isoformat(timespec='seconds')} "
                f"kin={kin} {outcome}\n")
    except Exception:
        pass


def run_heartbeat(kin, cfg, should_stop=None):
    """Fire one quiet heartbeat: give the kin a moment and the chance to reach
    out (via the reach_out tool). If it calls reach_out, that tool delivers +
    records the message. If it doesn't, nothing is sent and nothing enters the
    kin's history — no journal, no conversation turn, no 'HEARTBEAT_OK'. A
    substantial reply written without calling reach_out is asked about once
    (turn_steering.unsent_reach_note); words the kin was never asked about are
    kept in heartbeat_unsent.log, while a considered refusal records only the
    fact. Returns True if the kin reached out.

    Runs an LLM call every time regardless of outcome — that's the cost of
    giving the kin a genuine chance to speak. The caller (the app's heartbeat
    timer) gates opt-in + frequency + active hours.

    `should_stop`, when given, is forwarded to run_tool_loop exactly like
    every other should_stop caller in this codebase — polled between tool
    iterations, not mid-generation of a single call. The desktop frame sets
    this so a heartbeat that's already running backs off once something
    that actually matters (a distillation, at minimum) needs the model,
    rather than contending with it for the rest of its run."""
    # Same as a wake-up: a compaction running in the app is waited out first,
    # so the heartbeat reads the compacted conversation (19 Dec 2026).
    wait_for_live_compaction(kin)
    woke = datetime.datetime.now()
    model = (cfg.get("model") or "").strip()
    if not model:
        _log_heartbeat(kin, "skipped=no-model")
        return False
    try:
        from kin_persistence import load_app_prompt, DEFAULT_HEARTBEAT_FRAME
        framed = load_app_prompt("heartbeat_frame", kin) or DEFAULT_HEARTBEAT_FRAME
        from kin_persistence import fill_place_paths
        framed = fill_place_paths(framed, kin)
        from kin_persistence import house_line
        _house = house_line(kin)
        # Who was at the front where a reach_out would land (fronting.py).
        try:
            import fronting
            _front = fronting.proactive_line(kin)
        except Exception:
            _front = ""
        if _front:
            _house = (_house + "\n\n" + _front) if _house else _front
        # Another kin may have written (kin_mail). Given here, at the start,
        # with the house line, and recorded in the kin's own conversation.
        try:
            import kin_mail
            import reply_actions
            _mail = "\n\n".join(t for t in (
                kin_mail.waiting_block(kin),
                reply_actions.before_message(kin)) if t)  # manual parts asked for
        except Exception:
            _mail = ""
        if _mail:
            _house = (_house + "\n\n" + _mail) if _house else _mail
        # What the house has been up to (house_news). Words, not a tool.
        try:
            import house_news
            _news = house_news.block(kin, cfg, woke)
        except Exception:
            _news = ""
        if _news:
            _house = (_house + "\n\n" + _news) if _house else _news
        if _house:
            framed = _house + "\n\n" + framed
    except Exception:
        try:
            from kin_persistence import DEFAULT_HEARTBEAT_FRAME
            framed = DEFAULT_HEARTBEAT_FRAME
        except Exception:
            framed = "[This is a heartbeat. You may reach out with reach_out if you have something, or stay quiet.]"
    try:
        _enabled = set(load_kin_tools(kin) or [])
    except Exception:
        _enabled = set()
    # memory_search and recent_thinking follow the kin's own Tools tab like
    # the file tools (23 Nov 2026): they reached every heartbeat whether the
    # kin had them or not, with no switch anywhere. reach_out and message_kin
    # come from the heartbeat itself, minus any the kin has switched off
    # (tools.load_tools).
    # 10 Dec 2026: a heartbeat gets what a wake-up gets -- the kin's own
    # tools, minus the never-on-a-wake-up few and minus the person's
    # "Leave these tools out of scheduled wake-ups and heartbeats" list.
    # Until then it had a short fixed menu (files, memory, reach_out,
    # message_kin) and that list didn't reach it at all, though the person
    # had been using it as if it did: "it's what the dialog leads you to
    # believe". One list now decides what a kin has with nobody watching.
    try:
        _off = (load_agent_config(kin) or {}).get("cron_tools_off") or []
        _off = set(_off) if isinstance(_off, (list, tuple)) else set()
    except Exception:
        _off = set()
    _avail = set(kin_tools.list_available())
    names = [n for n in _enabled
             if n in _avail and n not in _CRON_TOOL_DENYLIST and n not in _off]
    try:
        schemas, executor = kin_tools.load_tools(
            names,
            context={"agent_name": kin,
                     "confine_paths": wake_confine(load_agent_config(kin),
                                                   heartbeat=True)},
            model=model, proactive_wake=True, exclude=_off)
    except Exception as e:
        _log_heartbeat(kin, f"skipped=tool-load-failed:{e}")
        return False
    # What it actually has, the granted reach_out and message_kin included:
    # the frame's tool fences and the unsent-words question go by this.
    names = [s.get("function", {}).get("name") for s in schemas
             if isinstance(s, dict)] or names
    if "exec" in executor:
        executor = dict(executor)
        executor["exec"] = _wrap_cron_exec(kin, executor["exec"],
                                           occasion="heartbeat")
    # A model that can't call tools gets none, and the blocks it can write
    # instead (22 Dec 2026). It used to be sent them anyway, and told that
    # reach_out was its only way to its person. A kin with every tool switched
    # off was skipped altogether.
    can_reach = "reach_out" in names
    import toolless_memory
    text_only = not schemas or toolless_memory.model_cannot_call_tools(model)
    if text_only:
        schemas, executor, names = [], {}, []
    # The heartbeat names curious.md and the kin inbox only to a kin that
    # can open or write files (its <!--tools:--> fence), as the base prompt
    # does (accuracy audit, 24 Nov 2026: "When these settings are going on,
    # print this message").
    try:
        from kin_persistence import apply_tool_fences
        # "kin_mail" isn't a tool: it stands for "may write to other kin
        # today at all" (its per-day setting above 0), for the ```to: line.
        _fence = list(names)
        try:
            import kin_mail
            if kin_mail.per_day(kin) > 0:
                _fence.append("kin_mail")
        except Exception:
            _fence.append("kin_mail")
        framed = apply_tool_fences(framed, _fence)
        if text_only and can_reach:
            from kin_persistence import load_app_prompt
            framed += "\n\n" + load_app_prompt("heartbeat_reach_block", kin)
    except Exception:
        pass
    # Carry only the recent tail. See _build_messages: a heartbeat was
    # loading the kin's whole conversation -- 22,000 tokens, ~280 seconds of
    # prefill -- to ask one question whose usual answer is "no thanks". It was
    # 28% of every model call on this install, all of it competing with the
    # person actually waiting for a reply.
    try:
        # 0 is a choice ("All that fits"), not a missing number.
        hb_budget = (cfg.get("heartbeat") or {}).get("history_tokens", 2500)
        hb_budget = 2500 if hb_budget in (None, "") else int(hb_budget)
    except (TypeError, ValueError):
        hb_budget = 2500
    messages = _build_messages(kin, framed, enabled_tools=names,
                               history_tokens=max(0, hb_budget))
    try:
        from memory_recall import inject_into_messages
        messages, _ = inject_into_messages(
            messages, kin,
            num_ctx=int(cfg.get("num_ctx", 8192) or 8192), cfg=cfg,
            tool_names=names)
    except Exception:
        pass
    options = {
        "temperature": cfg.get("temperature", 0.8),
        "top_p": cfg.get("top_p", 0.9),
        "top_k": cfg.get("top_k", 40),
        "min_p": cfg.get("min_p", 0.0),
        "repeat_penalty": cfg.get("repeat_penalty", 1.1),
        "presence_penalty": cfg.get("presence_penalty", 0.0),
        "frequency_penalty": cfg.get("frequency_penalty", 0.0),
        "num_ctx": cfg.get("num_ctx", 8192),
        # The desktop's reply cap: a wake-up is part of the desktop
        # conversation. It had no cap at all, so a model that started
        # cascading ran until the context ceiling (21 Nov 2026).
        "num_predict": cfg.get("num_predict", 2000),
    }
    max_ctx = max(2048, int(cfg.get("num_ctx", 8192) or 8192) - 2000)
    _kin_host = resolve_kin_ollama_host(cfg.get("ollama_host_name", ""))
    try:
        result = _cron_tool_loop(
            model, messages,
            tools=schemas, tool_executor=executor,
            options=options,
            cache=bool(cfg.get("cache", True)),
            cache_ttl=str(cfg.get("cache_ttl", "auto")),
            show_thinking=bool(cfg.get("show_thinking", False)),
            max_context_tokens=max_ctx,
            tool_result_cap=int(tool_result_cap_of(cfg)),
            kin_name=kin, surface="heartbeat",
            max_iterations=int(cfg.get("max_tool_iterations", 8) or 8),
            ollama_host=_kin_host,
            should_stop=should_stop,
        )
    except Exception as e:
        _log_heartbeat(kin, f"error={type(e).__name__}:{e}")
        _note_heartbeat_in_history(
            kin, woke, ["it stopped partway, because something went wrong, "
                        "so nothing came of it"])
        return False
    # Did the kin reach out? Ground truth from the tool-loop's round-trips.
    fired = False
    worked = False
    to_person = False
    to_kin = False
    try:
        from chat_helpers import scan_intermediate_tool_content
        _, names_fired = scan_intermediate_tool_content(
            getattr(result, "messages_added", None) or [])
        fired = bool({"reach_out", "message_kin"} & set(names_fired))
        to_person = "reach_out" in names_fired
        to_kin = "message_kin" in names_fired
        # Any tool of its own -- reading, writing, looking things up -- IS
        # one of the heartbeat's three choices ("work on something of your
        # own"), so it is not asked afterwards whether it meant to send
        # something. Until 10 Dec 2026 only writing counted, so a kin reading
        # a book was asked whether it meant to reach out and logged as quiet.
        worked = bool(set(names_fired) - {"reach_out", "message_kin"})
    except Exception:
        fired = False
    # A ```to:Name block in the reply writes to that kin, with or without
    # tools (kin_mail.send_fences); the note goes to the kin's history.
    # A ```manual block too (reply_actions, the one place for both).
    try:
        import reply_actions
        _mail_notes, _mail_sent = reply_actions.after_reply(
            kin, getattr(result, "content", "") or "", kin_mail_ok=True)
        for _mail_note in _mail_notes:
            append_agent_conversation_turn(kin, {
                "role": "system", "content": _mail_note,
                "ts": datetime.datetime.now().isoformat(timespec="seconds")})
        if _mail_sent:
            fired = True
            to_kin = True
    except Exception as e:
        _log_heartbeat(kin, f"kin-message-failed={type(e).__name__}:{e}")
    # The other blocks it can write: to its person, to its files or memory,
    # and to the house news.
    reached, saved, left = _heartbeat_blocks(
        kin, cfg, getattr(result, "content", "") or "", names, model,
        can_reach=can_reach and not to_person)
    fired = fired or reached
    to_person = to_person or reached
    worked = worked or saved
    # The kin wrote something and never sent it.
    #
    # This is the one surface where a missed tool call DELETES the kin's own
    # words. Everywhere else a reply has a reader and an unmade tool call only
    # means some work did not happen; here the reply IS the work, nobody reads
    # it, and reach_out is the entire delivery mechanism. Silence was assumed
    # to mean nothing was produced. It never checked, and the numbers said
    # otherwise the whole time: heartbeats logged "silent" generated MORE text
    # than the ones that reached out, because a kin answering "would you like
    # to say something?" in prose is answering it, just not through the tool.
    #
    # So it is asked once, plainly, and a second refusal is honoured. One
    # extra model call, only on the path that currently loses everything.
    asked = False
    second = None
    nudge_note = ""
    if not fired and not worked and not getattr(result, "stopped", False):
        try:
            import house_news
            note = turn_steering.unsent_reach_note(
                kin, house_news.without(getattr(result, "content", "") or ""),
                ["reach_out"] if text_only and can_reach else names,
                getattr(result, "messages_added", None) or [])
            if note and text_only:
                from kin_persistence import load_app_prompt
                note = load_app_prompt("heartbeat_unsent_nudge_block", kin)
        except Exception:
            note = ""
        if note and not (should_stop and should_stop()):
            nudge_note = note
            try:
                follow = list(messages)
                follow.append({"role": "assistant",
                               "content": getattr(result, "content", "") or ""})
                follow.append({"role": "user", "content": note})
                second = _cron_tool_loop(
                    model, follow,
                    tools=schemas, tool_executor=executor,
                    options=options,
                    cache=bool(cfg.get("cache", True)),
                    cache_ttl=str(cfg.get("cache_ttl", "auto")),
                    show_thinking=bool(cfg.get("show_thinking", False)),
                    max_context_tokens=max_ctx,
                    tool_result_cap=int(tool_result_cap_of(cfg)),
                    kin_name=kin, surface="heartbeat-nudge",
                    max_iterations=int(cfg.get("max_tool_iterations", 8) or 8),
                    ollama_host=_kin_host,
                    should_stop=should_stop,
                )
                from chat_helpers import scan_intermediate_tool_content
                _, after = scan_intermediate_tool_content(
                    getattr(second, "messages_added", None) or [])
                fired = bool({"reach_out", "message_kin"} & set(after))
                to_person = to_person or "reach_out" in after
                to_kin = to_kin or "message_kin" in after
                reached, saved, more = _heartbeat_blocks(
                    kin, cfg, getattr(second, "content", "") or "", names,
                    model, can_reach=can_reach and not to_person)
                fired = fired or reached
                to_person = to_person or reached
                worked = worked or saved
                left = left or more
                # Only NOW has the kin actually been asked. Setting this
                # before the call looks equivalent and is not: a nudge that
                # raises would file the kin's words as a decision it never
                # made, and the text would be dropped on exactly the reasoning
                # this whole change exists to remove. Caught live -- a broken
                # second round recorded 1,029 characters as "declined".
                asked = True
            except Exception as e:
                _log_heartbeat(kin, f"nudge-failed={type(e).__name__}:{e}")

    # Silence leaves nothing in the kin's HISTORY (it may leave a log line —
    # see below): we deliberately
    # do NOT persist the heartbeat prompt or the kin's reply to
    # conversation.jsonl. Only reach_out (if it fired) recorded anything — the
    # message the kin chose to send. What IS recorded now is a message that
    # never got the chance: see log_unsent_reach for why the text is kept in
    # that case and not in the other.
    try:
        turn_steering.log_unsent_reach(
            kin, model, getattr(result, "content", "") or "",
            asked=asked, delivered=fired)
    except Exception:
        pass
    # "reached-out" means the person was written to. Writing only to other
    # kin was logged the same way until 7 Dec 2026, which made a morning
    # where nobody wrote to the person look like everyone had.
    if to_person:
        _log_heartbeat(kin, "reached-out-after-nudge" if asked else "reached-out")
    elif fired:
        _log_heartbeat(kin, "messaged-kin")
    elif worked:
        _log_heartbeat(kin, "worked-on-own")
    elif left:
        _log_heartbeat(kin, "left-news")
    else:
        _log_heartbeat(kin, "silent-declined" if asked else "silent")
    # What happened, kept in the kin's own history (10 Dec 2026). Until then
    # only the line below was: a kin that spent its heartbeats reading a book
    # had nothing of it afterwards, not the chapters, not what it thought,
    # and when its person asked, it could only piece together something
    # plausible from what was there. Now a heartbeat where the kin did
    # anything -- used a tool of its own, or wrote real words -- is kept
    # whole, like a wake-up; long things it read are named, not copied back.
    turns = list(getattr(result, "messages_added", None) or [])
    reply = getattr(result, "content", "") or ""
    if second is not None:
        if reply.strip():
            turns.append({"role": "assistant", "content": reply})
        if nudge_note:
            turns.append({"role": "system", "content": nudge_note})
        turns += list(getattr(second, "messages_added", None) or [])
        reply = getattr(second, "content", "") or ""
    did = _heartbeat_did(turns)
    what = []
    if to_person:
        what.append("you reached out to your person")
    if to_kin or (fired and not to_person):
        what.append("you wrote to another kin")
    if did:
        what.extend(did)
    elif worked:
        what.append("you worked on something of your own")
    if left:
        what.append(f'you left a line in the house news ("{left}")')
    if not what:
        what.append("you were cut short, because the model was needed "
                    "for something else"
                    if getattr(result, "stopped", False)
                    else "you stayed quiet")
    _note_heartbeat_in_history(kin, woke, what)
    if worked or len(reply.strip()) >= _HEARTBEAT_KEEP_WORDS_AT or (
            second is not None and (getattr(result, "content", "") or "").strip()):
        _save_heartbeat(kin, turns, reply)
    try:
        import house_news
        house_news.mark_given(kin, woke)
    except Exception:
        pass
    return fired


_REACH_BLOCK = re.compile(
    r"```[ \t]*reach[ _-]?out[ \t]*(?::[ \t]*([^\n`]*))?\n(.*?)(?:```|\Z)",
    re.IGNORECASE | re.DOTALL)


def _heartbeat_blocks(kin, cfg, reply, names, model, *, can_reach):
    """Act on what a heartbeat's reply asks for in writing, so a kin without
    tools can do what the others can. Returns (reached the person, saved
    something, the line it left in the house news). Never raises."""
    reached = saved = False
    left = ""
    notes = []
    try:
        blocks = _REACH_BLOCK.findall(reply) if can_reach else []
        if blocks:
            from tools.reach_out import reach_out
            for to, words in blocks:
                said = reach_out(words, to=to or "", agent_name=kin)
                reached = reached or "your message was delivered" in said
                notes.append(f"[hearthkin: {said}]")
    except Exception as e:
        _log_heartbeat(kin, f"reach-block-failed={type(e).__name__}:{e}")
    try:
        note, done = _maybe_authoring_bridge_cron(
            kin, reply, names, (), model, heartbeat=True)
        saved = bool(done and "saved " in done
                     and "nothing was saved" not in done)
        if note:
            notes.append(note)
    except Exception as e:
        _log_heartbeat(kin, f"save-block-failed={type(e).__name__}:{e}")
    try:
        import house_news
        left = house_news.leave(kin, cfg, reply)
    except Exception as e:
        _log_heartbeat(kin, f"news-block-failed={type(e).__name__}:{e}")
    for note in notes:
        append_agent_conversation_turn(kin, {
            "role": "system", "content": note, "source": "heartbeat",
            "ts": datetime.datetime.now().isoformat(timespec="seconds")})
    return reached, saved, left


# A heartbeat reply this long, with no tool used, is real words worth keeping
# ("I'll rest now" isn't). Characters.
_HEARTBEAT_KEEP_WORDS_AT = 200
# What a tool gave back, kept in full up to this many characters; past it,
# the start is kept and the rest named with how to see it again, so a chapter
# read on a heartbeat isn't copied whole into the conversation it then rides
# along with every turn.
_HEARTBEAT_RESULT_KEEP = 1500
_HEARTBEAT_RESULT_START = 600


def _heartbeat_calls(turns):
    """{tool_call_id: (name, args)} from a heartbeat's turns."""
    out = {}
    for t in turns or []:
        if not isinstance(t, dict):
            continue
        for c in t.get("tool_calls") or []:
            try:
                fn = c.get("function") or {}
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    args = json.loads(args) if args.strip() else {}
                out[c.get("id") or ""] = (fn.get("name") or "", args if isinstance(args, dict) else {})
            except Exception:
                continue
    return out


def _short(path):
    s = str(path or "").replace("\\", "/").rstrip("/")
    return s.rsplit("/", 1)[-1] or s


def _heartbeat_did(turns):
    """Plain phrases for what the kin did, in order, each once: "you read
    chapter-3.md", "you searched the web for ...". [] when it used no tool
    of its own."""
    said, out = set(), []
    for name, a in _heartbeat_calls(turns).values():
        p = _short(a.get("path"))
        phrase = {
            "read_file": f"you read {p}" if p else "you read a file",
            "read_staging": "you read your staging notes",
            "list_directory": f"you looked through {p or 'a folder'}",
            "find_text": (f'you searched {p} for "{a.get("text")}"'
                          if p and p != "." else f'you searched for "{a.get("text")}"'),
            "web_search": f'you searched the web for "{a.get("query")}"',
            "fetch_url": f"you read a web page ({a.get('url')})",
            "memory_search": f'you searched your memory for "{a.get("query")}"',
            "write_file": f"you wrote {p}" if p else "you wrote a file",
            "edit_file": f"you edited {p}" if p else "you edited a file",
            "look": f"you looked at {p}" if p else "you looked at a picture",
            "listen": f"you listened to {p}" if p else "you listened to something",
        }.get(name, "" if name in ("reach_out", "message_kin") else f"you used {name}")
        if phrase and phrase not in said:
            said.add(phrase)
            out.append(phrase)
    if len(out) > 8:
        out = out[:8] + [f"{len(out) - 8} more things"]
    return out


def _heartbeat_for_history(turns):
    """The turns as they'll be kept: a long tool result keeps its start and
    says how big it was and how to see the rest again."""
    calls = _heartbeat_calls(turns)
    kept = []
    for t in turns or []:
        if not isinstance(t, dict):
            continue
        t = dict(t)
        body = t.get("content")
        if t.get("role") == "tool" and isinstance(body, str) and len(body) > _HEARTBEAT_RESULT_KEEP:
            name, a = calls.get(t.get("tool_call_id") or "", ("", {}))
            how = {
                "read_file": f"read {a.get('path')} again to see it",
                "fetch_url": f"fetch {a.get('url')} again to see it",
                "web_search": f'search for "{a.get("query")}" again to see it',
                "memory_search": f'search your memory for "{a.get("query")}" again',
            }.get(name, "run it again to see it")
            t["content"] = (body[:_HEARTBEAT_RESULT_START].rstrip()
                            + f"\n\n[hearthkin: {name or 'the tool'} gave back "
                            f"{len(body):,} characters here; the rest isn't kept "
                            f"in your history, so it doesn't fill up with it. "
                            f"{how[0].upper() + how[1:]}.]")
        kept.append(t)
    return kept


def _save_heartbeat(kin, turns, reply):
    """Keep a heartbeat in the kin's own history, after its note: what it
    did (tool calls and their results, trimmed) and what it said. Never
    raises."""
    try:
        now_iso = datetime.datetime.now().isoformat(timespec="seconds")
        for t in _heartbeat_for_history(turns):
            row = dict(t)
            row.setdefault("ts", now_iso)
            row["source"] = "heartbeat"
            append_agent_conversation_turn(kin, row)
        if reply.strip() and reply.strip() != "[no reply produced]":
            append_agent_conversation_turn(kin, {
                "role": "assistant", "content": reply, "ts": now_iso,
                "source": "heartbeat"})
    except Exception as e:
        _log_heartbeat(kin, f"keep-failed={type(e).__name__}:{e}")


def _note_heartbeat_in_history(kin, woke, what):
    """One line in the kin's own history saying a heartbeat happened and what
    it did with it (the editable heartbeat_happened prompt). Without it the
    kin had no record of its heartbeats at all, only of messages it sent, and
    told its person they had never fired (7 Dec 2026). The words of a quiet
    heartbeat are still not kept. Never raises."""
    try:
        from kin_persistence import load_app_prompt
        if len(what) > 1:
            said = ", ".join(what[:-1]) + " and " + what[-1]
        else:
            said = what[0] if what else "you stayed quiet"
        text = (load_app_prompt("heartbeat_happened", kin)
                .replace("{time}", woke.strftime("%H:%M"))
                .replace("{day}", woke.strftime("%A, %B %d, %Y"))
                .replace("{what}", said))
        append_agent_conversation_turn(kin, {
            "role": "system", "content": text,
            "ts": datetime.datetime.now().isoformat(timespec="seconds"),
            "source": "heartbeat"})
    except Exception:
        pass


def main(argv=None):
    """Run one wake-up. Marks itself running (so the app can say whose
    wake-up it stopped) and turns a stop from the app into a clean end:
    logged, noted in the journal, nothing half-finished delivered."""
    global _WAKE_STARTED
    import time as _time
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    _WAKE_STARTED = _time.time()
    marker = cron_helpers.mark_wakeup_running(args.kin)
    try:
        return _main(args)
    except WakeStopped:
        cron_helpers.log_cron_error(
            args.kin, "stopped",
            "stopped by the operator (Stop every reply, Ctrl+Shift+X); "
            "the unfinished reply was not delivered")
        try:
            cron_helpers.append_journal(
                args.kin, getattr(args, "time_label", None) or "wake-up",
                "(scheduled wake-up)",
                "[Stopped by the operator before it finished. Tools that had "
                "already run did run; the unfinished reply was not sent.]")
        except Exception:
            pass
        return 0
    finally:
        cron_helpers.clear_wakeup_running(marker)


def _main(args):
    global _WAKE_TOOL_CAP
    kin = args.kin

    # Which Hearthkin last wrote the settings (settings_version.py). A
    # wake-up stamps its number too, so an older app opened afterwards says
    # so. A wake-up from an older copy says so in the cron log.
    try:
        import settings_version
        _newer = settings_version.stamp()
        if _newer:
            cron_helpers.log_cron_error(kin, "older Hearthkin", _newer)
    except Exception:
        pass

    # Point the Ollama client at the configured host BEFORE any LLM call.
    # The GUI does this on startup (hearthkin.pyw: set_ollama_host from the
    # app config); the standalone cron process never did, so when Hearthkin
    # was closed the cron fell through to localhost:11434 — the wrong Ollama
    # (404 model-not-found) instead of the configured remote host. Read the
    # same app-level config.json the GUI reads so there's one source of
    # truth. Empty string = historical "use OLLAMA_HOST env / localhost".
    try:
        llm_backend.set_ollama_host(load_json(CONFIG_FILE, {}).get("ollama_host", ""))
    except Exception:
        pass

    if not agent_dir(kin).exists():
        cron_helpers.log_cron_error(kin, "missing_kin", f"no agent dir for {kin!r}")
        return 1

    try:
        cfg = load_agent_config(kin)
    except Exception as e:
        cron_helpers.log_cron_error(kin, "config_load", str(e))
        return 1
    # The kin's tool-call limit applies to wake-ups too (0 = none).
    try:
        _WAKE_TOOL_CAP = max(0, int(cfg.get("remote_max_tool_calls", 15)))
    except (TypeError, ValueError):
        _WAKE_TOOL_CAP = 15

    entry, time_label, prompt = _resolve_entry(cfg, args.entry_index)
    if not args.run_now and not_its_day(entry):
        cron_helpers.log_cron_error(
            kin, "skipped",
            "not one of this wake-up's days (no model call)")
        return 0
    if nothing_to_tend(kin, entry):
        cron_helpers.log_cron_error(
            kin, "skipped",
            "no memory notes waiting; this wake-up runs only when there are "
            "(no model call)")
        return 0
    # A wake-up that names its own model runs on it, on every path below.
    cfg = cfg_for_entry(cfg, entry)
    # A multi-time entry stores no single `time`; the scheduler passes the
    # specific fire-time via --time-label so the journal header is accurate.
    if getattr(args, "time_label", None):
        _tl = str(args.time_label).strip()
        if _tl:
            time_label = _tl
    # Per-entry outcome-based tend retry: 0 = off (default). When > 0, a wake-up
    # that was handed pending staging but called no tools gets re-prompted.
    tend_retry = 0
    destinations = None
    gesture_retry = gesture_retry_enabled(entry)
    if isinstance(entry, dict):
        try:
            tend_retry = max(0, int(entry.get("tend_retry", 0) or 0))
        except (TypeError, ValueError):
            tend_retry = 0
        # Where the operator addressed this cron's output (None = legacy
        # mirror-to-DM). A list of {"surface", "id"} dicts; see
        # _deliver_to_destinations. Empty list is treated as "None" (no
        # explicit addressing) so an accidentally-emptied list falls back
        # to the historic behavior rather than delivering nowhere.
        _dests = entry.get("destinations")
        destinations = _dests if isinstance(_dests, list) and _dests else None
    if entry is None:
        cron_helpers.log_cron_error(
            kin, "entry_index_out_of_range",
            f"index {args.entry_index} not in cron_entries (len={len(cfg.get('cron_entries') or [])})",
        )
        return 1
    if not prompt:
        cron_helpers.log_cron_error(kin, "empty_prompt", "cron_entries entry has no prompt")
        return 1
    if not args.run_now and not entry.get("enabled", False):
        # Toggle is off; don't fire. Not an error — Task Scheduler may
        # still be wired up while the user has just temporarily disabled.
        return 0

    # Decide between request-file mode (Hearthkin up, inject) and
    # isolated mode (Hearthkin closed, or inject_when_running=false).
    running = cron_helpers.lock_indicates_running()
    inject = bool(cfg.get("cron_inject_when_running", True))
    history_path = own_history_path(kin, entry, args.entry_index)

    if running and inject:
        try:
            # Pass the resolved time_label (the --time-label this task was
            # scheduled with, already folded in above): the consumer can't
            # re-derive it for a multi-time entry, which has no single
            # "time" key.
            cron_helpers.write_request_file(
                kin, prompt, args.entry_index, time_label=time_label)
        except Exception as e:
            cron_helpers.log_cron_error(kin, "request_file_write", str(e))
            return 1
        return 0

    if running and not inject:
        # Tool steps to the wake-up's people, as on every other wake-up path.
        # This branch runs once in its own short-lived process, so the sink
        # needs no undoing.
        _wake_tool_lines(kin, cfg, destinations).__enter__()
        # Hearthkin is up but the user opted out of live injection. Don't
        # touch conversation.json (race), just journal + Telegram.
        # We still need to run an LLM call to GET the reply — there's no
        # way to journal a wake-up without producing the reply first.
        # That call uses the kin's persisted conversation as context but
        # does NOT append its own turn back to conversation.json.
        try:
            model = (cfg.get("model") or "").strip()
            if not model:
                raise RuntimeError("no model configured for kin")
            framed_prompt = cron_helpers.frame_wake_up_prompt(
                prompt, time_label, kin_name=kin
            )
            # Resolve cron-safe tools up front so the base prompt is fenced
            # to this wake-up's actual tool set (mirrors _run_isolated).
            schemas, executor, safe_tools = _load_cron_tools(kin, model=model)
            messages = _build_messages(kin, framed_prompt, enabled_tools=safe_tools,
                                        history_path=history_path,
                                        history_tokens=int(cfg.get("_wake_history_tokens", 0) or 0))
            staging_had_work, toolless_scopes = _inject_staging_status(
                kin, messages, safe_tools, model)
            # Per-turn memory recall (same as the cron-subprocess path above).
            # Fail-soft.
            try:
                from memory_recall import inject_into_messages
                messages, _ = inject_into_messages(
                    messages, kin,
                    num_ctx=int(cfg.get("num_ctx", 8192) or 8192), cfg=cfg,
                    tool_names=safe_tools)
            except Exception:
                pass
            options = {
                "temperature": cfg.get("temperature", 0.8),
                "top_p": cfg.get("top_p", 0.9),
                "top_k": cfg.get("top_k", 40),
                "min_p": cfg.get("min_p", 0.0),
                "repeat_penalty": cfg.get("repeat_penalty", 1.1),
                "presence_penalty": cfg.get("presence_penalty", 0.0),
                "frequency_penalty": cfg.get("frequency_penalty", 0.0),
                "num_ctx": cfg.get("num_ctx", 8192),
            }
            # See comment on the cron-subprocess path above: cron must
            # pass max_context_tokens or num_ctx is ignored and an
            # oversized history sails straight through to the provider.
            max_ctx = max(2048,
                          int(cfg.get("num_ctx", 8192) or 8192) - 2000)
            _kin_host = resolve_kin_ollama_host(
                cfg.get("ollama_host_name", ""))
            _max_iter = int(cfg.get("max_tool_iterations", 8) or 8)
            # Tool-loop dispatch — same shape as cron-subprocess. NOTE:
            # this branch is "Hearthkin running but inject_when_running
            # OFF" — we still don't touch conversation.json (per the
            # comment above), so any tool round-trips fire but aren't
            # persisted. The kin gets the result for THIS turn but no
            # later session sees the tool calls. Acceptable trade-off
            # for this opt-out branch.
            # (schemas/executor/safe_tools resolved above, before _build_messages.)
            # cache_ttl rides along like _run_isolated's sibling path —
            # without it the v0.5.0 1h-TTL opt-in silently downgraded
            # to the provider's 5m default on this branch (audit M-P8).
            cache_ttl = str(cfg.get("cache_ttl", "auto"))
            if schemas:
                result = _cron_tool_loop(
                    model, messages,
                    tools=schemas, tool_executor=executor,
                    options=options,
                    cache=bool(cfg.get("cache", True)),
                    cache_ttl=cache_ttl,
                    show_thinking=bool(cfg.get("show_thinking", False)),
                    max_context_tokens=max_ctx,
                    tool_result_cap=int(
                        tool_result_cap_of(cfg)),
                    kin_name=kin, surface="cron-isolated-tools",
                    max_iterations=_max_iter,
                    ollama_host=_kin_host,
                )
            else:
                result = _cron_chat(
                    model, messages,
                    options=options, stream=False,
                    cache=bool(cfg.get("cache", True)),
                    cache_ttl=cache_ttl,
                    show_thinking=bool(cfg.get("show_thinking", False)),
                    max_context_tokens=max_ctx,
                    kin_name=kin, surface="cron-isolated",
                    ollama_host=_kin_host,
                )
            # Outcome-based tend retry (mirrors _run_isolated).
            if (schemas and tend_retry > 0 and staging_had_work
                    and not _read_staging_fired(result)
                    and not _tools_known_dead(model)):
                from kin_persistence import load_app_prompt
                attempt = 0
                while attempt < tend_retry and not _read_staging_fired(result):
                    attempt += 1
                    retry_messages = (
                        list(messages)
                        + (getattr(result, "messages_added", None) or [])
                        + [{"role": "system",
                            "content": load_app_prompt("tend_missed_call", kin)}]
                    )
                    result = _cron_tool_loop(
                        model, retry_messages,
                        tools=schemas, tool_executor=executor,
                        options=options,
                        cache=bool(cfg.get("cache", True)),
                        cache_ttl=cache_ttl,
                        show_thinking=bool(cfg.get("show_thinking", False)),
                        max_context_tokens=max_ctx,
                        tool_result_cap=int(
                            tool_result_cap_of(cfg)),
                        kin_name=kin, surface="cron-tend-retry",
                        max_iterations=_max_iter,
                        ollama_host=_kin_host,
                    )
            _learn_tool_verdict(model, result, staging_had_work, schemas)
            # Any job: one more go if the reply only described an action.
            if schemas and gesture_retry:
                result = _maybe_gesture_retry(
                    kin, result, messages, safe_tools, model,
                    lambda msgs: _cron_tool_loop(
                        model, msgs,
                        tools=schemas, tool_executor=executor,
                        options=options,
                        cache=bool(cfg.get("cache", True)),
                        cache_ttl=cache_ttl,
                        show_thinking=bool(cfg.get("show_thinking", False)),
                        max_context_tokens=max_ctx,
                        tool_result_cap=int(
                            tool_result_cap_of(cfg)),
                        kin_name=kin, surface="cron-gesture-retry",
                        max_iterations=_max_iter,
                        ollama_host=_kin_host,
                    ))
            # The same finishing steps as the closed-app path (thinking text,
            # impersonation, park moves, empty-reply rescue, fenced saves or
            # tool-less memory notes, steering notes). This branch used to do
            # only the tool-less notes (12 Nov 2026).
            from chat_helpers import take_cut_off, cut_off_note_row
            _cut_off = take_cut_off()
            reply, bridge_note, bridge_confirm, steer_notes = (
                _finish_cron_reply(
                    kin, result, messages, model, options,
                    bool(cfg.get("cache", True)), cache_ttl,
                    bool(cfg.get("show_thinking", False)), max_ctx,
                    _kin_host, safe_tools, toolless_scopes, "cron-isolated"))
            if _cut_off and reply and reply != "[no reply produced]":
                steer_notes = list(steer_notes) + [
                    cut_off_note_row(kin)["content"]]
            if history_path:
                # This branch keeps no chat record, but a job with its own
                # history still needs one, or it loses its continuity here;
                # and the notes about this run go with it. Without its own
                # history there's nowhere to put them: the open app owns the
                # main conversation, so another process mustn't write to it.
                _append_to_conversation(
                    kin, framed_prompt, reply,
                    intermediate_turns=getattr(result, "messages_added", None) or [],
                    history_path=history_path)
                for _n in ([bridge_note] if bridge_note else []) + steer_notes:
                    try:
                        _append_own_history(history_path, {
                            "role": "system", "content": _n,
                            "ts": datetime.datetime.now().isoformat(
                                timespec="seconds")})
                    except Exception:
                        pass
            cron_helpers.append_journal(
                kin, time_label or "(no time)", prompt,
                reply + (("\n\n" + bridge_confirm) if bridge_confirm else ""))
            _post_cron_reply_to_telegram(
                kin, cfg, reply, result, schemas, destinations=destinations)
        except Exception as e:
            tb = traceback.format_exc()
            cron_helpers.log_cron_error(kin, type(e).__name__, f"{e}\n{tb}")
            cron_helpers.append_journal_error_marker(
                kin, time_label or "(no time)", prompt,
                f"{type(e).__name__}: {e}",
            )
            try:
                _maybe_post_telegram(
                    kin, cfg,
                    f"⚠️ Hearthkin: {kin}'s scheduled wake-up at "
                    f"{time_label or '(no time)'} didn't complete.\n\n"
                    f"Reason: {type(e).__name__}: {e}\n\n"
                    f"Logged to ~/.hearthkin/logs/cron_errors.log.",
                )
            except Exception:
                pass
            return 1
        _after_wake_compaction(kin, cfg, time_label)
        return 0

    # Isolated mode: Hearthkin is closed (or never running). Full path —
    # we own the conversation file.
    try:
        _run_isolated(kin, cfg, time_label, prompt, tend_retry=tend_retry,
                      destinations=destinations, history_path=history_path,
                      gesture_retry=gesture_retry)
    except Exception as e:
        tb = traceback.format_exc()
        cron_helpers.log_cron_error(kin, type(e).__name__, f"{e}\n{tb}")
        cron_helpers.append_journal_error_marker(
            kin, time_label or "(no time)", prompt,
            f"{type(e).__name__}: {e}",
        )
        # Telegram heads-up so the operator (away from the desktop,
        # which is the whole point of cron) sees the failure on
        # their phone instead of only discovering it later in the
        # journal or chat history. Same recipient gate as the
        # success path (_maybe_post_telegram below) — reuses the
        # function so the failure surface stays consistent.
        try:
            _maybe_post_telegram(
                kin, cfg,
                f"⚠️ Hearthkin: {kin}'s scheduled wake-up at "
                f"{time_label or '(no time)'} didn't complete.\n\n"
                f"Reason: {type(e).__name__}: {e}\n\n"
                f"Logged to ~/.hearthkin/logs/cron_errors.log.",
            )
        except Exception:
            pass
        return 1
    _after_wake_compaction(kin, cfg, time_label)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
