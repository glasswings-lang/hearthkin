# SPDX-License-Identifier: CC0-1.0
"""The surface parity matrix: what each surface a kin speaks through can do,
and — where it can't — whether that is a gap or a closed question.

WHY THIS EXISTS

Hearthkin has five surfaces a kin actually talks through: the main window,
rooms (several kin and the person in one conversation, in the main window,
but with their own code path), Telegram, Discord, and the scheduled-wake-up
subprocess. Rooms were added to this map on 12 Nov 2026; until then their
code was counted as the main window's, so a room could never show a gap. They were built at
different times, and every improvement since has landed on whichever one
provoked it. Nothing anywhere held the whole picture, so the only way to find
out that a surface had missed something was to run into it — which means the
person using the app was the detector, and the detection method was
disappointment.

That produced a specific, repeated shape of bug: a feature that plainly works
in one place, is plainly missing in another, and looks identical to a fault in
the kin. "It didn't listen." "It ignored me." "It's slow on Discord." Each of
those turned out to be a surface that never got a fix another surface got
years earlier.

WHAT IT DOES

Every capability below is declared for every surface, as one of three things:

  Present  — this surface does it, and a marker proves the code is wired.
  Absent   — it does NOT, this is a real gap, and the reason is recorded.
  NotHere  — the question does not arise on this surface. This is a CLOSED
             question, not an excuse: "nobody is present to type" is NotHere,
             "we never got round to it" is Absent.

The distinction between Absent and NotHere is what stops this file rotting
into a wall of justifications. Absent is a to-do with a name on it; the test
prints them as a list every run, so the backlog is visible rather than
remembered.

THE RATCHET GOES BOTH WAYS, which is the part that actually prevents drift:

  declared Present, marker missing  -> FAIL. It regressed, or it was never
                                      really wired and the matrix flattered it.
  declared Absent, marker FOUND     -> FAIL. Somebody built it. Say so here,
                                      so the map stays true and the next
                                      person doesn't rebuild it.

So a capability cannot quietly appear OR quietly vanish. Adding a surface, or
a capability, forces an answer for every combination — the same reason
`tools/_buckets.py` makes an unbucketed tool a loud failure instead of a tool
that is silently invisible on two surfaces.

ON THE MARKERS

They are source-text probes with comments and docstrings STRIPPED, so a
comment *about* a feature can never be mistaken for the feature. This is
deliberately a coarse instrument: it answers "is this wired at all", not "is
it correct". Correctness is what the other ninety-odd test files are for.
A coarse instrument that covers everything is exactly what was missing —
nothing here was subtle, it was just unobserved.

`where` narrows a probe to one file, or to one function inside it
(`path::function`), which matters for the two bots: they are constructed a
few lines apart in the same frame method, so a file-level search cannot tell
which of them a callback was wired for.
"""

import ast
import glob
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# ── the surfaces ───────────────────────────────────────────────────────
#
# A surface's own modules. Frame wiring is reached through an explicit
# `where` on the cell that needs it, never folded in here — the two bots are
# wired in the same file, so folding it in would credit each of them with
# whatever the other one got.

_ROOM_FILES = ["frame/rooms_mixin.py"]

SURFACES = {
    "desktop": sorted(str(p.relative_to(ROOT)).replace("\\", "/")
                      for p in (ROOT / "frame").glob("*.py")
                      if str(p.relative_to(ROOT)).replace("\\", "/")
                      not in _ROOM_FILES)
    + ["frame_shared.py", "hearthkin.pyw"],
    "rooms": _ROOM_FILES,
    "telegram": ["telegram_bot.py"],
    "discord": ["discord_bot.py"],
    "cron": ["hearthkin_cron.py", "cron_helpers.py"],
}

SURFACE_ORDER = ("desktop", "rooms", "telegram", "discord", "cron")

# How each surface is described in failure text, so a message reads as a
# sentence about the app rather than a key from a dict.
SURFACE_NAMES = {
    "desktop": "the main window",
    "rooms": "a room",
    "telegram": "Telegram",
    "discord": "Discord",
    "cron": "a scheduled wake-up",
}


# ── cell states ────────────────────────────────────────────────────────

class Present:
    """This surface has it. `markers` overrides the capability's default;
    `where` narrows the search to one file or one function."""

    state = "present"

    def __init__(self, markers=None, where=None, note=""):
        self.markers = (markers,) if isinstance(markers, str) else markers
        self.where = where
        self.note = note


class Absent:
    """A real gap. The reason is what someone reads when deciding whether to
    close it, so write what the person on that surface actually loses."""

    state = "absent"

    def __init__(self, reason, markers=None, where=None):
        self.reason = reason
        self.markers = (markers,) if isinstance(markers, str) else markers
        self.where = where
        self.note = reason


class NotHere:
    """The question does not arise here. A closed question, not a backlog
    item — so the reason must say why it can never apply, not why it hasn't
    happened yet.

    `probe=False` opts out of the reverse check, and is ONLY for cells where
    no marker could mean anything — "can a scheduled wake-up deliver to a
    scheduled wake-up" has no code that would ever indicate it. Reach for it
    rarely: the reverse check is what catches somebody quietly building a
    thing the map says is closed, so an opted-out cell is a cell nothing is
    watching. Everywhere else, name the marker that WOULD show up if this
    were built, and let it stay unmatched."""

    state = "not_here"

    def __init__(self, reason, markers=None, where=None, probe=True):
        self.reason = reason
        self.markers = (markers,) if isinstance(markers, str) else markers
        self.where = where
        self.probe = probe
        self.note = reason


