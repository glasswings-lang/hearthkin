# SPDX-License-Identifier: CC0-1.0

"""
chat_helpers — utilities for parsing streaming chunks, finding sentence
boundaries (for sentence-by-sentence painting), counting tokens
heuristically, and cleaning up small-model room replies that leak the
`[KinName]:` transcript format.

Extracted from hearthkin.pyw. Pure stdlib (`re` only). No model
calls, no I/O, no UI — just text manipulation.

The anti-impersonation helpers (strip_self_tag,
strip_trailing_other_speakers, _OTHER_SPEAKER_RE) are critical for
multi-kin room mode: small models routinely leak `[Name]:` prefixes
from the room's transcript-shaped history into their own replies.
The room loop tags this format on input by design; these cleanups
rip it back off on output. Don't simplify them away without thinking
about the room impersonation patterns they prevent.
"""

import datetime as _datetime
import re


def _where_kin_runs(kin):
    """("online", model) when the kin's model is on an online provider,
    ("ollama", machine name or "") when it's on Ollama, (None, "") when the
    kin's settings can't be read. Read from the kin's own settings, so the
    error line says what's true for THIS kin (24 Nov 2026: the lines used to
    talk about "the machine" to kin on an online provider)."""
    if not kin:
        return None, ""
    try:
        from kin_persistence import load_agent_config
        import llm_backend
        cfg = load_agent_config(kin) or {}
        model = str(cfg.get("model", "") or "")
        if not model:
            return None, ""
        if llm_backend.is_hosted_model(model):
            return "online", model
        return "ollama", str(cfg.get("ollama_host_name", "") or "")
    except Exception:
        return None, ""


def humanize_error(msg, *, kin=None, host=None, redact=False, runs=None):
    """Turn a raw backend error into a plain-language line a non-technical,
    screen-reader user can understand and act on. Known causes get a helpful
    sentence; unknown ones fall back to a trimmed copy of the real message so
    nothing is hidden — unless `redact` is set (group/guest surfaces where the
    raw text could leak file paths or provider bodies).

    The line depends on where THIS kin's model runs (`runs`: "online",
    "ollama", or None to look it up from the kin's settings): a kin on an
    online provider is never told about "the machine", and nothing claims a
    cause Hearthkin can't see. The person, 24 Nov 2026: "When these settings
    are going on, print this message.\""""
    s = str(msg or "").strip()
    low = s.lower()
    who = kin or "The kin"
    if runs is None:
        runs, machine = _where_kin_runs(kin)
        host = host or (machine if runs == "ollama" else None)
    where = f" on {host}" if host else ""
    if "model" in low and "not found" in low:
        if runs == "online":
            return (f"{who}'s provider says it has no model by that name. "
                    "Check the model in Kin settings.")
        if runs == "ollama":
            return (f"{who}'s Ollama{where} doesn't have that model. It may "
                    "not be downloaded there, or its name changed.")
        return f"{who}'s model wasn't found where it was asked for."
    # A READ timeout is NOT an unreachable machine, and must be checked before
    # the connection family below — the connection succeeded, the request was
    # accepted, and the server simply didn't answer in time. On a local model
    # that nearly always means another model is holding the machine, or a large
    # one is loading from cold. Reporting it as "is it on and reachable?" sends
    # someone to check a network that was fine the whole time, which is exactly
    # the wrong place to look and cost an afternoon once: the machine was up,
    # answering, and had 19 GB free while a pinned model refused to move.
    # Bare "connection timed out" stays with the unreachable family below,
    # because that one really is a machine you can't get to.
    if any(k in low for k in (
            "read timed out", "read timeout", "readtimeout",
            # How Python words it on a secure connection, so how every
            # online provider's timeout arrives. It used to fall through to
            # "Couldn't reach the provider", which sent someone looking for
            # a provider that was right there (22 Dec 2026).
            "read operation timed out")):
        if runs == "online":
            return (f"{who}'s provider took the request but didn't start "
                    "replying in time. Try again.")
        if runs == "ollama":
            return (f"{who}'s Ollama{where} took the request, but the model "
                    "didn't start replying in time. That happens if the "
                    "machine is busy with another model or loading a big "
                    "one. Try again.")
        return (f"{who}'s model took the request but didn't start replying "
                "in time. Try again.")
    if any(k in low for k in (
            "connection refused", "failed to establish", "max retries",
            "connection aborted", "cannot connect", "actively refused",
            "unreachable", "getaddrinfo", "name or service not known",
            "timed out", "timeout", "connection reset")):
        if runs == "online":
            return (f"Couldn't reach {who}'s provider. Check the internet "
                    "connection, or try again in a minute.")
        if runs == "ollama":
            return (f"Couldn't reach {who}'s Ollama{where}. Check that the "
                    "machine is on and Ollama is running.")
        return f"Couldn't reach {who}'s model."
    if "rate limit" in low or " 429" in low or "too many requests" in low or "retry-after" in low:
        return f"{who}'s provider is rate-limiting — too many requests. Give it a minute."
    if any(k in low for k in (
            "unauthorized", " 401", "invalid api key", "no api key",
            "authentication", "incorrect api key", "no auth credentials")):
        return (f"{who}'s provider rejected the API key (missing or invalid). "
                "Check it in File, Preferences, Connections, or for a "
                "provider you added, under Manage providers in the model "
                "browser.")
    if "context" in low and ("too large" in low or "maximum context" in low
            or "exceed" in low or "too long" in low):
        return (f"{who}'s request was too big for the model's context window. "
                "Lower the context size or shorten the conversation.")
    if "out of memory" in low or "oom " in low or "insufficient memory" in low:
        if runs == "online":
            return (f"{who}'s provider ran out of memory for this request. "
                    "A smaller context may help.")
        return (f"{who}'s machine{where} ran out of memory loading the "
                "model. Use a smaller model or a smaller context.")
    if redact:
        return f"{who} hit a problem — the details are logged for the operator."
    short = s if len(s) <= 200 else s[:200] + "…"
    return f"{who} hit an error: {short}"


def format_ts_prefix(ts):
    """Format a stored ISO-8601 timestamp into a "[YYYY-MM-DD HH:MM] " prefix
    suitable for prepending to message content the model will read.

    Returns "" when ts is missing or unparseable, so callers can safely do
    `format_ts_prefix(msg.get("ts")) + content`. The prefix grounds the kin
    in real time — without it, every message in the model's context window
    is timeless even though the user UI shows the timestamp on every turn.
    """
    if not ts or not isinstance(ts, str):
        return ""
    try:
        dt = _datetime.datetime.fromisoformat(ts)
    except Exception:
        return ""
    return f"[{dt.strftime('%Y-%m-%d %H:%M')}] "


# A stored attribution that already carries its own brackets. Importers
# used to bake them in (`"[SpeakerOne]"`) while live Telegram capture stored
# the name bare (`"SpeakerOne (@speakerone)"`), and both feed readers that add a
# bracket themselves — so imported turns reached the model as
# "[[SpeakerOne]] text", a shape that appears nowhere else in a kin's context.
# Tolerated on the read side rather than fixed only at the source,
# because the bracketed form is already sitting in people's kin folders.
_WRAPPED_ATTRIBUTION_RE = re.compile(r'^\s*\[\s*(.*?)\s*\]\s*$', re.DOTALL)


def app_user_name():
    """The person's own name from Preferences, or "". Read fresh each time
    (the bots run beside the window that edits it); never raises."""
    try:
        import json
        from kin_persistence import CONFIG_FILE
        with open(CONFIG_FILE, encoding="utf-8") as fh:
            return str((json.load(fh) or {}).get("user_name") or "").strip()
    except Exception:
        return ""


def room_stop_guard(other_names, human_name):
    """The stop words that end a kin's room turn when it starts writing
    someone else's: a new line opening with a year (every stored turn starts
    "[2026-11-22 07:40] ...") or with another speaker's name ("[Kimi").

    Never a bare "\\n[", which was the guard until 22 Nov 2026: it also cut
    every kin that writes its actions in square brackets at its second
    bracketed paragraph. At most four, the most some hosted providers take;
    the year line comes first so it is never the one dropped."""
    guard = ["\n[20"]
    for name in list(other_names or []) + [human_name]:
        name = str(name or "").strip()
        stop = f"\n[{name}"
        if name and stop not in guard:
            guard.append(stop)
    return guard[:4]


def speaker_attribution_prefix(attribution):
    """Format a stored sender attribution as the "[Name] " prefix that goes
    in front of a user turn's content. Returns "" when there's no
    attribution, so callers can do
    `format_ts_prefix(ts) + speaker_attribution_prefix(a) + content`.

    THE MISSING COLON IS THE POINT. "[Name]: text" is a speaker-turn token
    — models pattern-match it and start producing other people's turns.
    "[Name] text" is not. Every surface that names a speaker to a model
    goes through here so no new call site can reintroduce the colon shape
    by hand; a stored value that ends in one gets it trimmed.

    Names arrive from third-party exports and from whatever a Telegram
    user calls themselves, so the result is sanitized — a display name
    containing newlines would otherwise break the prompt's framing from
    inside the bracket."""
    if not attribution or not isinstance(attribution, str):
        return ""
    name = attribution.strip()
    # Unwrap however many bracket layers a legacy row accumulated.
    while True:
        m = _WRAPPED_ATTRIBUTION_RE.match(name)
        if not m or not m.group(1).strip():
            break
        name = m.group(1).strip()
    name = name.rstrip(':').strip()
    if not name:
        return ""
    from kin_persistence import sanitize_for_prompt_literal
    name = sanitize_for_prompt_literal(name).strip()
    return f"[{name}] " if name else ""


def _extract_chunk_content(chunk):
    """Pull the assistant content delta from a streaming chunk.

    Handles three shapes:
      - llm_backend.Chunk (has .content directly)
      - Ollama dict shape ({"message": {"content": "..."}})
      - Ollama Pydantic shape (chunk.message.content)
    """
    if chunk is None:
        return ""
    # New llm_backend.Chunk shape: content is a direct attribute
    direct = getattr(chunk, "content", None)
    if isinstance(direct, str) and not hasattr(chunk, "message"):
        return direct
    try:
        if isinstance(chunk, dict):
            msg = chunk.get("message")
        else:
            msg = getattr(chunk, "message", None)
        if msg is None:
            return ""
        if isinstance(msg, dict):
            return msg.get("content") or ""
        return getattr(msg, "content", "") or ""
    except Exception:
        return ""


