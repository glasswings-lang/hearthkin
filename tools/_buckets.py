# SPDX-License-Identifier: CC0-1.0

"""Tool access buckets for per-user gating in Telegram (and any future
multi-user surface).

The buckets are named tiers along a single risk axis (the sets below are
the source of truth; this is the shape):
  none  — kin can chat, can't trigger any tools
  read  — read-only / informational tools
  write — read + tools that modify files or save state
  full  — write + tools that can run commands, or change how the kin runs

The bucket decides whether a remote user can EVER call exec. What happens
when they do is stricter than on the desktop: a denylisted command is
refused; a command remembered for that user (or surface) runs; otherwise
it asks — in the chat on Telegram, on the operator's desktop for Discord.
The kin's `tool_trust` alone never skips that question remotely. It is
skipped only when the kin is `trusted` or `full` AND `remote_unattended_exec`
is on (Tool behaviour settings → "Run remote (Telegram/Discord) exec without
asking"). The desktop wrapper honours `full` as "no gating at all"; the
asymmetry is deliberate — the operator's local convenience setting should
not silently apply to requests that arrive over the internet.

Tools not in any bucket above are treated as `none`-equivalent (must be
explicitly listed in a future bucket if added). Same goes for tools
that aren't registered in the kin's tools.json — the effective tool
set is intersection of (kin's allowlist) ∩ (bucket's tool set), so a
kin that hasn't enabled `exec` in its tools.json never exposes exec
even to a `full`-bucket user.

Power users editing config JSON by hand can use a list of tool names
instead of a bucket name — `tools_for_bucket` accepts both.
"""

import tool_list

# Which tools each old level had, worked out from the one list of tools
# (tool_list.py, where each row says why it's at the level it is).
_READ = tool_list.up_to("read")
_WRITE = tool_list.up_to("write")
_FULL = tool_list.up_to("full")

# Bucket name → set of tool names.
BUCKETS = {
    "none": frozenset(),
    "read": _READ,
    "write": _WRITE,
    "full": _FULL,
}

# Public list, in escalation order, for UI dropdowns.
BUCKET_ORDER = ("none", "read", "write", "full")

# Tools deliberately kept OUT of every bucket — desktop-only by design, never
# drivable over a public bot surface. A tool in no bucket is silently dropped
# on Telegram; that's correct ONLY when it's intentional. List such tools here
# so the intent is explicit and recorded. tests/test_tool_buckets.py fails if a
# registered tool is neither bucketed NOR listed here — so forgetting to bucket
# a new tool (which is exactly how creature_park went invisible on Telegram for
# an evening) becomes a loud test failure instead of a silent mystery. Any tool
# whose blast radius is only acceptable on a single-user, physically-present
# surface belongs here rather than in a bucket.
#
# In no old LEVEL (since 17 Dec 2026 access is ticked per tool, and a person can
# be given these by ticking them; nobody has them unless ticked). Before then they
# were never given to anyone on a chat turn.
INTENTIONALLY_TELEGRAM_BLOCKED = tool_list.TICKED_ONLY

# One-line user-facing explainers for the Settings telegram UI.
def _named(names):
    return ", ".join(n for n in tool_list.TOOLS if n in names)


BUCKET_EXPLAINER = {
    "none": "Chat only. No tools can be triggered by this user.",
    "read": f"Read-only tools: {_named(_READ)}.",
    "write": f"Read tools, and the ones that save things: "
             f"{_named(_WRITE - _READ)}. use_webcam also has its own setting "
             "for each person (ask, auto or deny).",
    "full": f"All of those, and {_named(_FULL - _WRITE)}. Whether a command "
            "this person asks for runs straight away or asks you first is set "
            "below, per person. When it asks, it asks you, never them. "
            "Denylisted commands are always refused.",
}


def tools_for_bucket(bucket):
    """Return the set of tool names a given bucket allows.

    Accepts:
      - a bucket name string ('none' / 'read' / 'write' / 'full')
      - a list/tuple/set of explicit tool names (power-user custom list)
      - None or anything else → empty set (safe default)
    """
    if isinstance(bucket, str):
        return BUCKETS.get(bucket.strip().lower(), frozenset())
    if isinstance(bucket, (list, tuple, set, frozenset)):
        return frozenset(str(t) for t in bucket)
    return frozenset()