class Capability:
    def __init__(self, key, what, why, markers, surfaces):
        self.key = key
        self.what = what          # one line: what it does, in plain words
        self.why = why            # one line: what it costs when it's missing
        self.markers = (markers,) if isinstance(markers, str) else markers
        self.surfaces = surfaces


# ── source reading ─────────────────────────────────────────────────────

_blob_cache = {}


def _strip(source):
    """Source with comments and DOCSTRINGS removed, but every other string
    left alone.

    Docstrings are found through the AST — the first statement of a module,
    class or function — not by guessing from token order. The first version of
    this guessed: it treated any string following a line break as a docstring,
    which inside brackets is simply a continuation line. That silently ate
    `load_app_prompt("tool_use_hint", ...)` and reported a wired feature as
    missing. A detector that produces false absences is worse than no
    detector, because absence is exactly what this file is used to claim.
    """
    try:
        tree = ast.parse(source)
    except Exception:
        return source
    doc_lines = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                 ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", None) or []
        if not body:
            continue
        first = body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
                and isinstance(first.value.value, str):
            doc_lines.update(
                range(first.lineno, (first.end_lineno or first.lineno) + 1))

    kept = [line for i, line in enumerate(source.splitlines(), start=1)
            if i not in doc_lines]
    rejoined = "\n".join(kept)

    # Comments are unambiguous at the token level, so they go by tokenizing.
    import io
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(rejoined).readline))
    except Exception:
        return rejoined
    return "\n".join(t.string for t in toks if t.type != tokenize.COMMENT)


def code_only(relpath):
    """The file's source with comments and docstrings removed.

    Without this the probe reads its own documentation: nearly every file
    here carries long comments naming the mechanisms it deliberately does
    NOT use, and a matrix that counted those would report the opposite of
    the truth on exactly the files that explain themselves best."""
    if relpath in _blob_cache:
        return _blob_cache[relpath]
    path = ROOT / relpath
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        _blob_cache[relpath] = ""
        return ""
    blob = _strip(source)
    _blob_cache[relpath] = blob
    return blob


def function_source(relpath, funcname):
    """Source of one function/method, comments and docstrings stripped.

    Needed because both bots are constructed within a few lines of each other
    in the frame, so 'does this file mention the callback' cannot answer
    'was it wired for Discord'."""
    path = ROOT / relpath
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return ""
    source = path.read_text(encoding="utf-8", errors="replace")
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == funcname:
            seg = ast.get_source_segment(source, node)
            if not seg:
                return ""
            import textwrap
            return _strip(textwrap.dedent(seg))
    return ""


def blob_for(surface, cell):
    """The text a cell's markers are searched in."""
    where = getattr(cell, "where", None)
    if where:
        if "::" in where:
            path, func = where.split("::", 1)
            return function_source(path, func)
        return code_only(where)
    return "\n".join(code_only(p) for p in SURFACES[surface])


def markers_for(cap, cell):
    return getattr(cell, "markers", None) or cap.markers


def is_wired(cap, surface, cell):
    blob = blob_for(surface, cell)
    return any(m in blob for m in markers_for(cap, cell))


# ── the matrix ─────────────────────────────────────────────────────────
#
# Ordered roughly as a turn happens: what goes into the prompt, what comes
# back out, what the person can do about it, and what can reach them.