def _extract_chunk_thinking(chunk):
    """Pull the reasoning delta from a streaming chunk, if any.

    Handles llm_backend.Chunk (.thinking attribute) AND Ollama shapes.
    Returns '' when the model doesn't support thinking or hasn't emitted any yet.
    """
    if chunk is None:
        return ""
    # New llm_backend.Chunk shape: thinking is a direct attribute
    direct = getattr(chunk, "thinking", None)
    if isinstance(direct, str) and not hasattr(chunk, "message"):
        return direct
    try:
        if isinstance(chunk, dict):
            msg = chunk.get("message")
        else:
            msg = getattr(chunk, "message", None)
        if msg is None:
            return ""
        if isinstance(msg, dict):
            return msg.get("thinking") or ""
        return getattr(msg, "thinking", "") or ""
    except Exception:
        return ""


# Sentence boundary: end-of-sentence punctuation (optionally followed by
# closing quotes/brackets) plus whitespace, OR any newline. Used to paint
# streamed text in coherent units — sentences instead of individual tokens.
# Per-token painting floods NVDA with text-changed events; per-reply painting
# means the whole answer arrives in one chunk. Sentence-by-sentence is the
# middle ground.
_SENTENCE_BOUNDARY = re.compile(r'[.!?]+["\'\)\]]*\s|\n')


def _last_sentence_end(text, start):
    """Return the index just past the last sentence-end at or after `start`,
    or None if no complete sentence has finished yet in text[start:]."""
    last = None
    for m in _SENTENCE_BOUNDARY.finditer(text, start):
        last = m.end()
    return last


