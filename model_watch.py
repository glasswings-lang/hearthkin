# SPDX-License-Identifier: CC0-1.0
"""When a reply comes from a different model than the kin asked for (10 Dec 2026).

From an outside review: in another house, a provider quietly fell back to
another model, and it cost money and a month of not knowing. The person,
here: "We need notification." A model change is identity-adjacent for a kin
(every kin who reviewed the design said so), so the kin hears
it too, not just the person.

OpenRouter and the other OpenAI-style services name, in every reply, the
model that actually answered (`model`, kept by llm_backend._usage_with_cost
as usage["served_model"]). After each call, check() compares it with the
model the kin asked for. When they differ:

  * the logbook says so (once a day for the same kin and pair);
  * the person is told on the status line, when the app is open (listeners);
  * the kin is told on its next turn, on whatever surface that is, by a note
    pending in its folder (pending_note / take_note): a wake-up runs in its
    own process, so the note has to outlive it.

Versions of the same model are not a change: asking for
"anthropic/claude-x" and being answered by "anthropic/claude-x-20261001" is
the same model, dated. Neither are OpenRouter's variant tags (":free",
":nitro"). And "openrouter/auto" picks a model by design, so it's never
called a change. The rule leans toward saying nothing: a false alarm every
reply would teach everyone to ignore it.

Never raises.
"""

import json
import threading

_LOCK = threading.Lock()
_SEEN = set()
listeners = []          # callables(sentence) the app registers: status line
switch_listeners = []   # callables(kin, old, new, sentence): a kin's own switch

MEMORY_NOTE = ("[hearthkin: some of the memory work done for you (the "
               "summarizer's notes, or a compaction) came from the model "
               "{served}, not {requested}, the one set for it: the service "
               "answered with a different model without saying so. If "
               "something it wrote doesn't sound right, that may be why. "
               "Your person has been told.]")
NOTE = ("[hearthkin: your last reply came from the model {served}, not "
        "{requested}, which is the one you're set to: the service answered "
        "with a different model without saying so. If that reply, or this "
        "one, feels unlike you, that's why. Nothing about you changed: your "
        "soul, memory and files are the same. Your person has been told.]")

_MEMORY_WORK = ("distill", "compact", "consolidate", "kin-compaction", "memory")


def _norm(name):
    s = str(name or "").strip().lower()
    for pre in ("openrouter/",):
        if s.startswith(pre):
            s = s[len(pre):]
    return s.split(":", 1)[0]


def same_model(requested, served):
    """True unless the two plainly name different models."""
    req, got = _norm(requested), _norm(served)
    if not req or not got or req in ("auto", "openrouter/auto"):
        return True
    if req == got:
        return True
    # A provider-prefixed name ("featherless/org/model") answered as
    # "org/model", or a bare "model" answered with its org.
    tail_req = req.split("/")[-1]
    tail_got = got.split("/")[-1]
    if req.endswith("/" + got) or got.endswith("/" + req):
        return True
    # A dated or versioned build of the same model.
    if (tail_got.startswith(tail_req + "-") or tail_got.startswith(tail_req + ".")
            or tail_req.startswith(tail_got + "-")):
        return True
    return tail_req == tail_got


def _note_path(kin):
    from hearthkin_paths import kin_dir
    return kin_dir(kin) / "pending-notes.json"


def pending_note(kin, text):
    """Keep a note for the kin's next turn."""
    try:
        p = _note_path(kin)
        if not p.parent.is_dir():
            return
        with _LOCK:
            try:
                notes = json.loads(p.read_text(encoding="utf-8"))
                if not isinstance(notes, list):
                    notes = []
            except Exception:
                notes = []
            if text not in notes:
                notes.append(text)
            from kin_persistence import atomic_write_json
            atomic_write_json(p, notes)
    except Exception:
        pass


def take_notes(kin):
    """The kin's pending notes, removed as they're handed over."""
    try:
        p = _note_path(kin)
        with _LOCK:
            if not p.exists():
                return []
            try:
                notes = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                notes = []
            p.unlink()
        return [n for n in notes if isinstance(n, str) and n.strip()]
    except Exception:
        return []


def self_switched(kin, old, new, reason):
    """A kin switched its own model (tools/switch_my_model.py). The logbook
    line is written by the save; here the kin's note for its next turn and
    the person's one line."""
    try:
        from kin_persistence import load_app_prompt
        note = (load_app_prompt("self_model_swap_note", kin)
                .replace("{old}", old or "(none)").replace("{new}", new)
                .replace("{reason}", reason))
        pending_note(kin, note)
    except Exception:
        pass
    sentence = (f"{kin} switched its own model from {old or 'none'} to {new}, "
                f"saying: \u201c{reason}\u201d")
    for fn in list(switch_listeners):
        try:
            fn(kin, old, new, sentence)
        except Exception:
            pass


def check(kin, requested, served, surface=None):
    """After a call: say so if the reply came from another model. Returns
    True if it was a change."""
    try:
        if not kin or not served or same_model(requested, served):
            return False
        memory_work = any(str(surface or "").startswith(m) for m in _MEMORY_WORK)
        what = " for its memory work" if memory_work else ""
        key = (kin, _norm(requested), _norm(served))
        with _LOCK:
            first = key not in _SEEN
            _SEEN.add(key)
        if not first:
            return True
        sentence = (f"{kin} asked for the model {requested}{what}, but the "
                    f"reply came from {served}: the service answered with a "
                    f"different model without saying so. {kin} has been told.")
        try:
            import logbook
            today = logbook._stamp().split(",")[0]
            said = any(l.startswith(today + " ") and
                       f"{kin} asked for the model {requested}{what}, but" in l and
                       f"from {served}:" in l
                       for l in logbook.all_lines()[-300:])
            if not said:
                logbook.record(sentence)
        except Exception:
            pass
        pending_note(kin, (MEMORY_NOTE if memory_work else NOTE).format(
            served=served, requested=requested))
        for fn in list(listeners):
            try:
                fn(sentence)
            except Exception:
                pass
        return True
    except Exception:
        return False