CAPABILITIES = [

    # --- building the prompt -------------------------------------------

    Capability(
        key="per_turn_recall",
        what="Puts relevant notes from the kin's own depth logs into the turn",
        why="Without it a kin only reaches its own writing if it thinks to go "
            "looking, which is exactly what smaller models don't do",
        markers="inject_into_messages",
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="compaction_respected",
        what="Sends a compacted conversation from its latest note onward",
        why="On 20 Nov 2026 wake-ups ignored compaction entirely, and every "
            "surface lost the marker when reading the conversation back from "
            "disk: a person compacted and the kin was still sent the whole "
            "window, at full cost, every call",
        markers="view_after_compaction",
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="kin_compacts_itself",
        what="Lets a kin with kin-led compaction switched on compact for "
             "itself once its conversation passes its mark",
        why="Built on 24 Nov 2026 for wake-ups only, with no row here, so "
            "nothing noticed it was missing everywhere else. On 30 Nov its "
            "person let a conversation run to 160 percent to see whether the "
            "kin would act, and had to compact by hand: a long talk between "
            "wake-ups was never checked",
        markers="start_live_kin_led_compaction",
        surfaces={
            "desktop": Present(),
            "telegram": Present(
                markers=("start_live_kin_led_compaction",
                         "start_kin_led_compaction_of"),
                note="A chat sharing the desktop's conversation compacts "
                     "that, with a memory pass; a chat kept separate and a "
                     "group compact their own history, note only "
                     "(1 Dec 2026)."),
            "discord": Present(
                markers=("start_live_kin_led_compaction",
                         "start_kin_led_compaction_of"),
                note="As on Telegram: shared direct messages, separate ones "
                     "and server channels."),
            "cron": Present(markers="_after_wake_compaction"),
        },
    ),

    Capability(
        key="waits_out_compaction",
        what="Waits for a compaction already running on the conversation it "
             "is about to answer from, then reads it fresh",
        why="On 19 Dec 2026 a Telegram message arrived mid-compaction and was "
            "answered from the conversation as it stood a moment before, "
            "still full: the reply went out at 217,000 tokens, set off "
            "'please compact' again, and the person paid for it. "
            "live_compaction_running existed and nothing asked it",
        markers="wait_for_live_compaction",
        surfaces={
            "desktop": Present(
                markers="_compaction_holds_send",
                note="The window can't wait without freezing, so it holds "
                     "what was typed, says why once, and sends it by itself "
                     "when the compaction is done."),
            "telegram": Present(
                note="Direct messages and groups, shared or kept separate, "
                     "each waiting for its own conversation's compaction."),
            "discord": Present(
                note="Shared direct messages, and channels kept separate."),
            "cron": Present(
                note="Wake-ups and heartbeats run in the app wait for a "
                     "compaction a conversation set off; run as their own "
                     "program there's nothing in that process to wait for."),
        },
    ),

    Capability(
        key="sharing_switches",
        what="Builds its history through the one rule for which places see "
             "which: a group or channel switched on for the private side "
             "arrives there marked with where it was said, and a group sees "
             "the private side only if switched on for that",
        why="Until 20 Nov 2026 sharing a group or channel only stored it with "
            "the desktop: each surface walled it off again by hand, so the "
            "person talked with a kin in a shared group, moved to their DM, "
            "and the kin had none of it",
        markers="visible_rows",
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="own_person_marked",
        what="Marks the kin's own person by account, never by name",
        why="Anyone in a group or server can take any display name, so a "
            "stranger calling themselves by the person's name looked like "
            "them to the kin (operator's question, 20 Nov 2026)",
        # Every surface marks through the one shared rule now
        # (chat_helpers.row_speaker / person_row_text, 21 Nov 2026).
        markers=("mark_own_person", "row_speaker", "person_row_text"),
        surfaces={
            "desktop": Present(note="Messages from Telegram and Discord "
                               "shown here keep their mark."),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(note="Messages from other places a wake-up "
                            "is shown keep their mark."),
        },
    ),

    Capability(
        key="memory_index_repair",
        what="Rebuilds the pointer list of depth logs before the kin reads it",
        why="A kin whose index is stale cannot see files it wrote itself, and "
            "asks to be told again",
        markers="load_memory_for_prompt",
        surfaces={
            "desktop": Present(),
            "telegram": Present(
                where="frame/bot_integration_mixin.py::_start_bot_for"),
            "discord": Present(
                where="frame/bot_integration_mixin.py::_start_discord_bot_for"),
            "cron": Present(),
        },
    ),

    Capability(
        key="speaker_attribution",
        what="Builds the bracketed speaker prefix through the shared helper",
        why="The bracket shape is an impersonation attractor; one surface "
            "rolling its own is how the shape drifts apart again",
        markers=("speaker_attribution_prefix", "person_row_text"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            # A wake-up is shown people's messages from other places, which
            # came with no name before 21 Nov 2026.
            "cron": Present(),
        },
    ),

    Capability(
        key="tool_use_hint",
        what="Tells the model, in an editable prompt, which tools it may call",
        why="Small models otherwise narrate using a tool instead of calling it",
        # Since 22 Nov 2026 every surface gets it, with the block hints,
        # from the one shared teacher (block_hints.for_turn).
        markers=("tool_use_hint", "block_hints"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="stable_prompt_window",
        what="Keeps the front of the prompt still, so cached reading is reused",
        why="A window that sheds its oldest message every turn makes the model "
            "re-read everything from cold, permanently, with nothing on screen "
            "to say why",
        markers=("_trim_history", "trim_front"),
        surfaces={
            "desktop": NotHere(
                "Keeps the whole conversation and lets the shared truncation "
                "budget in llm_backend pick the window — which has its own "
                "stability guard. There is no second per-surface cap here to "
                "get wrong."),
            "telegram": Present(),
            # Its own store is trimmed by the shared rule inside
            # append_discord_turn (history_rows.trim_front), since 21 Nov 2026.
            "discord": Present(markers="append_discord_turn"),
            "cron": NotHere(
                "A wake-up builds a fresh prompt each time and has no prior "
                "turn to reuse, so there is no cached prefix to protect."),
        },
    ),

    # --- what comes back ------------------------------------------------

    Capability(
        key="reply_cleanup",
        what="Runs the anti-impersonation passes over the kin's reply",
        why="Without them a model writing another kin's name leaks through as "
            "though that kin had spoken",
        markers="clean_kin_reply",
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="inline_thinking",
        what="Pulls reasoning out of the reply text instead of showing it",
        why="Models that emit thinking as markup otherwise have it read aloud "
            "as though it were speech",
        markers="extract_inline_thinking",
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="empty_reply_diagnostics",
        what="Logs and shows it when a kin produces nothing",
        why="Silence is indistinguishable from being ignored, and leaves "
            "nothing to check afterwards",
        markers=("_log_empty_reply", "_log_empty_cron_reply"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="intermediate_salvage",
        what="Uses what the kin said before a tool call, when the final reply "
             "comes back empty",
        why="Some models say the real thing, call a tool, then stop — throwing "
            "that away turns a good answer into silence",
        markers=("scan_intermediate_tool_content", "intermediate_seen"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="roleplay_corrective",
        what="Notices a kin acting out a tool call instead of making one",
        why="Otherwise the kin believes it filed the note, and so does the "
            "person reading",
        # Recognises the shared implementation as well as a local one. When
        # this judgement moved into turn_steering, every surface that had it
        # suddenly read as missing — a marker has to name the capability, not
        # one particular way of reaching it.
        markers=("detect_tool_roleplay", "build_tool_roleplay_corrective_note",
                 "roleplay_corrective_note"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="authoring_bridge",
        what="Commits a fenced write a kin produced instead of calling a tool",
        why="Small models routinely write the file out in the reply; this "
            "makes that work rather than vanish",
        markers=("authoring_bridge", "authoring_bridge_notes"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="toolless_memory",
        what="Files a memory note for a kin whose tools can't reach memory",
        why="Otherwise a kin asked to remember something agrees to, and "
            "doesn't",
        markers=("toolless_memory", "commit_toolless", "toolless_memory_notes"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(
                markers="authoring_bridge_notes",
                note="Reached through the shared authoring-bridge entry "
                     "point, which falls through to the toolless path when a "
                     "kin has no write tools. Named here rather than adding a "
                     "second call site: the fallthrough IS the contract, and "
                     "a surface calling both would be able to do it twice."),
            "cron": Present(),
        },
    ),

    Capability(
        key="read_nudge",
        what="Notices a kin narrating reading a file it never opened",
        why="A kin describing a file's contents from imagination is "
            "confidently wrong, and sounds exactly like a kin that read it",
        markers=("looks_like_read_gesture", "read_gesture_note"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="tool_history_persisted",
        what="Stores tool round-trips so a kin can see what it did last turn",
        why="A kin that cannot see its own past calls repeats them, or denies "
            "making them",
        markers=("added_turns", "_pending_tool_history", "intermediate_turns"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(markers="_persist_tool_turn"),
            "cron": Present(),
        },
    ),

    # --- what the person can do -----------------------------------------

    Capability(
        key="stop_support",
        what="Lets a reply in progress be stopped, keeping what was written",
        why="Against a slow local model the alternative is quitting the app",
        markers="should_stop",
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="commands",
        what="Gives the person a way to act on the conversation itself — "
             "clear, undo, redo, check status",
        why="Without it the only available action is saying more words",
        markers=("_handle_command", "_cmd_help", "_build_menu"),
        surfaces={
            "desktop": Present(
                markers="_build_menu",
                note="Menus rather than typed commands — the same capability "
                     "in the affordance a window offers."),
            "telegram": Present(),
            "discord": Present(
                markers="_handle_command",
                note="Since 12 Nov 2026: /help, /status, /regen, /undo, "
                     "/clear (or ! in front). Help works anywhere; the rest "
                     "only in a direct message, as on Telegram."),
            "cron": NotHere(
                "Nobody is present at a scheduled wake-up to type anything."),
        },
    ),

    Capability(
        key="message_coalescing",
        what="Waits for the rest of a message split across several sends",
        why="A long paste arrives in pieces and would otherwise get a separate "
            "reply to each fragment",
        markers="_coalesce_message_parts",
        surfaces={
            "desktop": NotHere(
                "One send, when the person presses it. There is nothing to "
                "reassemble."),
            "telegram": Present(),
            "discord": Present(markers="_coalesce"),
            "cron": NotHere(
                "The prompt arrives whole, from a file written in advance. "
                "There is no typing to wait for and no way for it to "
                "arrive in pieces."),
        },
    ),

    Capability(
        key="park_turn",
        what="Lets a kin take a whole turn in its park, not a single move",
        why="A kin that can look OR act, but not both, spends its only move "
            "looking",
        markers="park_keeper",
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(
                # The module import ("park_keeper") would match even the
                # old single-move routing; the LOOP call is what makes it a
                # whole turn, so this cell probes for that.
                markers="play_turn",
                note="Since 12 Nov 2026, in direct messages. A server "
                     "channel still gets one move per reply, on purpose, as "
                     "Telegram groups do: several people read it, and a "
                     "loop there risks a kin's turn landing under another "
                     "tenant's name."),
            "cron": Present(),
        },
    ),

    # --- what can reach the person ---------------------------------------

    Capability(
        key="dictation",
        what="Lets the person SPEAK their message instead of typing it",
        why="Typing is not equally available to everyone, and a surface "
            "where the only way in is the keyboard is a surface some people "
            "cannot use",
        markers="stop_recording_and_transcribe",
        surfaces={
            "desktop": Present(
                where="frame/status_voice_mixin.py::_transcribe_worker"),
            "telegram": Present(
                markers="transcribe_voice",
                note="Since 12 Nov 2026, in private chats: a voice message "
                     "is decoded (voice_notes.py, discord.py's libopus) and "
                     "transcribed with the dictation model; the person is "
                     "told what was heard."),
            "discord": Present(
                markers="transcribe_voice",
                note="Since 12 Nov 2026, in direct messages, through the "
                     "same voice_notes.py."),
            "cron": NotHere(
                "A scheduled wake-up has nobody present to speak. The prompt "
                "was written in advance, by hand."),
        },
    ),

    Capability(
        key="inflight_visibility",
        what="Makes a reply in progress visible to the rest of the app",
        why="Quitting through one abandons somebody's conversation without a "
            "word",
        markers=("active_turn_label", "cron_running_kin", "_streaming"),
        surfaces={
            "desktop": Present(markers="_streaming"),
            "telegram": Present(markers="active_turn_label"),
            "discord": Present(markers="active_turn_label"),
            "cron": Present(markers="cron_running_kin"),
        },
    ),

    Capability(
        key="busy_notice",
        what="Says when a message is queued behind the app's own background "
             "work",
        why="Not knowing whether the model is free makes every message a "
            "gamble, and people stop sending",
        markers=("get_busy_label", "_own_background_on_the_model"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(
                where="frame/bot_integration_mixin.py::_start_bot_for"),
            "discord": Present(where="frame/bot_integration_mixin.py::_start_discord_bot_for"),
            "cron": NotHere(
                "Nobody is waiting on a scheduled wake-up, so there is nobody "
                "to reassure."),
        },
    ),

    # Added AFTER the audit, because the bug that started the whole audit was
    # this one and the map did not have a row for it. A setting that reaches
    # the model call but not the display is invisible in exactly the way this
    # file exists to prevent — and a matrix is only as good as the questions
    # somebody thought to ask it.
    Capability(
        key="reasoning_display",
        what="Shows the kin's reasoning when 'Show reasoning in chat' is on",
        why="The setting makes the model spend part of its reply budget "
            "thinking; a surface that then discards it charges for something "
            "it never delivers, and reads as a kin that stopped thinking "
            "rather than a setting that doesn't reach",
        markers=("reasoning_block", "💭 Reasoning"),
        surfaces={
            "desktop": Present(markers="Reasoning:\\n",
                               where="frame/chat_stream_mixin.py",
                               note="Also in each message's menu."),
            "telegram": Present(markers="reasoning_block"),
            "discord": Present(markers="reasoning_block"),
            "cron": Present(markers="reasoning_block", where="hearthkin_cron.py"),
        },
    ),

    Capability(
        key="recall_legibility",
        what="Shows which memories were surfaced for a reply",
        why="Otherwise a kin drawing on the wrong note is indistinguishable "
            "from a kin being odd",
        markers=("_build_recall_footer", "memories recalled"),
        surfaces={
            "desktop": Present(markers="memories recalled"),
            "telegram": Present(markers="_build_recall_footer"),
            "discord": Present(markers="_recalled"),
            "cron": NotHere(
                "Nobody is reading at the time; the journal entry is the "
                "record, and recall.log holds what was surfaced."),
        },
    ),

    # Probed against the DELIVERING code, not the receiving surface: whether a
    # wake-up can reach Discord is a fact about hearthkin_cron.py, and nothing
    # in discord_bot.py would ever show it either way.
    Capability(
        key="scheduled_wake_reaches_here",
        what="A scheduled wake-up's reply can be delivered to this surface",
        why="A kin that tends its memory at 4am should be able to say so "
            "where the person actually is",
        markers=("cron_requests", "_post_cron_reply_to_telegram"),
        surfaces={
            "desktop": Present(markers="write_request_file",
                               where="hearthkin_cron.py"),
            "telegram": Present(markers="_post_cron_reply_to_telegram",
                                where="hearthkin_cron.py"),
            # Since 12 Nov 2026: to the direct messages of Discord people with
            # "Mirror desktop messages" on, the same people-rule Telegram
            # uses. Not yet to a chosen Discord channel.
            "discord": Present(markers="discord_mirror",
                               where="hearthkin_cron.py"),
            "cron": NotHere(
                "It is the thing doing the delivering, so there is no code "
                "anywhere that could indicate it delivering to itself, and "
                "nothing to watch for.",
                probe=False),
        },
    ),

    Capability(
        key="reach_out_delivery",
        what="A kin deciding to start a conversation can reach this surface",
        why="A proactive kin that can only reach one place is only proactive "
            "in one place",
        markers=("telegram_dm", "discord", "desktop"),
        surfaces={
            "desktop": Present(markers="desktop", where="tools/reach_out.py"),
            "telegram": Present(markers="telegram_dm",
                                where="reach_places.py"),
            "discord": Present(
                markers="discord_dm", where="reach_places.py",
                note="Since 12 Nov 2026: Discord people and channels, "
                     "through the one list and sender reach_out, wake-up "
                     "places and the heartbeat share (reach_places)."),
            "cron": NotHere(
                "A wake-up is the moment a kin decides whether to reach out, "
                "not a place a message can be delivered to. Nobody is sitting "
                "in a scheduled task waiting to be spoken to.",
                markers="cron", where="tools/reach_out.py"),
        },
    ),

    # --- safety -----------------------------------------------------------

    Capability(
        key="tool_gating",
        what="Limits which tools are reachable from this surface",
        why="A kin's full toolset handed to whoever is in a channel is the "
            "whole risk of a remote surface",
        markers=("filter_tool_names", "_CRON_TOOL_DENYLIST"),
        surfaces={
            "desktop": Present(
                markers="_CRON_TOOL_DENYLIST",
                note="For a wake-up delivered into the window: the tools no "
                     "wake-up has and the kin's leave-out list (14 Dec 2026). "
                     "In the person's own chat the allowlist is the gate."),
            "telegram": Present(markers="filter_tool_names"),
            "discord": Present(markers="filter_tool_names"),
            "cron": Present(markers="_CRON_TOOL_DENYLIST"),
        },
    ),

    Capability(
        key="exec_approval",
        what="Routes a shell command to a human before it runs",
        why="A command arriving over the internet must never run on somebody's "
            "machine unattended",
        markers=("wrap_exec", "_wrap_exec_executor", "_wrap_cron_exec"),
        surfaces={
            "desktop": Present(markers="_wrap_exec_executor"),
            "telegram": Present(markers="wrap_exec"),
            "discord": Present(markers="wrap_exec"),
            # Since 12 Nov 2026 a wake-up keeps exec, under the desktop's
            # rule minus asking: remembered or trusted/full runs, anything
            # else is not run and the kin is told nobody was there to ask.
            "cron": Present(markers="_wrap_cron_exec"),
        },
    ),

    Capability(
        key="webcam_approval",
        what="Routes a webcam capture to a human before it happens",
        why="It is the one tool with an effect in the room the person is "
            "sitting in",
        markers=("request_webcam_approval", "_wrap_webcam",
                 "_CRON_TOOL_DENYLIST"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": NotHere(
                "use_webcam is removed from the tool set entirely on this "
                "surface (_CRON_TOOL_DENYLIST): "
                "a camera in somebody's room must not be reachable by a turn "
                "nobody is present for.",
                markers=("request_webcam_approval", "_wrap_webcam")),
        },
    ),

    # --- attachments -------------------------------------------------------

    Capability(
        key="image_attachments",
        what="Accepts images and shows them to a model that can see",
        why="Otherwise a picture sent to a kin is silently nothing",
        markers="model_supports_images",
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": NotHere(
                "A scheduled wake-up runs from a written prompt with "
                "nobody present, so there is no moment at which anyone "
                "could attach a picture to it."),
        },
    ),

    Capability(
        key="text_attachments",
        what="Reads an attached text document into the turn",
        why="Otherwise a shared file arrives with the caption and nothing else",
        # 'reading_bridge' alone is too coarse: the read-nudge imports the
        # same module, so the moment cron gained that, cron looked like it
        # accepted attachments. Probe the attachment functions themselves.
        markers=("build_attachment_context_block", "is_text_attachment",
                 "build_shared_context_block"),
        surfaces={
            "desktop": Present(markers="build_shared_context_block"),
            "telegram": Present(),
            "discord": Present(),
            "cron": NotHere(
                "Same as images: a written prompt, nobody present, no "
                "moment at which a document could be handed over."),
        },
    ),

    # --- memory ------------------------------------------------------------

    Capability(
        key="distillation_tick",
        what="Counts this surface's turns towards the next memory write",
        why="Conversation that never counts never reaches memory, so a kin "
            "used mostly here slowly stops remembering",
        markers=("on_activity", "_maybe_auto_distill", "distill"),
        surfaces={
            "desktop": Present(),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(
                markers="note_unattended_turns",
                note="Indirectly, and it has to be. The memory writer lives "
                     "in a module that imports wxPython, which this "
                     "subprocess deliberately does not, so a wake-up running "
                     "with the app closed records the turns it added and the "
                     "app folds them in on its next tick. Worth knowing why "
                     "this was invisible: distillation has two triggers, and "
                     "the percentage one reads the conversation off disk so "
                     "it always saw these turns. Only the 'every N messages' "
                     "one counts in memory. So whether a kin kept "
                     "remembering what it did overnight depended on which of "
                     "the two settings its person happened to choose."),
        },
    ),

    # --- added 12 Nov 2026: the features built on 11 and 12 Nov ----------

    Capability(
        key="mid_reply_messages",
        what="A message sent while a reply is running reaches that reply",
        why="'Wait, that's the wrong file' is read after the damage, not before",
        markers=("interject",),
        surfaces={
            "desktop": NotHere(
                "The person is at the screen: sending again replaces the "
                "reply, and Stop is right there."),
            "telegram": Present(),
            "discord": Present(),
            "cron": NotHere(
                "Nobody can send anything to a wake-up while it runs; it has "
                "no conversation partner to interrupt it."),
        },
    ),

    Capability(
        key="per_reply_tool_cap",
        what="Caps how many tool calls one reply may make",
        why="A model that batches can run dozens of calls in one round with "
            "nobody watching",
        markers=("max_tool_calls",),
        surfaces={
            "desktop": Present(
                note="Only for a wake-up answered in the open window, held to "
                     "the kin's own limit (22 Dec 2026). In chat the person "
                     "is watching and can press Stop; 'Max tool rounds per "
                     "reply' still applies."),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(markers="_WAKE_TOOL_CAP"),
        },
    ),

    Capability(
        key="long_reply_warning",
        what="Says aloud on the desktop when a reply elsewhere runs long",
        why="A runaway on another surface is invisible from the desktop",
        markers=("_announce_long_reply",),
        surfaces={
            "desktop": NotHere(
                "The reply is on the screen in front of the person."),
            "telegram": Present(),
            "discord": Present(),
            "cron": NotHere(
                "Usually runs with the app closed or the person away; "
                "Ctrl+Shift+X names any running wake-up instead, and the "
                "per-reply limit bounds it."),
        },
    ),

    Capability(
        key="per_person_settings",
        what="Reads each person's settings from the one shared list",
        why="A setting added for one surface's people never reaches the "
            "other's, which is how Discord fell behind",
        markers=("person_value", "resolve_file_reach"),
        surfaces={
            "desktop": NotHere(
                "One person, the operator, at the keyboard. There is no list "
                "of people."),
            "telegram": Present(),
            "discord": Present(),
            "cron": NotHere(
                "A wake-up talks to no one; there is no person to look up."),
        },
    ),

    Capability(
        key="fence_confinement",
        what="A file written out in a reply obeys the same folder rule as "
             "the file tools",
        why="A fenced save could reach where write_file was deliberately "
            "stopped",
        markers=("confine",),
        surfaces={
            "desktop": Present(note="Only when the person switches on "
                               "\"Keep file tools in desktop chat to the kin "
                               "folder and its places\", or for a wake-up "
                               "delivered into the window (12 Dec 2026)."),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(),
        },
    ),

    Capability(
        key="tool_calls_switch",
        what="The person can choose whether tool calls are shown, here",
        why="\"I can't fix what I can't see\": with no switch, a surface "
            "either buries the chat in tool steps or hides what the kin did",
        markers=("show_tool_calls",),
        surfaces={
            "desktop": Present(markers="desktop_show_",
                               where="frame/chat_send_mixin.py"),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(note="a wake-up's tool steps follow the switch "
                                 "of the chat it posts to"),
        },
    ),

    Capability(
        key="used_footer",
        what="Names the tools a reply used, under it, with a switch",
        why="It's the one sign a model can't fake; Telegram had it, the main "
            "window and rooms didn't (22 Dec 2026)",
        markers=("tool_summary",),
        surfaces={
            "desktop": Present(markers="show_used",
                               where="frame/render_mixin.py"),
            "telegram": Present(),
            "discord": Present(),
            "cron": Present(note="as the place it posts to"),
        },
    ),

    Capability(
        key="recalled_footer",
        what="Names the memories a reply drew on, under it, with a switch",
        why="Without it, a kin drawing on the wrong note looks like a kin "
            "being odd",
        markers=("show_recall_summary",),
        surfaces={
            "desktop": Present(markers="show_recalled",
                               where="frame/render_mixin.py"),
            "telegram": Present(),
            "discord": Present(),
            "cron": NotHere("Its reply is posted with the tools line only; "
                            "the memories are in the kin's own record."),
        },
    ),

    Capability(
        key="block_lines_switch",
        what="The person is told what a reply block did (a message to another "
             "kin, a file saved, a park move), under a switch, here",
        why="A kin wrote to another kin with a block on Telegram: the kin was "
            "told, the person heard nothing (23 Nov 2026)",
        markers=("show_block_actions",),
        surfaces={
            "desktop": Present(markers="desktop_shows",
                               where="frame/chat_stream_mixin.py"),
            "telegram": Present(markers="_block_lines_on"),
            "discord": Present(markers="_block_lines_on"),
            "cron": Present(markers="_block_lines_for"),
        },
    ),

    Capability(
        key="operator_identity",
        what="Knows which person is the operator ('This is me')",
        why="Without it, sharing a conversation stood in for 'this is the "
            "operator', and someone shared with approved their own commands",
        markers=("_user_is_me",),
        surfaces={
            "desktop": NotHere(
                "The desktop is the operator, sitting at it; there is no "
                "one else to tell apart."),
            "telegram": Present(),
            "discord": NotHere(
                "On Discord a command that asks always asks on the desktop, "
                "and there's no /reset, so there's nothing for 'This is me' "
                "to unlock yet. If Discord grows either, this cell should "
                "flip and fail."),
            "cron": NotHere(
                "A wake-up talks to no one, so there is no person whose "
                "identity matters."),
        },
    ),
]


# ── rooms ──────────────────────────────────────────────────────────────
#
# Rooms got their own column on 12 Nov 2026. Kept as one block rather than
# spread through the list above, so a room's whole answer reads in one place;
# the loop at the bottom refuses to run if any capability is missing one.
#
# What rooms are, for the reasons below: the person and several kin in one
# conversation, at the desktop, in the main window. The person is present,
# chose every kin's tools, and has Stop. Replies arrive whole, on purpose
# (a reply that opens in another kin's voice is cut before it's shown, and
# live text would already have been read aloud).

ROOMS = {
    # Its own two switches, in the room's settings (23 Nov 2026).
    # The shared display checks the room's own switch (_shows_here).
    "tool_calls_switch": Present(markers="_on_tool_call_display"),
    "block_lines_switch": Present(markers="_room_shows"),
    "used_footer": Present(markers="show_used"),
    "recalled_footer": Present(markers="show_recalled"),
    # The same two switches as a group, through the one rule (21 Nov 2026).
    "sharing_switches": Present(markers="visible_rows"),
    # Since 21 Nov 2026 the person's messages in a room go through the
    # shared rule (person_row_text), like every surface, so whatever that
    # rule adds (who's fronting, any later mark) reaches rooms too.
    "own_person_marked": Present(markers="person_row_text"),
    # Each kin compacts for itself in a room, its own note (21 Nov 2026).
    "compaction_respected": Present(markers="view_after_compaction"),
    # Each kin compacts its own history in the room once it's past its
    # mark, note only (1 Dec 2026).
    "kin_compacts_itself": Present(markers="start_kin_led_compaction_of"),
    # A kin compacting its history in this room has its turn put off a
    # second at a time until the compaction is done (19 Dec 2026).
    "waits_out_compaction": Present(markers="_room_turn_waits_for_compaction"),
    "per_turn_recall": Present(),
    "memory_index_repair": Present(),
    "speaker_attribution": Present(
        note="Through the shared helper since 12 Nov 2026; it was a "
             "hand-built bracket of the same shape."),
    "tool_use_hint": Present(),
    "stable_prompt_window": NotHere(
        "As in the main window: the whole room conversation is held and the "
        "backend trims to fit. There's no separate store whose window could "
        "shift under the cache."),
    "reply_cleanup": Present(),
    "inline_thinking": Present(),
    "empty_reply_diagnostics": Present(),
    "intermediate_salvage": Present(),
    "roleplay_corrective": Present(
        markers="_maybe_log_tool_name_as_text",
        note="Since 12 Nov 2026 the note it leaves is kept with the kin's "
             "tool steps; it used to be written and then dropped."),
    "authoring_bridge": Present(
        markers="authoring_bridge_notes",
        note="Since 12 Nov 2026, through the shared turn_steering code, and "
             "the kin is told about the fence."),
    "toolless_memory": Present(
        markers="authoring_bridge_notes",
        note="authoring_bridge_notes hands a kin with no write tools to the "
             "memory-only path, as on Discord."),
    "read_nudge": Present(),
    "tool_history_persisted": Present(
        markers="tool_call_id",
        note="Since 12 Nov 2026: kept in the room's history tagged with the "
             "kin, read back to that kin only, with Tool history kept "
             "applied."),
    "stop_support": Present(),
    "commands": Present(
        markers="Continue room round", where="frame/menus_mixin.py",
        note="The Room and Chat menus: continue a round, edit a message, "
             "stop, and since 12 Nov 2026 regenerate the last kin's turn "
             "(_regen_room_turn)."),
    "message_coalescing": NotHere(
        "One send, when the person presses it, in the main window's message "
        "box. There is nothing to put back together."),
    "park_turn": Present(
        note="A whole turn, as in the main window, since 22 Dec 2026 "
             "(_room_park_move, park_keeper.play_turn); the next kin waits. "
             "It was one move, the rule for a group with strangers in it."),
    "dictation": Present(
        where="frame/status_voice_mixin.py::_transcribe_worker",
        note="The room uses the main window's message box, so dictation "
             "fills it the same way and sends to the room."),
    "inflight_visibility": Present(),
    "busy_notice": Present(
        markers="_own_background_on_the_model",
        where="frame/chat_stream_mixin.py",
        note="A room turn runs under the main window's watchdog, which "
             "holds off and says what has the model."),
    "reasoning_display": Present(
        markers=", reasoning:",
        note="A line under the reply, and in each message's menu."),
    "recall_legibility": Present(
        markers="_room_recall_used",
        note="Since 12 Nov 2026: the Activity line names the kin and how "
             "many memories it drew on, as the one-on-one line does."),
    "scheduled_wake_reaches_here": NotHere(
        "A wake-up belongs to one kin and lands in that kin's own chat. A "
        "room is a conversation the person starts and sits in."),
    "reach_out_delivery": NotHere(
        "A kin reaching out lands in its own desktop chat, a few clicks "
        "from any room, on the same screen. A room isn't a place someone "
        "waits to be found.",
        markers="room", where="reach_places.py"),
    "tool_gating": NotHere(
        "The person at the desktop chose each kin's tool list. As in the "
        "main window, that list is the gate."),
    "exec_approval": Present(
        markers="_wrap_exec_executor",
        note="The main window's own command approval, as in the main chat."),
    "webcam_approval": NotHere(
        "The person is at the desktop, in the window, as in the main chat; "
        "the asking exists for people somewhere else."),
    "image_attachments": Present(
        markers="_room_fit_images",
        note="Since 12 Nov 2026: Attach image works in a room. Each kin "
             "whose model can see gets the picture; the others are told one "
             "was shared. Take photo stays one-on-one."),
    "text_attachments": Present(
        markers="build_shared_context_block",
        note="Since 12 Nov 2026: a file named in the person's latest message "
             "(or put there by Share a document) reaches each kin for the "
             "round that answers it."),
    "distillation_tick": Present(
        note="Only when the room's 'Remember this room' is ticked; each kin "
             "counts its own turns."),
    "mid_reply_messages": NotHere(
        "The message box is closed while a kin is replying, as in the main "
        "window; the person has Stop, not a second message."),
    "per_reply_tool_cap": NotHere(
        "On purpose, as in the main window: the person is right there with "
        "Stop. The limit is for replies nobody is watching."),
    "long_reply_warning": NotHere(
        "The warning exists to reach the desktop from elsewhere. A room is "
        "on the desktop, being watched."),
    "per_person_settings": NotHere(
        "One person, the operator, at the desktop. There is no list of "
        "people to read settings for."),
    "fence_confinement": Present(note="As in the main window: only when the "
                                 "person's desktop switch is on (12 Dec "
                                 "2026)."),
    "operator_identity": NotHere(
        "The only person in a room is the operator, at the desktop; there "
        "is no one else to tell apart."),
}

for _cap in CAPABILITIES:
    if _cap.key not in ROOMS:
        raise KeyError(f"rooms: no answer for {_cap.key!r}. Every capability "
                       "needs one; add it to ROOMS.")
    _cap.surfaces["rooms"] = ROOMS[_cap.key]