def estimate_tokens(text):
    """Rough estimate: ~4 chars per token. Good enough for a budget gauge."""
    return max(0, len(text or "") // 4)


# Per-provider rough averages for one image attachment, in input tokens.
# Sources: each provider's published image-tokenization rules at standard
# photo-ish sizes (~1080p). These are estimates, not commitments — the
# estimator's job is "don't lie about how full context is", not "predict
# cost to the penny". For accurate cost figures use usage.log, which
# records the provider-reported prompt_tokens (no estimation).
#
#   Anthropic (Claude): width*height/750, capped 1568px short side.
#     A typical photo lands around 1500 tokens.
#   OpenAI (GPT-4o, o-series): 85 base + 170 per 512x512 tile in high
#     detail. A typical 1024x1024 photo ≈ 765; up to ~1500 at higher res.
#   Google (Gemini): 258 tokens flat per image regardless of size.
#   Meta llama-3.2-vision: chunked similar to Anthropic.
#   Ollama local (llava, gemma3, qwen2-vl, moondream, bakllava etc.):
#     varies per model; 600 is a safe middle ground across the family.
_IMAGE_TOKEN_TABLE = {
    "anthropic": 1500,
    "openai": 1100,
    "google": 258,
    "meta-llama": 1100,
    "meta": 1100,
    "x-ai": 1100,
    "mistralai": 900,
    "qwen": 700,
}
_OLLAMA_IMAGE_TOKENS_DEFAULT = 600
_UNKNOWN_PROVIDER_IMAGE_TOKENS = 1000


def estimate_image_tokens(model):
    """Return the rough input-token cost of attaching one image when
    talking to `model`. Provider-aware via the _IMAGE_TOKEN_TABLE
    above; Ollama models (no `openrouter/` prefix) get the local-
    vision-family default; unrecognized OR providers get a
    conservative-ish default.

    Used by `estimate_message_tokens` and the % cap display. Numbers
    are rough — see the table's comment for sources."""
    if not model or not isinstance(model, str):
        return _UNKNOWN_PROVIDER_IMAGE_TOKENS
    # Lazy: llm_backend imports this module at load time.
    from llm_backend import split_provider_model
    hosted_by, rest = split_provider_model(model)
    if hosted_by:
        m = rest.lower()
        # `family/name` form — the model family is the first segment.
        provider = m.split("/", 1)[0] if "/" in m else m
        return _IMAGE_TOKEN_TABLE.get(provider, _UNKNOWN_PROVIDER_IMAGE_TOKENS)
    # No provider prefix → local Ollama. Family-level prefixes
    # (llava-, gemma3, qwen2-vl-, moondream, bakllava-) are too
    # varied to enumerate; a single default is the practical answer.
    return _OLLAMA_IMAGE_TOKENS_DEFAULT


def estimate_message_tokens(msg, model=None):
    """Per-message token estimate that accounts for image attachments.

    Returns the sum of `estimate_tokens(content)` plus per-attachment
    image tokens (provider-aware via `estimate_image_tokens`). For
    messages without attachments — or when `model` is unknown — this
    behaves identically to text-only counting.

    Use this in % cap displays and "context usage" gauges so an
    image-heavy chat doesn't read as 3% when it's actually filling
    the window. The chat() path's own `usage` field (returned by
    every provider) is still the authoritative post-call number;
    this is the pre-call estimate."""
    if not isinstance(msg, dict):
        return 0
    text = msg.get("content")
    tokens = estimate_tokens(text) if isinstance(text, str) else 0
    atts = msg.get("attachments")
    if isinstance(atts, list) and atts:
        per_image = estimate_image_tokens(model)
        tokens += len(atts) * per_image
    return tokens


# Inline-thinking tag patterns. Some models (Anthropic Haiku 4.5 inline,
# certain MiMo / R1 distill variants) emit reasoning as XML markup in the
# `content` field instead of via the structured reasoning channel. These
# regexes catch both `<thinking>...</thinking>` and `<think>...</think>`,
# case-insensitive, with tolerant whitespace inside the tag.
_INLINE_THINKING_OPEN_RE = re.compile(r'<\s*think(?:ing)?\s*>', re.IGNORECASE)
_INLINE_THINKING_CLOSE_RE = re.compile(r'<\s*/\s*think(?:ing)?\s*>', re.IGNORECASE)

# Markdown code-region detection so a kin quoting the markup as an example
# (e.g. "I noticed `<thinking>foo</thinking>` markup leaking") doesn't have
# its example eaten by the extractor. Fenced blocks (``` ... ```) take
# precedence; inline single-backtick spans are matched outside fences.
_CODE_FENCE_RE = re.compile(r'```.*?```', re.DOTALL)
_INLINE_CODE_RE = re.compile(r'`[^`\n]+?`')


def _code_region_spans(text):
    """Return (start, end) spans in `text` that are inside markdown code
    fences or inline single-backtick code. Extraction skips these so
    examples / quoted markup pass through untouched."""
    spans = []
    for m in _CODE_FENCE_RE.finditer(text):
        spans.append((m.start(), m.end()))
    for m in _INLINE_CODE_RE.finditer(text):
        s, e = m.start(), m.end()
        if any(fs <= s and e <= fe for fs, fe in spans):
            continue
        spans.append((s, e))
    return spans


def _pos_in_spans(pos, spans):
    return any(s <= pos < e for s, e in spans)


_LIVE_TOOL_OPEN_RE = re.compile(r'<\s*tool_call\b', re.IGNORECASE)


def live_visible(text):
    """What of a reply still streaming should show: reasoning written inside
    the reply (<thinking>/<think>) and tool-call markup taken out, and
    everything from an unfinished opening tag onward held back until it
    closes. So a live message only ever grows and never shows the markup the
    finished reply won't have. Telegram's and Discord's live messages
    showed both (audit, 20 Nov 2026). Never raises."""
    try:
        t, _ = extract_inline_thinking(text or "", "")
        m = _INLINE_THINKING_OPEN_RE.search(t)
        if m:
            t = t[:m.start()]
        try:
            import llm_backend
            t = llm_backend._strip_extracted_tool_calls(t)
        except Exception:
            pass
        m = _LIVE_TOOL_OPEN_RE.search(t)
        if m:
            t = t[:m.start()]
        # A tag still being typed ("<thi") would show, then vanish once it
        # completed: hold back from a "<" that hasn't closed yet. The finished
        # reply shows it if it turns out to be plain text.
        lt = t.rfind("<")
        if lt != -1 and ">" not in t[lt:]:
            t = t[:lt]
        return t
    except Exception:
        return text or ""


def thinking_to_save(thinking, cfg):
    """The reasoning to keep with a reply, as the desktop keeps it: trimmed
    to the kin's think_max_chars (0 = no limit), "" if there was none.
    Whether it's fed back next turn is feed_thinking's job, read where the
    history is built. Telegram and Discord threw it away, so feed_thinking
    and recent_thinking did nothing there (21 Nov 2026)."""
    t = (thinking or "").strip()
    if not t:
        return ""
    try:
        cap = int((cfg or {}).get("think_max_chars", 1200) or 0)
    except (TypeError, ValueError):
        cap = 1200
    if cap > 0 and len(t) > cap:
        t = t[:cap] + "\n... [reasoning truncated]"
    return t


_PLACE_KINDS = {"telegram": "Telegram group", "discord": "Discord channel"}


def place_note(app, label):
    """The line added to the kin's instructions for a shared place, and only
    for the place this message came from: "You are participating in a
    Telegram group called X" / "...a Discord channel called X". Nothing for
    a direct message or the desktop. One builder for every app, so a new
    place can't make the others' instructions longer (21 Nov 2026; Discord
    channels never said where the kin was)."""
    kind = _PLACE_KINDS.get(app)
    if not kind:
        return ""
    try:
        from kin_persistence import sanitize_for_prompt_literal
        label = sanitize_for_prompt_literal(str(label or ""))
    except Exception:
        label = " ".join(str(label or "").split())
    if not label:
        return ""
    return f'\n\nYou are participating in a {kind} called "{label}".'


def discord_reply_cap(cfg):
    """Discord's reply-length cap in tokens: the Discord tab's own setting
    (discord.reply_token_cap), else Telegram's, which Discord used to share,
    else 900."""
    for v in (((cfg or {}).get("discord") or {}).get("reply_token_cap"),
              (cfg or {}).get("telegram_token_cap"), 900):
        try:
            if v is not None and int(v) > 0:
                return int(v)
        except (TypeError, ValueError):
            continue
    return 900


def tool_summary_footer(added_turns, section):
    """The small "_used: tool1, tool2_" line at the end of a reply on
    Telegram and Discord, naming the tools that really ran this turn, in
    the order they first ran. It's the one signal a model can't fake (a
    model's own "_used:" line is stripped before this is added). Off when
    the app's settings section has show_tool_summary False; "" when no
    tool ran. Shared since 21 Nov 2026; Discord had none."""
    if not (section or {}).get("show_tool_summary", True):
        return ""
    seen = []
    for turn in (added_turns or []):
        if not isinstance(turn, dict) or turn.get("role") != "assistant":
            continue
        for tc in (turn.get("tool_calls") or []):
            fn = (tc or {}).get("function") if isinstance(tc, dict) else None
            name = fn.get("name") if isinstance(fn, dict) else None
            if name and name not in seen:
                seen.append(name)
    if not seen:
        return ""
    return "\n\n_used: " + ", ".join(seen) + "_"


class ProgressPing:
    """A "still working" message during a long, quiet tool run, on Telegram
    and Discord: every `interval` seconds (0 = never) while the per-call
    lines are off, naming how long and which tools so far. Each ping is a
    new message, never an edit. Shared since 21 Nov 2026; Discord had none,
    so a long tool run there looked like a hang."""

    def __init__(self, interval, send, now=None):
        import time as _t
        self._now = now or _t.monotonic
        try:
            self.interval = int(interval)
        except (TypeError, ValueError):
            self.interval = 90
        self.send = send
        self.started = self.last = self._now()
        self.count = 0
        self.names = []

    def called(self, name, may_ping=True):
        """Count a tool call; ping if it's been long enough and `may_ping`
        (False while per-call lines are showing, or for a failed call that
        has its own line)."""
        self.count += 1
        if name and name not in self.names:
            self.names.append(name)
        if self.interval <= 0 or not may_ping:
            return
        now = self._now()
        if now - self.last < self.interval:
            return
        self.last = now
        el = int(now - self.started)
        when = f"{el // 60}m {el % 60}s" if el >= 60 else f"{el}s"
        try:
            self.send(f"⏳ still working ({when}, {self.count} tool calls): "
                      + (", ".join(self.names) or "—"))
        except Exception:
            pass


def is_stop_word(text):
    """True when a whole message means "stop the reply": /stop or /cancel
    (with or without a bot name after @, or ! instead of /, anything after
    it ignored, as Telegram always did), or the bare
    word stop or cancel on its own, punctuation allowed ("Stop!"). A longer
    message that merely contains "stop" is not one. The one list for
    Telegram and Discord (21 Nov 2026): Discord's missed "Stop!", "stop."
    and "!cancel"."""
    t = (text or "").strip().lower()
    if not t:
        return False
    if t[0] in "/!":
        t = t[1:].split(maxsplit=1)[0] if len(t) > 1 else ""
        t = t.split("@", 1)[0]
    else:
        t = t.strip(" .!?")
    return t in ("stop", "cancel")


# A reply that stopped at the kin's reply-length cap (llm_backend
# take_cut_off). The person sees this line after it; the kin is left
# cut_off_note_row. One wording for every surface (21 Nov 2026).
CUT_OFF_LINE = "(Cut off: this reply reached its length limit.)"


def cut_off_note_row(kin, ts=None, room=False):
    """The note left in the kin's history after a cut-off reply. In a room
    it's in the third person, since every kin there reads it."""
    from kin_persistence import load_app_prompt, now_iso
    if room:
        text = load_app_prompt("cut_off_note_room", kin).replace(
            "{speaker}", str(kin))
    else:
        text = load_app_prompt("cut_off_note", kin)
    return {"role": "system", "content": text, "ts": ts or now_iso()}


def take_cut_off():
    """Whether the reply just finished on this thread hit its length cap.
    Ask once, on the thread that ran the reply, straight after the model
    call. Never raises."""
    try:
        import llm_backend
        return llm_backend.take_cut_off()
    except Exception:
        return False


def utf16_len(text):
    """Length in UTF-16 code units: how Telegram counts, and never less than
    a plain character count, so it's the cautious count for Discord too
    (whose docs don't say how they count). An emoji is two."""
    return len((text or "").encode("utf-16-le")) // 2


def split_for_limit(text, limit):
    """Split `text` into pieces of at most `limit` UTF-16 units, for an app
    with a per-message ceiling (Telegram 4096, Discord 2000). Breaks at the
    last line break in the second half of the piece, else the last space,
    else at the limit itself, and never inside a character. The one splitter
    for both apps (21 Nov 2026): Telegram cut every 4000 characters even
    mid-word, Discord counted characters plainly so an emoji-heavy piece
    could be refused, and both did it their own way."""
    out = []
    rest = text or ""
    while rest:
        if utf16_len(rest) <= limit:
            out.append(rest)
            break
        # The most whole characters that fit.
        n, used = 0, 0
        for ch in rest:
            w = 2 if ord(ch) > 0xFFFF else 1
            if used + w > limit:
                break
            used += w
            n += 1
        head = rest[:n]
        cut = head.rfind('\n')
        if cut < n // 2:
            cut = max(head.rfind(" "), head.rfind('\t'))
            if cut < n // 2:
                cut = n
        piece = rest[:cut].rstrip()
        rest = rest[cut:].lstrip()
        if piece:
            out.append(piece)
    return out


def extract_inline_thinking(content, existing_thinking=""):
    """Pull `<thinking>...</thinking>` / `<think>...</think>` blocks out
    of `content` and merge them into `existing_thinking`. Returns
    (cleaned_content, merged_thinking).

    Some models emit reasoning as XML markup inline in their reply
    content rather than via the structured reasoning channel (Anthropic
    Haiku 4.5 inline-tagging, certain MiMo / R1 distill variants). This
    function normalizes both shapes: after extraction, the structured
    `thinking` field looks the same whether the model used the channel
    correctly or leaked into content. `show_thinking` display filtering,
    `feed_thinking` history insertion, and the `recent_thinking` tool
    all keep working without any of them needing model-aware special-
    casing — they just see a populated structured field either way.

    Edge cases:
      - Blocks inside markdown code fences / inline backticks are
        preserved (a kin quoting the markup as an example passes
        through untouched).
      - Unclosed `<thinking>` opener at end of reply (truncated mid-
        thought): everything after the orphan opener is treated as
        reasoning.
      - Multiple blocks per reply are concatenated with blank lines.
      - `existing_thinking` is APPENDED to, never replaced — a model
        that uses both the structured channel AND leaks inline keeps
        both. Pre-existing thinking + new extracted blocks merge."""
    if not content or not isinstance(content, str):
        return content, (existing_thinking or "")

    code_spans = _code_region_spans(content)
    extracted_blocks = []
    out_parts = []
    pos = 0
    while pos < len(content):
        m = _INLINE_THINKING_OPEN_RE.search(content, pos)
        if not m:
            out_parts.append(content[pos:])
            break
        if _pos_in_spans(m.start(), code_spans):
            # Opener is inside a code region — preserve it and keep scanning.
            out_parts.append(content[pos:m.end()])
            pos = m.end()
            continue
        # Keep prose up to the opener.
        out_parts.append(content[pos:m.start()])
        # Find the matching close, skipping closers that fall inside code.
        close_pos = m.end()
        close_match = None
        while True:
            cm = _INLINE_THINKING_CLOSE_RE.search(content, close_pos)
            if cm is None:
                break
            if _pos_in_spans(cm.start(), code_spans):
                close_pos = cm.end()
                continue
            close_match = cm
            break
        if close_match is None:
            # Unclosed opener: the tail after it is the reasoning.
            tail = content[m.end():].strip()
            if tail:
                extracted_blocks.append(tail)
            pos = len(content)
        else:
            block = content[m.end():close_match.start()].strip()
            if block:
                extracted_blocks.append(block)
            pos = close_match.end()

    new_content = "".join(out_parts)
    # Collapse triple-blank-line gaps left by removed blocks.
    new_content = re.sub(r'\n{3,}', '\n\n', new_content).strip()

    if not extracted_blocks:
        return new_content, (existing_thinking or "")

    new_thinking_chunk = "\n\n".join(extracted_blocks)
    base = (existing_thinking or "").rstrip()
    if base:
        merged = base + "\n\n" + new_thinking_chunk
    else:
        merged = new_thinking_chunk
    return new_content, merged


def strip_self_tag(text, kin_name):
    """Remove leading '[KinName]:' or '[KinName] :' from a reply.

    Small-model rooms tend to leak the bracket-tag format from history into
    their own replies. We instructed the model not to do this in the system
    prompt, but enforcement-as-cleanup is more reliable than enforcement-as-
    prompting on local models."""
    if not text or not kin_name:
        return text
    pattern = re.compile(
        rf'^\s*\[\s*{re.escape(kin_name)}\s*\]\s*:\s*',
        re.IGNORECASE,
    )
    return pattern.sub('', text, count=1)


_LEADING_TS_RE = re.compile(
    r'^\s*\[\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2}(:\d{2})?\]\s*'
)


def strip_self_timestamp(text):
    """Strip a leading "[YYYY-MM-DD HH:MM]" (or "[YYYY-MM-DD HH:MM:SS]")
    timestamp prefix from a model's reply, looping if multiple prefixes
    are stacked.

    Hearthkin injects `[YYYY-MM-DD HH:MM] ` onto user / assistant turns
    before sending them to the model (see chat_helpers.format_ts_prefix).
    The kin sees its own prior replies in that shape and tends to
    continue the pattern in its own output — emitting e.g.
    `[2026-05-18 07:19] hello`, or sometimes `[2026-05-18 07:19]
    [2026-05-18 07:18] hello` stacking its reply-time prefix on top of
    a reference to the user's send-time. Telegram and the desktop chat
    display already render a timestamp in each block's header, so an
    echoed prefix is visible duplication.

    Strip only the LEADING run of prefixes. Mid-message references like
    "you said at [2026-05-18 07:09] that..." are legitimate quoting and
    should pass through unchanged."""
    if not text:
        return text
    while True:
        new_text = _LEADING_TS_RE.sub('', text, count=1)
        if new_text == text:
            return text
        text = new_text


# Two narrow guards keep reference-style markdown link definitions
# (`\n[1]: https://example.com`) from being read as a speaker tag and
# truncating everything after them:
#   - `(?!\d+\s*\])` — purely-numeric bracket contents aren't names
#   - `(?!\s*https?://)` — `]: http(s)://` is a link definition, not
#     speech (a real kin turn opening with a bare URL after the tag
#     would be sliced by the stop-sequence/stream path anyway)
_OTHER_SPEAKER_RE = re.compile(
    r'\n\s*\[\s*(?!\d+\s*\])[^\[\]\n]{1,40}\s*\]\s*:(?!\s*https?://)'
)

_LEADING_SPEAKER_RE = re.compile(r'^\s*\[\s*[^\[\]\n]{1,40}\s*\]\s*:\s*')

# Same idea WITHOUT the required colon. Every other stripper in this file
# needs `]:` — which was fine while the only speaker labels a model ever
# saw were colon-shaped. Attributed surfaces feed it "[SpeakerOne] text", so a
# model imitating THAT produces a tag nothing here would have caught.
# Deliberately not anchored to a name pattern: see strip_leading_named_speaker.
_LEADING_BARE_TAG_RE = re.compile(r'^\s*\[\s*([^\[\]\n]{1,60}?)\s*\]\s*:?\s*')


def strip_leading_named_speaker(text, known_speakers):
    """Strip a leading '[Name] ' from a reply when Name is somebody actually
    present in this conversation. Returns (text, stripped).

    Why this needs the caller to supply names, rather than matching any
    bracket: a kin legitimately opens replies with bracketed text. Emotes
    ("[laughs] yeah, that one"), asides, park narration. A blind
    strip-anything-in-brackets rule would eat those, and silently — the
    failure mode would be kin losing the first few words of their own
    replies with nothing to show why. Matching only against names the
    harness itself put in front of the model this turn has no false
    positives by construction: if the kin wasn't shown that name, it can't
    be echoing that name back.

    `known_speakers` should be the OTHER people in the conversation, not
    the kin. A kin echoing its own name back is benign (strip_self_tag
    handles the colon form) and shouldn't be reported as impersonation."""
    if not text or not known_speakers:
        return text, False
    known = {str(n).strip().casefold().rstrip(':').strip()
             for n in known_speakers if str(n).strip()}
    known.discard("")
    if not known:
        return text, False
    stripped = False
    while True:
        m = _LEADING_BARE_TAG_RE.match(text)
        if not m:
            break
        name = m.group(1).strip().rstrip(':').strip().casefold()
        if name not in known:
            break
        text = text[m.end():]
        stripped = True
    return text, stripped


def strip_leading_speaker_tag(text):
    """Strip a leading '[Name]:' prefix from a reply, looping if the
    model stacked multiple ('[SpeakerNine]: [Jade]: hello' → 'hello').

    Different from strip_self_tag, which only handles the kin's OWN
    name. This handles any bracketed-name tag at the very start of the
    reply, which is the most common impersonation shape we see when
    the model opens by speaking AS another kin. Neither the '\\n['
    stop sequence (no preceding newline at start of reply) nor
    strip_trailing_other_speakers (regex requires '\\n' prefix) catches
    this case — they only catch impersonation that starts on a new
    line MID-reply. The bug ate a kin's room turns repeatedly: the
    model would open with [SpeakerNine]: or [Jade]: and the resulting
    reply would be entirely in another kin's voice with no cleanup
    applied.

    Run this AFTER strip_self_tag (which removes the kin's own name
    prefix) so this catches only foreign-name prefixes that survived."""
    if not text:
        return text
    while True:
        new_text = _LEADING_SPEAKER_RE.sub('', text, count=1)
        if new_text == text:
            return text
        text = new_text


def strip_trailing_other_speakers(text):
    """Cut everything from the first '\\n[Name]:' onward.

    When a model writes past its own turn and starts a fake transcript of
    other speakers (real kin or invented), the bleed always opens with a
    bracketed name on its own line. Pairs with the '\\n[' stop sequence —
    catches anything that survives streaming. NOTE: this does NOT catch
    a leading-of-reply '[Name]:' — that case is handled by
    strip_leading_speaker_tag, which runs before this. The two together
    cover both impersonation entry points."""
    if not text:
        return text
    m = _OTHER_SPEAKER_RE.search(text)
    if m:
        return text[:m.start()].rstrip()
    return text


def speakers_shown(rows, also=(), kin_cfg=None, from_text=True):
    """The other speakers' names a kin was shown in `rows`: each row's
    speaker / sender fields, and a "[Name] " bracket opening a person's
    message (after an optional "[time] "). What clean_kin_reply needs as
    known_speakers to catch a reply that opens as one of them; rooms,
    Discord and wake-ups never passed it (audit, 20 Nov 2026). Never
    raises."""
    import re as _re
    names = set()
    pat = _re.compile(r"^(?:\[\d{4}-\d\d-\d\d[^\]]*\]\s*)?\[([^\]\n]{1,80})\]\s")
    try:
        for r in rows or []:
            if not isinstance(r, dict):
                continue
            for key in ("speaker", "sender_attribution", "sender_name"):
                v = str(r.get(key) or "").strip()
                if v:
                    names.add(v)
            if r.get("role") == "user":
                # `from_text`: also take a "[Name] " opening the stored words
                # (the apps' rows). The desktop passes False: there the words
                # are the person's own, and "[whispers] ..." is an emote, not
                # a speaker, so a reply opening the same way is left alone.
                m = pat.match(str(r.get("content") or "")) if from_text else None
                if m:
                    names.add(m.group(1).strip())
                # The label exactly as the kin was shown it: the name given
                # in Hearthkin, the your-person mark, who was fronting. The
                # raw sender fields alone missed every marked label, so a
                # reply echoing "[Sam, your person, Juniper fronting]" got
                # through (21 Nov 2026).
                shown, _ = row_speaker(r, kin_cfg)
                if shown:
                    names.add(shown)
        for n in also or ():
            if str(n or "").strip():
                names.add(str(n).strip())
    except Exception:
        pass
    return names


# The very oldest stored rows carried their speaker baked into the words as
# "[Name]: words". Read back as a name rather than words.
LEGACY_SENDER_RE = re.compile(r'^\[([^\[\]\n]{1,40})\]:\s*')
# The "(said in ...) " visible_rows puts in front of a row from elsewhere.
_SAID_IN_RE = re.compile(r'^\(said in [^)\n]{1,160}\) ')


def _row_surface(row, surface=None):
    """Which bot a stored row came through: its source tag decides, and
    `surface` is the answer for a bot's own history, whose rows carry none."""
    src = str((row or {}).get("source") or "")
    if src.startswith("telegram"):
        return "telegram"
    if src.startswith("discord:"):
        return "discord"
    if src:
        return None
    return surface


def row_speaker(row, kin_cfg=None, surface=None):
    """(name, words) for a stored message from a person: who said it, as the
    kin is shown them, and their words without any name baked in.

    The ONE place a stored row's speaker is worked out, for every surface.
    Names are kept apart from the words when a message is stored (the
    account ID and the name it had then); the name the person gave them in
    Hearthkin wins, and the "your person" / "not your person" mark is added
    by account (tools/_person_settings.mark_own_person). Done when read, so
    a later label or a later "This is me" applies to old messages too. A row
    stored by another bot uses that bot's labels and marks.

    `surface`: "telegram" or "discord" for a bot's own history, whose rows
    carry no source tag. Never raises."""
    try:
        row = row if isinstance(row, dict) else {}
        words = row.get("content")
        words = words if isinstance(words, str) else ""
        surf = _row_surface(row, surface)
        section = ((kin_cfg or {}).get(surf) if surf else None)
        section = section if isinstance(section, dict) else None
        sid = row.get("sender_id")
        name = ""
        if section is not None and sid is not None:
            from tools._person_settings import _setting, store_key
            labels = section.get(store_key(_setting("label"), surf)) or {}
            if isinstance(labels, dict):
                name = str(labels.get(str(sid)) or "").strip()
        name = (name or str(row.get("sender_attribution") or "").strip()
                or str(row.get("sender_name") or "").strip())
        said_in = ""
        m = _SAID_IN_RE.match(words)
        if m:
            said_in, words = m.group(0), words[m.end():]
        m = LEGACY_SENDER_RE.match(words)
        if m:
            if not name:
                name = m.group(1).strip()
            words = words[m.end():]
        if section is not None and sid is not None:
            from tools._person_settings import mark_own_person
            name = mark_own_person(name, sid, section, surf,
                                   (app_user_name(),))
        # Who's fronting, stamped when the message was saved (fronting.py),
        # shown beside the name. Only the person's own account or the
        # desktop ever gets a stamp.
        fr = str(row.get("fronting") or "").strip()
        if fr:
            name = f"{name}, {fr} fronting" if name else f"{fr} fronting"
        return name, said_in + words
    except Exception:
        c = (row or {}).get("content") if isinstance(row, dict) else ""
        return "", c if isinstance(c, str) else ""


def person_row_text(row, kin_cfg=None, surface=None):
    """(text, name): a stored message from a person as a model reads it,
    "[time] [Name] words", the same on every surface, and the name shown
    ("" for none). See row_speaker."""
    name, words = row_speaker(row, kin_cfg, surface)
    ts = format_ts_prefix((row or {}).get("ts") if isinstance(row, dict)
                          else None)
    return ts + speaker_attribution_prefix(name) + words, name


def clean_kin_reply(text, kin_name, known_speakers=None):
    """Run the full anti-impersonation chain in the only order that works.

    Returns (cleaned_text, impersonated). `impersonated` is True when a
    FOREIGN speaker tag was stripped from the head of the reply — i.e. the
    model opened by speaking AS another kin. That is NOT cosmetic: the whole
    turn is in the other kin's voice, and removing the label only hides it.
    Callers should treat True as "this generation is bad, re-roll it", not
    as "cleaned, carry on".

    ORDER IS LOAD-BEARING, and the old order was wrong everywhere. Every
    stripper below except strip_self_timestamp is anchored at ^, so anything
    in front of them blinds them. The room injects foreign turns as
    "[TS] [Name]: content", so a model imitating that shape emits a
    timestamp FIRST — which shielded the tag from strip_leading_speaker_tag
    (its regex needs ':' immediately after ']', and finds ' [' instead).
    strip_self_timestamp then ran LAST and removed the shield, persisting a
    naked "[Opal]:" that nothing would ever check again.

    Reproduction (shape of a real room leak; text invented):
        raw = "[2026-01-02 09:15] [Opal]: *I check the north gate.*"
        old order -> "[Opal]: *I check the north gate.*"   # tag survives
        new order -> "*I check the north gate.*"           # tag gone

    Unwrap the outermost prefix first, then work inward. See
    tests/test_impersonation_cleanup.py, which pins every step of this.

    `known_speakers` — the other people in this conversation, when the
    caller knows them. Surfaces that name speakers to the model show it
    "[SpeakerOne] text", and every stripper above needs a colon, so a model
    imitating that shape produced a tag all of them let through. Pass the
    names and strip_leading_named_speaker catches it. Omit it and this
    behaves exactly as before."""
    if not text:
        return text, False
    # Outermost wrapper first — otherwise it blinds everything below.
    text = strip_self_timestamp(text)
    # The kin's own tag is benign echo; strip it quietly.
    text = strip_self_tag(text, kin_name or "")
    # Anything left at the head is somebody ELSE's name. That's the loud one.
    before = text
    text = strip_leading_speaker_tag(text)
    impersonated = (text != before)
    # The colon-less form, which every stripper above is blind to. Only
    # fires against names the caller says are really in this conversation,
    # so a kin's own bracketed emote is never touched. Callers that pass
    # nothing get exactly the old behaviour.
    text, _bare = strip_leading_named_speaker(text, known_speakers)
    impersonated = impersonated or _bare
    text = strip_trailing_other_speakers(text)
    # A second timestamp can sit behind a tag we just removed
    # ("[Opal]: [2026-01-02 09:15] ..."), so unwrap once more.
    text = strip_self_timestamp(text)
    if impersonated:
        _log_impersonation(kin_name, before)
    return text, impersonated


# Set True by the test suite so its deliberate impersonation fixtures don't
# write fake alarms into the operator's real impersonation.log. Production
# never touches this.
IMPERSONATION_LOG_OFF = False


def _log_impersonation(kin_name, raw_head):
    """Leave a paper trail when a kin opens a reply as somebody else.

    These guards used to fix silently, which is precisely how the
    2026-07 room leak ran for five days without anyone knowing: the
    cleanup either worked (invisible) or didn't (also invisible, until
    someone read the transcript by hand). A guard that succeeds quietly
    is indistinguishable from a guard that never ran.

    Now that foreign kin live in the `user` slot, there is no `[Name]:`
    exemplar in the assistant slot for a model to complete — so this
    should never fire. If the log has entries in it, that assumption is
    wrong and wants investigating, not silencing.

    Best-effort and swallowed: a logging failure must never break a reply.
    Mirrors the empty_replies.log paper trail in telegram_bot.

    Suppressed under the test suite. The tests feed this function deliberate
    impersonation strings, so without this guard every `run_all.py` wrote a
    fistful of fake alarms into the operator's real log — which destroys the
    single property the log exists for: that an entry means something is
    actually wrong. A signal that cries wolf on day one is worse than no
    signal. tests/test_impersonation_cleanup.py sets IMPERSONATION_LOG_OFF."""
    if IMPERSONATION_LOG_OFF:
        return
    try:
        import datetime
        from kin_persistence import LOGS_DIR
        path = LOGS_DIR / "impersonation.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().isoformat(timespec="seconds")
        head = (raw_head or "")[:300].replace("\n", " / ")
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{ts} [{kin_name or '?'}] opened as another kin: {head}\n")
    except Exception:
        pass


# Strict end-of-string match for the auto-generated tool-summary footer
# Hearthkin appends to Telegram replies when `telegram.show_tool_summary`
# is on. Shape: `_used: tool1, tool2_` (markdown italic underscore form,
# tool names = identifier-like, optional whitespace and trailing
# newlines). Anchored at end-of-string so legitimate mid-text uses of
# similar phrases pass through unstripped. Case-insensitive to catch
# `_Used: ..._` variants.
# The name-list class deliberately excludes newlines ([\w, ] not
# [\w,\s]) — the footer is a single line, and letting the class span
# lines made the regex swallow a multi-line legitimate italic passage
# at the end of a reply that happened to start with "_used:".
_TOOL_SUMMARY_FOOTER_RE = re.compile(
    r'\n*[ \t]*_used:[ \t]*[\w][\w, ]*_\s*$',
    re.IGNORECASE,
)


def scan_intermediate_tool_content(added_turns):
    """Walk a tool-loop's intermediate turns (the assistant turns with
    tool_calls + the tool result turns) and return:
        (latest_nonempty_assistant_content: str,
         list_of_tool_names_in_order_of_first_appearance: list)

    Used by every surface's empty-reply salvage path: when the model
    produces empty final content after a tool-loop, the kin's actual
    intent often lives in the intermediate assistant turn (content
    sent alongside a tool_call). Surfacing that as the reply gives
    the operator the kin's voice instead of silence.

    Common Haiku-4.5 pattern: the kin says something substantive,
    calls `note` (or another side-action tool), gets the result back,
    treats the tool as the response, and emits ~2 EOS tokens. The
    intermediate is what was meant; the empty final is the bug.

    `added_turns` is whatever the tool-loop returned as messages_added
    (telegram_bot's _run_tool_loop_telegram returns it; desktop's
    _on_tool_loop_done stashes it in _pending_tool_history; rooms'
    tool path returns it inline)."""
    latest_content = ""
    tool_names = []
    for turn in (added_turns or []):
        if not isinstance(turn, dict):
            continue
        if turn.get("role") == "assistant":
            c = turn.get("content")
            if isinstance(c, str) and c.strip():
                latest_content = c.strip()
            tcs = turn.get("tool_calls") or []
            for tc in tcs:
                if isinstance(tc, dict):
                    fn = tc.get("function") or {}
                    name = fn.get("name") if isinstance(fn, dict) else None
                    if name and name not in tool_names:
                        tool_names.append(name)
    return latest_content, tool_names


# ─── Tool-roleplay detector ────────────────────────────────────────────────

# Verb whitelist for the asterisk-action variant: words a model reaches
# for when narrating tool work it should have invoked structurally
# (`*reads the next 100 lines*`, `*logs this to memory*`). Body-language
# asterisks (*settles*, *soft*, *nods*) don't contain these verbs and
# pass through.
_ROLEPLAY_VERBS = (
    r"reads?|reading|writes?|writing|wrote|logs?|logging|logged|"
    r"edits?|edited|editing|saves?|saving|saved|"
    r"notes?(?:\s+down)?|noting|"
    r"fetches?|fetched|fetching|searches?|searching|searched|"
    r"opens?|opened|opening|pulls?|pulling|pulled|"
    r"appends?|appended|appending|"
    # File-action verbs the kin reaches for when narrating a write to one
    # of its own artifacts ("*moves to SOUL.md*", "*putting it in SOUL*",
    # "*commits this to memory*"). Deliberately NOT "looks"/"glances" —
    # those are genuine body language too often to gate on.
    r"puts?|putting|moves?|moving|moved|commits?|committing|committed"
)

# Target whitelist for the asterisk-action variant. Two shapes OR'd:
# (a) explicit quantity ("100 lines", "lines 1-100", "the next chunk")
# (b) concrete file reference (.md filename, memory/path, archive/log/
#     staging/file as direct object). Excludes vague "the whole thing"
# / "the whole exchange" — those refer to the conversation in front of
# the kin, not a tool target.
_ROLEPLAY_TARGET_QUANTITY = (
    r"\d+(?:\s*-\s*\d+)?\s+lines?|"
    r"lines?\s+\d+(?:\s*-\s*\d+)?|"
    r"the\s+(?:next|first|last)\s+(?:\d+\s+)?(?:lines?|chunk)"
)
_ROLEPLAY_TARGET_FILE_REF = (
    r"[\w\-]+\.md|"
    r"memory/[\w\.\-/]+|"
    r"\.jsonl\b|"
    r"the\s+(?:archive|private\s+archive|staging|log|file|"
    r"conversation\.jsonl)"
)
# (c) the kin's OWN core artifacts by bare name — soul, memory, journal,
# staging — caught even without a .md extension or "the" qualifier
# ("*reads SOUL again*", "*writes a brief journal entry*", "*writes this
# into memory*"). This is a CLOSED, known set (Hearthkin's own files),
# not the open-ended roleplay-target problem the detector otherwise
# avoids — so it belongs in the baseline. Word-boundaried so "memory"
# doesn't fire on "memories" and "soul" doesn't fire on "soulful".
_ROLEPLAY_TARGET_ARTIFACT = (
    r"\bsoul\b|\bmemory\b|\bjournal\b|\bstaging\b"
)
# Single source of truth for the target alternation, shared by the
# compiled baseline below AND the operator-extended rebuild in
# _current_asterisk_action_re — so the two can't drift (the harness
# asserts the empty-file rebuild reproduces this baseline exactly).
_ROLEPLAY_TARGET_BASE = (
    f"{_ROLEPLAY_TARGET_QUANTITY}|{_ROLEPLAY_TARGET_FILE_REF}"
    f"|{_ROLEPLAY_TARGET_ARTIFACT}"
)
_ASTERISK_ACTION_RE = re.compile(
    rf"\*[^*\n]{{0,60}}\b(?:{_ROLEPLAY_VERBS})\b[^*\n]{{0,100}}"
    rf"(?:{_ROLEPLAY_TARGET_BASE})"
    rf"[^*\n]{{0,60}}\*",
    re.IGNORECASE,
)

# Action-verb / target lists for the narrative-intent variant
# ("let me read the staging" style). Carried over from the desktop-only
# version; kept module-level so it can be reused across surfaces.
_NARRATIVE_ACTION_VERBS = (
    r"check|read|write|find|look|pull|see|search|build|"
    r"draft|edit|note|save|log|make|create"
)
_NARRATIVE_TOOL_TARGETS = (
    r"staging|memory|log(?:s)?|file|conversation|context|"
    r"note(?:s)?|draft|raw|history|that down|it down"
)
_NARRATIVE_INTENT_RE = re.compile(
    rf"\blet me\s+(?:{_NARRATIVE_ACTION_VERBS})\b[^.\n]{{0,40}}"
    rf"\b(?:{_NARRATIVE_TOOL_TARGETS})\b",
    re.IGNORECASE,
)

# The asterisk-action regex is additively extendable via the editable
# ~/.hearthkin/prompts/gesture_messages.md file: an operator adds verb/target
# words as new gesture shapes surface, without a code change. The built-in
# baseline above is unchanged; anything in the file is OR'd on top, so an empty
# file (the default) reproduces the original regex exactly. Cached on the
# file's text — a per-message rebuild happens only when the file is edited.
_GESTURE_CACHE = {"text": None, "re": _ASTERISK_ACTION_RE}


def _parse_gesture_lists(text):
    """Parse gesture_messages into (extra_verbs, extra_targets). Sections are
    '[verbs]' / '[targets]'; '#' lines and blanks are ignored."""
    verbs, targets, section = [], [], None
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        low = s.lower()
        if low == "[verbs]":
            section = verbs
            continue
        if low == "[targets]":
            section = targets
            continue
        if section is not None:
            section.append(s)
    return verbs, targets


def _current_asterisk_action_re():
    """The asterisk-action regex with any operator-added gesture words OR'd onto
    the baseline. Rebuilds only when the editable file changes; falls back to
    the compiled baseline on any read / regex error (a bad edit can't break
    detection)."""
    try:
        from kin_persistence import load_app_prompt
        text = load_app_prompt("gesture_messages")
    except Exception:
        return _ASTERISK_ACTION_RE
    if text == _GESTURE_CACHE["text"]:
        return _GESTURE_CACHE["re"]
    rx = _ASTERISK_ACTION_RE
    try:
        extra_verbs, extra_targets = _parse_gesture_lists(text)
        verb_alt = _ROLEPLAY_VERBS
        if extra_verbs:
            verb_alt += "|" + "|".join(
                re.escape(v) + r"(?:s|ed|ing)?" for v in extra_verbs)
        target_alt = _ROLEPLAY_TARGET_BASE
        if extra_targets:
            target_alt += "|" + "|".join(re.escape(t) for t in extra_targets)
        rx = re.compile(
            rf"\*[^*\n]{{0,60}}\b(?:{verb_alt})\b[^*\n]{{0,100}}"
            rf"(?:{target_alt})[^*\n]{{0,60}}\*",
            re.IGNORECASE,
        )
    except re.error:
        rx = _ASTERISK_ACTION_RE
    _GESTURE_CACHE["text"] = text
    _GESTURE_CACHE["re"] = rx
    return rx


def detect_tool_roleplay(content, tool_names):
    """Detect a model writing tool-call intent as TEXT instead of
    issuing a structured tool_use call. Returns (variant, tool_name)
    on a hit, (None, None) otherwise.

    Five shapes observed (in order of detection priority):

    1. whole-content: content stripped equals a tool name
       ("read_staging").

    2. trailing-call-prefix: content ends with `call_<tool>` token,
       Python-pseudo-call style:
       "...let me start with the soul work.\n\ncall_context_status".

    3. trailing-function-call: content ends with `<tool>()` or
       `<tool>(args)` — defensive, anticipated but not yet observed
       in the wild.

    4. asterisk-action: model wraps tool work in asterisk roleplay
       instead of issuing the structured call ("*reads the next 100
       lines*", "*properly logs lines 201-300*"). Observed on
       Mistral Large in a roleplay-heavy register — the most
       virulent shape we've seen, immune to in-prompt
       instructions to stop because the conversational register
       (asterisks for actions) competes with the structural directive
       to invoke tools. Tight verb + target whitelists keep body-
       language asterisks (`*settles*`, `*soft*`, `*nods*`) and
       conversation-meta references (`*reads your message*`, `*reads
       through the whole exchange*`) clear of the gate.

    5. narrative-intent: content contains "let me <action-verb>
       <tool-themed-target>". AMBIGUOUS:
       "Let me ask you something" is legitimate conversation, "Let me
       build a log for this" is a pseudo-action. Logged but not
       auto-corrected (false-positive rate too high to safely tell
       the kin they made a mistake when they may not have).

    All five: the structured tool_use channel didn't fire, the tool
    runner never saw anything, the kin may be living in a partial
    illusion where their narrative says "I checked X" but no X was
    ever checked. Returning the detected (variant, tool_name) lets
    the caller log + (for variants 1-4) surface a corrective system
    note so the kin's next turn sees that their intent didn't reach
    the runner.

    `tool_names` is the kin's currently-enabled tool list (so we only
    flag patterns naming tools the kin actually has). Empty
    `tool_names` → no detection (the kin has no tools, so anything
    looking like a tool reference is something else)."""
    if not content or not tool_names:
        return None, None
    tool_set = {n.lower(): n for n in tool_names}

    # 1. Whole-content match (rstripped of common trailing punctuation).
    whole = content.strip().rstrip(".:;!?)\t ").lower()
    if whole in tool_set:
        return "whole-content", tool_set[whole]

    # 2. Trailing call_<tool>. Anchor to end-of-content so we don't
    # false-positive on "I might call_read_staging if needed" mid-
    # paragraph. Capture the identifier after `call_`.
    m = re.search(
        r"\bcall_([A-Za-z][A-Za-z0-9_]*)\s*[.:;!?)\s]*$",
        content,
    )
    if m and m.group(1).lower() in tool_set:
        return "trailing-call-prefix", tool_set[m.group(1).lower()]

    # 3. Trailing <tool>(...) function-call shape — anchored to end.
    m = re.search(
        r"\b([A-Za-z][A-Za-z0-9_]*)\s*\([^)]*\)\s*[.:;!?]*\s*$",
        content,
    )
    if m and m.group(1).lower() in tool_set:
        return "trailing-function-call", tool_set[m.group(1).lower()]

    # 4. Asterisk-action: tight verb + target whitelists keep body-
    # language asterisks clear. Map the matched action to the
    # plausible tool from the kin's enabled set. The regex is the baseline
    # plus any operator-added gesture words (editable gesture_messages file).
    m = _current_asterisk_action_re().search(content)
    if m:
        matched_text = m.group(0).lower()
        mapping = [
            ("read", "read_file"),
            ("write", "write_file"),
            ("edit", "edit_file"),
            ("log", "note"),
            ("note", "note"),
            ("append", "edit_file"),
            ("save", "write_file"),
            ("fetch", "fetch_url"),
            ("search", "memory_search"),
            ("open", "read_file"),
            ("pull", "read_file"),
            # New file-action verbs: "putting it in SOUL", "moves to
            # soul.md", "commits this to memory" all mean adding to an
            # existing artifact → edit_file.
            ("put", "edit_file"),
            ("mov", "edit_file"),
            ("commit", "edit_file"),
        ]
        best_tool = None
        for keyword, candidate in mapping:
            if keyword in matched_text and candidate in tool_set.values():
                best_tool = candidate
                break
        if best_tool is None:
            best_tool = next(iter(tool_set.values()), "(unknown)")
        return "asterisk-action", best_tool

    # 6. Invented result (24 Nov 2026, from an outside review): the kin
    # reports what a tool RETURNED, in a turn where no tool ran (callers only
    # ask when nothing fired). Models that can't call tools were measured
    # writing a fake call, inventing its result and reasoning from it.
    # Narrow on purpose: a tool the kin has, named, then a word of returning;
    # or "the search/lookup/tool returned". Checked before narrative intent,
    # which it would otherwise be mistaken for.
    import re as _re
    # Questions are left alone: "you said the search came back empty?" is
    # asking about something, not reporting a result.
    _said = " ".join(seg for seg in _re.split(r"(?<=[.!?\n])", content)
                       if not seg.rstrip().endswith("?"))
    for low_name, real_name in tool_set.items():
        if _re.search(r"\b" + _re.escape(low_name) + r"\b[^.\n]{0,40}?\b"
                      r"(returned|came back( with)?|gave me|shows|showed|"
                      r"says|said|found)\b", _said, _re.IGNORECASE):
            return "invented-result", real_name
    if _re.search(r"\bthe (search|lookup|tool( call)?) (returned|came back"
                  r"( with)?|gave me|found)\b", _said, _re.IGNORECASE):
        guess = next((n for k, n in tool_set.items()
                      if k in ("memory_search", "web_search")),
                     next(iter(tool_set.values()), "(unknown)"))
        return "invented-result", guess

    # 5. Narrative intent at end of content. Scoped to the tail so
    # mid-paragraph mentions don't false-positive.
    tail = content[-200:]
    m = _NARRATIVE_INTENT_RE.search(tail)
    if m:
        verb_target = m.group(0).lower()
        mapping = [
            ("staging", "read_staging"),
            ("read_file", "read_file"),
            ("note", "note"),
            ("write", "write_file"),
            ("edit", "edit_file"),
            ("context", "context_status"),
            ("memory", "memory_search"),
            ("log", "write_file"),
            ("file", "read_file"),
            ("draft", "write_file"),
        ]
        best_tool = None
        for keyword, candidate in mapping:
            if keyword in verb_target and candidate in tool_set.values():
                best_tool = candidate
                break
        if best_tool is None:
            best_tool = next(iter(tool_set.values()), "(unknown)")
        return "narrative-intent", best_tool

    return None, None


def build_tool_roleplay_corrective_note(variant, tool_name, kin_name=None):
    """Build the system-note text that gets spliced into history after
    a roleplay-detected turn. Caller is responsible for appending to
    `result.messages_added` (or equivalent surface-specific store).

    Returns "" for the narrative-intent variant: ambiguity too high to
    safely auto-correct (per docstring on detect_tool_roleplay). Logged
    only.

    The asterisk-action note is phrased to tolerate residual false
    positives — if a kin was using asterisks for emphasis rather than
    action (e.g. `*Route substantial things to logs, not just
    memory.md*` quoting a rule), the kin can ignore the note rather
    than feel accused of an error they didn't make."""
    if variant == "narrative-intent":
        return ""
    if variant == "invented-result":
        from kin_persistence import load_app_prompt
        return load_app_prompt("invented_result_note", kin_name).replace(
            "{tool_name}", tool_name)
    shape_hint = {
        "whole-content": f"just the literal name {tool_name!r}",
        "trailing-call-prefix": f"the token 'call_{tool_name}' as text",
        "trailing-function-call": f"'{tool_name}()' as text",
        "asterisk-action": (
            "an asterisk-action description shaped like a tool call "
            "(roleplay narration, e.g. '*reads the file*')"
        ),
    }.get(variant, f"the name {tool_name!r} as text")
    # Text lives in the editable ~/.hearthkin/prompts/ files (seeded from
    # DEFAULT_TOOL_ROLEPLAY_CORRECTIVE[_ASTERISK]). The asterisk variant uses a
    # slightly different, emphasis-tolerant phrasing. Local import avoids a
    # module-load cycle with kin_persistence.
    from kin_persistence import load_app_prompt
    slug = ("tool_roleplay_corrective_asterisk"
            if variant == "asterisk-action"
            else "tool_roleplay_corrective")
    return (
        load_app_prompt(slug, kin_name)
        .replace("{shape_hint}", shape_hint)
        .replace("{tool_name}", tool_name)
    )


def strip_tool_summary_footer(text):
    """Defensively strip a trailing '_used: tool1, tool2_' italic
    footer from the END of model-produced content.

    Hearthkin appends this footer at send time (see telegram_bot's
    _build_tool_summary_footer + the per-kin
    telegram.show_tool_summary setting) as a small visual cue showing
    which tools fired this turn. The model never sees the footer in
    its own persisted history — content is persisted WITHOUT the
    footer and concatenated only at send.

    But: belt-and-suspenders. If a model ever spontaneously generates
    the same pattern (because it's seen one in its training corpus,
    or because seeing the operator's repeated post-process pattern
    nudges its predictions that way), we'd get a doubled footer on
    the user side. Stripping here on every model reply prevents
    that. Strict regex (italic underscore form, identifier-like tool
    names, end-of-string anchor) means legitimate mid-text uses of
    the words 'used' pass through unstripped."""
    if not text:
        return text
    return _TOOL_SUMMARY_FOOTER_RE.sub('', text).rstrip()


# --- Compacting a conversation (12 Nov 2026) ---
# When a conversation gets full, the person can have the kin write itself a
# note and carry on from that note plus the last few messages. NOTHING is
# deleted: a marker row holding the note is appended, and only what a model
# is SENT changes. The conversation on disk, the screen, and the summarizer
# (whose bookmark counts rows) all carry on over the whole history; wiping
# it, as "New conversation" does, would lose whatever the summarizer hadn't
# read yet.

COMPACT_KEEP_DEFAULT = 6


def compact_keep_count(cfg):
    """How many latest messages a kin keeps after compacting (its
    compact_keep_messages setting): 0 to 200, default 6."""
    try:
        n = int((cfg or {}).get("compact_keep_messages", COMPACT_KEEP_DEFAULT))
    except (TypeError, ValueError):
        n = COMPACT_KEEP_DEFAULT
    return max(0, min(200, n))


def compact_sent_words(keep):
    """What a compacted kin is sent, in words: 'its note and the last 6
    messages', 'its note and the last message', or 'its note alone'."""
    if keep <= 0:
        return "its note alone"
    if keep == 1:
        return "its note and the last message"
    return f"its note and the last {keep} messages"


# How much of each day's journal a kin starts from after a compaction. The
# newest part is kept; the whole file is always there to read.
STARTUP_JOURNAL_CHARS = 6000


def compaction_startup(kin, today=None):
    """What a kin wakes up to after a compaction, besides its own note
    (24 Nov 2026, from an outside review: a kin re-runs its startup after
    every compaction, because the note orients it to the conversation and its
    files orient it to itself). Its journal for yesterday and today, as they
    stood at that moment, plus where the full record is. Frozen into the
    compaction row, never rebuilt per turn: a journal that grows must not
    change the start of every later request (the prompt is append-only).
    "" for no kin; never raises."""
    if not kin:
        return ""
    try:
        import datetime as _dt
        from kin_persistence import agent_dir
        today = today or _dt.date.today()
        days = [today - _dt.timedelta(days=1), today]
        parts = []
        for d in days:
            rel = "memory/journal/%s.md" % d.isoformat()
            p = agent_dir(kin) / rel
            try:
                text = p.read_text(encoding="utf-8").strip() if p.exists() else ""
            except Exception:
                text = ""
            if not text:
                parts.append("%s: nothing written that day." % rel)
                continue
            if len(text) > STARTUP_JOURNAL_CHARS:
                text = ("[the start of this day is in %s]\n\n" % rel
                        + text[-STARTUP_JOURNAL_CHARS:])
            parts.append("%s:\n\n%s" % (rel, text))
        head = ("[hearthkin: your note is your best guide from here, but not "
                "the whole story. Everything before it is still in your "
                "conversation record, conversation.jsonl; if something feels "
                "off, or would change what you do in a serious way, look it up "
                "there. Here is your journal for yesterday and today as it "
                "stood when you compacted, so you start from your own words:]")
        return head + "\n\n" + "\n\n".join(parts)
    except Exception:
        return ""


def compact_marker(note, keep, ts=None, preface="", kin=None):
    """The row that marks a compaction. `keep` is how many of the messages
    before it are still sent after it. A count, not a position: the desktop
    and a Telegram chat read the same conversation with different rows
    filtered out, so a stored index would point at different rows.
    `kin`: whose compaction it is, for compaction_startup. Every caller says
    (tests/test_compaction_startup.py goes looking); a room passes None,
    because a room's rows are seen by the other kin in it."""
    startup = compaction_startup(kin)
    row = {"role": "system", "compact": True, "keep": int(keep),
           "content": ((preface.strip() + "\n\n") if preface.strip() else "")
           + (note or "").strip()
           + (("\n\n" + startup) if startup else "")}
    if ts:
        row["ts"] = ts
    return row


# ── Which places see which rows (20 Nov 2026) ─────────────────────────
#
# A kin's conversation.jsonl holds more than one place: the desktop, DMs
# shared with it, wake-ups, and any group or Discord channel whose history is
# kept there. Until 20 Nov 2026 keeping a group there only STORED it: the
# desktop and DMs walled its rows off, and the group saw only itself, while
# its checkbox promised to "unify" them. The operator talked code with a kin
# in a group, moved to their DM, and the kin had none of it.
#
# Now two switches per group or channel, kept apart because they are two
# different decisions (the operator's words: "it's now serving two
# functions, and those two functions should be separated"):
#   private_sees  — the private side (desktop, shared DMs, wake-ups) includes
#                   this place's rows, each marked with where it was said.
#   sees_private  — this place includes the private side. Off unless chosen:
#                   everyone there is then in a conversation where the kin
#                   has the person's private talk in front of it.
# Every surface asks visible_rows(); none filters by hand.

PRIVATE = "private"


def place_of(row):
    """The place a stored row belongs to: PRIVATE, or the row's own source
    tag for a group or channel ("telegram:group:<id>", "discord:<id>").
    A Discord direct message is private only when it was stored marked as
    one (rows before 20 Nov 2026 can't be told from a server channel's)."""
    if not isinstance(row, dict):
        return PRIVATE
    src = str(row.get("source") or "")
    if src.startswith("telegram:group:") or src.startswith("room:"):
        return src
    if src.startswith("discord:"):
        return PRIVATE if row.get("dm") is True else src
    return PRIVATE


def sharing_settings(kin_cfg):
    """(private_sees, sees_private): the sets of place tags each switch is on
    for, from a kin's whole config. A Telegram group kept with the desktop
    before the switches existed counts as private_sees, which is what its
    checkbox promised."""
    cfg = kin_cfg if isinstance(kin_cfg, dict) else {}
    private_sees, sees_private = set(), set()
    tg = cfg.get("telegram") or {}
    stored = tg.get("group_share_desktop") or {}
    ps = tg.get("group_private_sees") or {}
    sp = tg.get("group_sees_private") or {}
    for cid in set(map(str, stored)) | set(map(str, ps)) | set(map(str, sp)):
        tag = f"telegram:group:{cid}"
        if bool(ps.get(cid, stored.get(cid, False))):
            private_sees.add(tag)
        if bool(sp.get(cid, False)):
            sees_private.add(tag)
    dc = cfg.get("discord") or {}
    for cid, on in (dc.get("channel_private_sees") or {}).items():
        if on:
            private_sees.add(f"discord:{cid}")
    for cid, on in (dc.get("channel_sees_private") or {}).items():
        if on:
            sees_private.add(f"discord:{cid}")
    # A room's two switches, the same two (21 Nov 2026). Set in the room's
    # settings and written into each member kin's config.
    rm = cfg.get("rooms") or {}
    for name, on in (rm.get("private_sees") or {}).items():
        if on:
            private_sees.add(f"room:{name}")
    for name, on in (rm.get("sees_private") or {}).items():
        if on:
            sees_private.add(f"room:{name}")
    return private_sees, sees_private


def _where_label(place, kin_cfg):
    cfg = kin_cfg if isinstance(kin_cfg, dict) else {}
    if place.startswith("telegram:group:"):
        cid = place[len("telegram:group:"):]
        g = ((cfg.get("telegram") or {}).get("groups") or {}).get(cid) or {}
        name = str(g.get("label") or "").strip()
        return f'the Telegram group "{name}"' if name else "a Telegram group"
    if place.startswith("discord:"):
        cid = place[len("discord:"):]
        entry = ((cfg.get("discord") or {}).get("channel_entries")
                 or {}).get(cid) or {}
        name = str(entry.get("label") or "").strip()
        return f'the Discord channel "{name}"' if name else "a Discord channel"
    if place.startswith("room:"):
        name = place[len("room:"):].strip()
        return f'the room "{name}"' if name else "a room"
    return "your private chats"


def visible_rows(conversation, viewer, kin_cfg, own_place=None):
    """The rows of `conversation` that `viewer` sees: PRIVATE, or a place's
    own tag. A row from another place comes back as a copy whose words say
    where they were said, so the kin can tell a group from its person's DM;
    a person's message there also keeps its own speaker mark. Returns a new
    list; never raises on odd rows.

    `own_place`: a source tag whose rows are always this viewer's own, as
    they are, whatever place_of says. A Discord direct message passes its
    channel's tag, so its rows from before DMs were marked stay its own."""
    private_sees, sees_private = sharing_settings(kin_cfg)
    out = []
    for row in conversation or []:
        if own_place and isinstance(row, dict) and str(
                row.get("source") or "") == own_place:
            out.append(row)
            continue
        place = place_of(row)
        if viewer == PRIVATE:
            if place == PRIVATE:
                out.append(row)
                continue
            if place not in private_sees:
                continue
        else:
            if place == viewer:
                out.append(row)
                continue
            if not (place == PRIVATE and viewer in sees_private):
                continue
        out.append(_marked_where(row, place, kin_cfg))
    return out


def _marked_where(row, place, kin_cfg):
    """A copy of a user row from another place, its words opened with where
    it was said. Assistant and tool rows are left as they are: a kin that saw
    its own replies prefixed would start writing the prefix itself."""
    if not (isinstance(row, dict) and row.get("role") == "user"
            and isinstance(row.get("content"), str)):
        return row
    if row.get("compact"):
        return row
    where = _where_label(place, kin_cfg)
    return dict(row, content=f"(said in {where}) " + row["content"])


def keep_compaction_note(full, kept):
    """`kept` (a trimmed or windowed part of `full`) with the latest
    compaction note still at its head. Three places trimmed history after
    compacting and cut the note off once enough came after it: Discord's
    40-row window, Telegram's stored-history trim, and the heartbeat's size
    budget. The kin then carried on with neither the note nor what it
    replaced (audit, 20 Nov 2026). Returns `kept` unchanged when there's no
    note or it's already there; never raises."""
    try:
        note = None
        for m in reversed(full or []):
            if isinstance(m, dict) and m.get("compact"):
                note = m
                break
        if note is None or any(m is note for m in kept):
            return kept
        return [note] + list(kept)
    except Exception:
        return kept


def view_after_compaction(conversation, owner=None):
    """What a model is sent from `conversation`: everything, if it was never
    compacted; else the latest compaction's note, the few rows it kept from
    before it, and everything after it. A tool result whose call fell outside
    the kept rows is dropped (providers reject one). Never raises; returns a
    new list and leaves `conversation` alone.

    `owner`: a room, where each kin compacts for itself (21 Nov 2026). Only
    that kin's compaction rows count, the others' are left out, and the note
    comes back marked as that kin's (speaker), so the room sends it to that
    kin alone."""
    convo = list(conversation or [])
    if owner is not None:
        convo = [m for m in convo if not (
            isinstance(m, dict) and m.get("compact")
            and m.get("speaker") != owner)]
    at = None
    for i in range(len(convo) - 1, -1, -1):
        m = convo[i]
        if isinstance(m, dict) and m.get("compact"):
            at = i
            break
    if at is None:
        return convo
    marker = convo[at]
    try:
        keep = int(marker.get("keep", 0))
    except (TypeError, ValueError):
        keep = 0
    before = convo[:at]
    keep_from = compact_keep_from(before, keep)
    # An earlier compaction's note inside the kept rows is superseded by
    # this one; sending both would hand the kin two pasts.
    kept = [m for m in before[keep_from:]
            if not (isinstance(m, dict) and m.get("compact"))]
    while kept and isinstance(kept[0], dict) and kept[0].get("role") == "tool":
        kept.pop(0)
    note = {"role": "system", "content": marker.get("content") or ""}
    if owner is not None:
        note["speaker"] = owner
    return [note] + kept + convo[at + 1:]


def compact_keep_from(conversation, keep, counts=None):
    """Index to keep from so that the last `keep` rows that `counts(row)`
    accepts are kept (default: plain user and assistant messages). Never
    starts on a tool result."""
    convo = list(conversation or [])
    if counts is None:
        def counts(m):
            return (isinstance(m, dict) and m.get("role") in ("user", "assistant")
                    and not m.get("tool_calls") and not m.get("compact"))
    if keep <= 0:
        return len(convo)
    seen = 0
    idx = len(convo)
    for i in range(len(convo) - 1, -1, -1):
        if counts(convo[i]):
            seen += 1
            idx = i
            if seen >= keep:
                break
    while idx < len(convo) and isinstance(convo[idx], dict) \
            and convo[idx].get("role") == "tool":
        idx += 1
    return idx


# --- Tool-history compaction, shared by every surface (12 Nov 2026) ---
# Lived on the desktop window only, so "Tool history kept" did nothing on
# Telegram or Discord. Moved here unchanged; the desktop delegates to it.

def compaction_frontier(pair_count, keep_window):
    """Index of the first tool round-trip that is still sent VERBATIM.

    This exists because the obvious version — keep the last `keep_window`
    pairs — is quietly one of the most expensive lines in the app.

    A local model reuses its cached work only for an UNBROKEN run from the
    very start of the prompt. `pairs[-keep_window:]` is recomputed every
    turn, so each new tool call pushes one round-trip out of the window and
    rewrites it, mid-history, from full text into a one-line summary. That
    edit invalidates every token after it. Measured on a real kin: 22,000+
    tokens re-read from cold on turn after turn, about five minutes of
    prefill before a single word came back, on a conversation whose prefix
    had barely changed.

    So the frontier only moves in STEPS of `keep_window` pairs instead of
    one at a time. Between steps it is byte-identical, the prompt is
    genuinely append-only, and the cache holds. One turn in `keep_window`
    pays the re-read; the rest pay nothing.

    `ceil` rather than `floor` deliberately: the verbatim count then runs
    from 1 up to `keep_window` and never EXCEEDS it. Letting it overshoot
    would have grown the prompt past what the person configured, and an
    oversized context on local Ollama doesn't degrade — it returns nothing
    at all. The newest round-trip is always verbatim regardless, since the
    frontier can never reach `pair_count`.

    Pure and static: no state, no persistence, same answer for the same
    conversation every time. Any "remember what we compacted last turn"
    scheme would have to survive restarts and history edits to be correct.
    """
    if keep_window <= 0:
        return pair_count               # nothing survives; caller compacts all
    step = keep_window
    behind = pair_count - keep_window   # how many pairs are past the window
    if behind <= 0:
        return 0
    return -(-behind // step) * step    # ceil division, kept in ints


def compact_tool_history(conversation, keep_window):
    """Walk `conversation` and compact older tool-call round-trip pairs
    into single one-line system markers. Identifies a round-trip as an
    assistant turn with `tool_calls` followed by one or more `role=tool`
    result turns. The `keep_window` most recent pairs survive intact —
    the model gets full call/result detail for them, so multi-step
    tool sequences inside the recent window still work as expected.
    Older pairs are replaced by a single `role=system` line of the form

        [hearthkin: earlier tool call — name(args summary) → result preview]

    which costs ~80-200 tokens versus the original pair's potentially
    thousands. The kin still knows the call happened; verbose payload
    is gone. Distilled memory.md is where the long-term record of past
    tool actions accumulates (the distill prompt now surfaces tool
    calls as `[<kin> called tools: <names>]` annotations).

    Returns a new list — doesn't mutate the input. `conversation.json`
    on disk is unaffected; this only changes what gets sent to the
    model on the next request.

    `keep_window <= 0` means always compact (every pair becomes a
    marker, even the most recent). High values effectively disable
    compaction. 5 is the default — see DEFAULT_AGENT_CONFIG."""
    import json
    from kin_persistence import load_app_prompt
    if not conversation:
        return []
    # Find all tool round-trip pair indices in chronological order.
    # A pair is (assistant_idx_with_tool_calls, [trailing role=tool indices]).
    pairs = []
    i = 0
    while i < len(conversation):
        msg = conversation[i]
        if (isinstance(msg, dict)
                and msg.get("role") == "assistant"
                and isinstance(msg.get("tool_calls"), list)
                and msg["tool_calls"]):
            tool_idxs = []
            j = i + 1
            while (j < len(conversation)
                   and isinstance(conversation[j], dict)
                   and conversation[j].get("role") == "tool"):
                tool_idxs.append(j)
                j += 1
            pairs.append((i, tool_idxs))
            i = j
        else:
            i += 1
    if not pairs:
        return list(conversation)
    # Which pairs survive verbatim. NOT simply `pairs[-keep_window:]` —
    # see _compaction_frontier for why that one line cost minutes a turn.
    survivors = set()
    if keep_window > 0:
        for assistant_idx, tool_idxs in pairs[
                compaction_frontier(len(pairs), keep_window):]:
            survivors.add(assistant_idx)
            survivors.update(tool_idxs)
    # Build per-assistant-idx summary message for the doomed pairs.
    summaries = {}
    drops = set()
    for assistant_idx, tool_idxs in pairs:
        if assistant_idx in survivors:
            continue
        assistant_msg = conversation[assistant_idx]
        tool_calls = assistant_msg.get("tool_calls") or []
        results_by_id = {}
        for t in tool_idxs:
            tmsg = conversation[t]
            results_by_id[tmsg.get("tool_call_id", "")] = tmsg.get("content") or ""
        parts = []
        for tc in tool_calls:
            fn = tc.get("function") or {}
            name = fn.get("name") or "?"
            args_raw = fn.get("arguments", "")
            args_summary = "..."
            try:
                args = (json.loads(args_raw)
                        if isinstance(args_raw, str) and args_raw
                        else (args_raw or {}))
                if isinstance(args, dict) and args:
                    # First key=value with short reprs; others elided.
                    items = []
                    for k, v in list(args.items())[:2]:
                        vr = repr(v)
                        if len(vr) > 40:
                            vr = vr[:37] + "..."
                        items.append(f"{k}={vr}")
                    args_summary = ", ".join(items)
                    if len(args) > 2:
                        args_summary += f", +{len(args) - 2} more"
                elif isinstance(args, dict):
                    args_summary = ""
            except Exception:
                pass
            result_text = results_by_id.get(tc.get("id", ""), "")
            preview = ""
            if result_text:
                first_line = result_text.strip().splitlines()[:1]
                preview = first_line[0] if first_line else ""
                if len(preview) > 80:
                    preview = preview[:80] + "..."
            preview_part = f" → {preview}" if preview else ""
            parts.append(f"{name}({args_summary}){preview_part}")
        summary_text = load_app_prompt(
            "tool_compaction_marker").replace("{calls}", "; ".join(parts))
        summaries[assistant_idx] = {"role": "system", "content": summary_text}
        drops.update(tool_idxs)
    # Emit final list: replace assistant turns with summaries at their
    # positions, drop the matched tool turns, keep everything else
    # (user messages, non-tool assistant replies) untouched.
    out = []
    for idx, msg in enumerate(conversation):
        if idx in drops:
            continue
        if idx in summaries:
            out.append(summaries[idx])
            continue
        out.append(msg)
    return out


# --- Suggesting a compaction (18 Nov 2026) ---------------------------------
# The person found out from a bill: Kimi had sent about 55,000 tokens on every
# call for days, the suggestion to compact never reached them, and $60 of
# cloud credit went in under ten days. It existed only in the desktop window,
# once per app session, and their kin lives on Telegram. Now every place a
# person talks one-to-one asks this after a reply.
#
# Their rule: "I'd like to be told consistently, like, if I compact, we end up
# ... filling it up again I do want to know about it." So: told every time the
# conversation crosses the mark (dropping below it, as a compaction does,
# re-arms it), and reminded every COMPACT_REMIND_EVERY replies while it stays
# over, since each of those replies costs the full amount.
COMPACT_REMIND_EVERY = 10
_COMPACT_HINTED = {}   # (kin, place) -> replies since last told, while over


def last_send_fill_pct(kin, cfg, real_tokens=None):
    """How full the kin's LAST send was, in percent of its window, from the
    provider's own count; 0 when there's no reading. The same measure
    compact_hint uses, so the kin compacting for itself and the person being
    told agree on the number."""
    if real_tokens is None:
        try:
            import llm_backend
            real_tokens = llm_backend.last_reported_prompt_tokens(kin)
        except Exception:
            real_tokens = None
    if not real_tokens:
        return 0
    try:
        num_ctx = int((cfg or {}).get("num_ctx", 8192) or 8192)
    except (TypeError, ValueError):
        num_ctx = 8192
    return int(real_tokens * 100 / max(512, num_ctx - 2000))


def compact_hint(kin, cfg, place, how, today=None, real_tokens=None):
    """The sentence to show after a reply when the conversation is past the
    kin's "tell me when it's this full" mark, or "". Said when it first
    crosses, then every COMPACT_REMIND_EVERY replies while it stays over.
    `how` says how to compact on that surface. `today` is unused, kept so
    older callers still work."""
    try:
        at = int((cfg or {}).get("compact_hint_pct", 70) or 0)
    except (TypeError, ValueError):
        at = 0
    if at <= 0 or not kin:
        return ""
    if real_tokens is None:
        try:
            import llm_backend
            real_tokens = llm_backend.last_reported_prompt_tokens(kin)
        except Exception:
            real_tokens = None
    if not real_tokens:
        return ""
    try:
        num_ctx = int((cfg or {}).get("num_ctx", 8192) or 8192)
    except (TypeError, ValueError):
        num_ctx = 8192
    effective = max(512, num_ctx - 2000)
    pct = int(real_tokens * 100 / effective)
    key = (kin, place)
    if pct < at:
        _COMPACT_HINTED.pop(key, None)   # below again: re-armed
        return ""
    since = _COMPACT_HINTED.get(key)
    if since is not None and since + 1 < COMPACT_REMIND_EVERY:
        _COMPACT_HINTED[key] = since + 1
        return ""
    _COMPACT_HINTED[key] = 0
    return (f"{kin}'s conversation is {min(pct, 100)} percent full, so every "
            f"message now sends about {real_tokens:,} tokens. {how}")


# Room for a compaction note (20 Nov 2026). Telegram and Discord borrowed the
# CHAT reply cap for the note -- telegram_token_cap, 1024 for the kin it was
# found on -- and that kin thinks before it writes, so its last two notes both
# stopped at exactly 1,024 tokens, cut off mid-note. The desktop set no cap at
# all and left it to the provider. A note is the one reply that must not be
# cut short: it is all the kin carries forward. So it has its own allowance,
# the kin's "compact_note_tokens" setting (its person's words: "That's gotta
# be an adjustable setting"), shown in Memory settings. This is only the
# fallback when the setting is missing or unreadable.
COMPACT_NOTE_MIN_TOKENS = 6000


def compact_options(options, cfg):
    """`options` for the compaction request, with the note's own allowance
    (thinking included) from the kin's setting in place of any chat cap."""
    out = dict(options or {})
    try:
        want = int((cfg or {}).get("compact_note_tokens",
                                   COMPACT_NOTE_MIN_TOKENS))
        if want <= 0:
            raise ValueError
    except (TypeError, ValueError):
        want = COMPACT_NOTE_MIN_TOKENS
    out["num_predict"] = want
    return out