# Since 17 Dec 2026 a person's tool access is a ticked list of tools, the
# same list everywhere (the person: "We can and should use the same tools
# list everywhere. the presets are the confusing ones."). The level names
# above are kept only to read access saved before then; level_to_ticks turns
# one into its list. These say what a person may do, by the tools they have,
# where code used to ask for a level.
WRITING_TOOLS = frozenset({"write_file", "edit_file", "move_file", "note"})


def person_tools(value):
    """The tools a person's stored access allows: a list, or an old level."""
    return tools_for_bucket(value)


def can_write(value):
    """Their tools let the kin write files (was: Write or Full)."""
    return bool(person_tools(value) & WRITING_TOOLS)


def runs_commands(value):
    """Their tools include running commands (was: Full)."""
    return "exec" in person_tools(value)


def level_to_ticks(value, is_me=False):
    """Stored access as a sorted list of tool names. A list stays as it is.
    An old level becomes the tools it allowed; for a "This is me" person,
    message_kin too, which they had in their own direct message outside
    any level, so turning levels into ticks takes nothing away."""
    if isinstance(value, (list, tuple, set, frozenset)):
        return sorted({str(t) for t in value})
    ticks = set(tools_for_bucket(value))
    if is_me:
        ticks.add("message_kin")
    return sorted(ticks)


def speaker_tools(kin_allowlist, proactive_on, value, is_me=False):
    """The tools a turn gets for the person speaking: what the kin has
    (its Tools tab, plus reach_out and message_kin unless switched off
    there) that this person's ticks allow. One rule on every surface and
    in every place: a group no longer takes message_kin from its person."""
    # level_to_ticks, not person_tools: access still saved as a level reads
    # exactly as the one-time change at start would write it, so nothing
    # depends on that change having run.
    allowed = set(level_to_ticks(value, is_me))
    # reach_out and message_kin only for a kin that uses tools at all: a
    # kin with none (often a model that can't call them) is never sent into
    # a tool exchange; it writes to other kin with a ```to: block.
    if not kin_allowlist:
        return []
    have = list(kin_allowlist or [])
    have += [t for t in (proactive_on or ()) if t not in have]
    return [t for t in have if t in allowed]


def filter_tool_names(kin_allowlist, bucket):
    """Intersect the kin's enabled tools with the bucket's tool set.

    `kin_allowlist`: iterable of tool names from the kin's tools.json.
    `bucket`: string bucket name OR a list of explicit tool names.

    Returns a list (preserves order of kin_allowlist for stable schema
    ordering at the model side)."""
    allowed = tools_for_bucket(bucket)
    return [name for name in (kin_allowlist or []) if name in allowed]



def resolve_tool_call_cap(per_user, user_id, kin_default, is_operator=False):
    """How many tool calls one reply may run for this person. 0 = no limit.

    A number set for the person (or for "*", anyone) wins. Otherwise the
    operator's own surfaces are unlimited and everyone else gets the kin's
    "Most tool calls in one reply for other people" setting. Bad values in
    the settings fall through to the next rule rather than breaking a reply.
    """
    per_user = per_user if isinstance(per_user, dict) else {}
    for key in (str(user_id), "*"):
        if key in per_user:
            try:
                return max(0, int(per_user[key]))
            except (TypeError, ValueError):
                break
    if is_operator:
        return 0
    try:
        return max(0, int(kin_default))
    except (TypeError, ValueError):
        return 15


def parse_tool_call_cap(text):
    """The per-person field: blank means "use the kin's setting" (None);
    a whole number is the limit (0 = none). Anything else is None too, and
    the window says so before saving."""
    t = (text or "").strip()
    if not t:
        return None
    if t.isdigit():
        return int(t)
    return None


EXEC_APPROVAL_CHOICES = ("default", "ask", "auto")


def resolve_exec_approval(per_user, user_id, kin_cfg):
    """Does a shell command this person asks for on a remote surface run
    straight away ("auto") or wait for the operator's answer ("ask")?

    The person's own setting wins (Telegram and Discord person windows,
    stored as `user_exec_approval` under that surface). Without one, the
    kin-wide box decides, exactly as before: "Run remote commands without
    asking" on AND the kin trusted or full. One rule for both surfaces, so
    they can't drift apart again.
    """
    per_user = per_user if isinstance(per_user, dict) else {}
    for key in (str(user_id), "*"):
        v = per_user.get(key)
        if v in ("ask", "auto"):
            return v
    kin_cfg = kin_cfg if isinstance(kin_cfg, dict) else {}
    if (kin_cfg.get("remote_unattended_exec")
            and kin_cfg.get("tool_trust") in ("trusted", "full")):
        return "auto"
    return "ask"
