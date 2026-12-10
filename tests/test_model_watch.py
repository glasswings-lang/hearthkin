# SPDX-License-Identifier: CC0-1.0
"""A reply from a different model than the kin asked for is said (10 Dec 2026).

model_watch.py, from an outside review; the person: "We need
notification." Pinned:

  * the model that answered is kept from the reply, streaming or not;
  * versions, dated builds, variant tags and provider prefixes of the same
    model are NOT a change, and "openrouter/auto" never is;
  * a real change is written in the logbook once, told to the person
    (listeners), and left as a note for the kin's next turn;
  * the note is handed over on the kin's next turn, before the person's
    newest message, once; memory work leaves it waiting;
  * the same change again in the same run says nothing more.

Run: python tests/test_model_watch.py
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="modelwatch-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:500])
        _fails.append(label)


import llm_backend as lb  # noqa: E402
import logbook  # noqa: E402
import model_watch as mw  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402

# --- the model that answered is kept -----------------------------------------
u = lb._usage_with_cost({"model": "z-ai/glm-5.2", "provider": "Z",
                         "usage": {"prompt_tokens": 5, "completion_tokens": 2}})
check("the model that answered is kept from a reply", u.get("served_model") == "z-ai/glm-5.2", u)
merged = lb._merge_streaming_usage(None, {"model": "z-ai/glm-5.2", "usage": {"cost": 0.01}})
merged = lb._merge_streaming_usage(merged, {"usage": {"prompt_tokens": 9, "completion_tokens": 3}})
check("...and from a stream, when the last frame doesn't repeat it",
      merged.get("served_model") == "z-ai/glm-5.2", merged)

# --- what counts as the same model --------------------------------------------
same = [("openrouter/anthropic/claude-x", "anthropic/claude-x"),
        ("anthropic/claude-x", "anthropic/claude-x-20261001"),
        ("moonshotai/kimi-k3:free", "moonshotai/kimi-k3"),
        ("featherless/org/some-model", "org/some-model"),
        ("openrouter/auto", "openai/gpt-x"),
        ("qwen3:8b", "qwen3:8b")]
for req, got in same:
    check(f"same model: {req} answered by {got}", mw.same_model(req, got))
diff = [("moonshotai/kimi-k3", "deepseek/deepseek-v4"),
        ("z-ai/glm-5.2", "z-ai/glm-4.6"),
        ("anthropic/claude-opus-x", "anthropic/claude-haiku-x")]
for req, got in diff:
    check(f"a change: {req} answered by {got}", not mw.same_model(req, got))

# --- a real change --------------------------------------------------------------
kin_dir("Sorrel").mkdir(parents=True, exist_ok=True)
heard = []
mw.listeners.append(heard.append)
check("a reply from the model asked for says nothing",
      mw.check("Sorrel", "z-ai/glm-5.2", "z-ai/glm-5.2", "desktop") is False
      and not heard and not logbook.all_lines())
check("a reply from another model is a change",
      mw.check("Sorrel", "z-ai/glm-5.2", "z-ai/glm-4.6", "telegram") is True)
lines = logbook.all_lines()
check("the logbook says so, once",
      len(lines) == 1 and "Sorrel asked for the model z-ai/glm-5.2" in lines[0]
      and "from z-ai/glm-4.6" in lines[0], lines)
check("the person is told", len(heard) == 1 and "z-ai/glm-4.6" in heard[0], heard)
mw.check("Sorrel", "z-ai/glm-5.2", "z-ai/glm-4.6", "telegram")
check("the same change again in the same run says nothing more",
      len(logbook.all_lines()) == 1 and len(heard) == 1)

mw.check("Sorrel", "z-ai/glm-5.2", "deepseek/deepseek-v4", "distill")
check("a change during memory work is named as that",
      "Sorrel asked for the model z-ai/glm-5.2 for its memory work, but the "
      "reply came from deepseek/deepseek-v4" in logbook.all_lines()[-1],
      logbook.all_lines()[-1])
check("...and the kin's note says it was memory work",
      any("memory work done for you" in n for n in mw.take_notes("Sorrel")))
mw.pending_note("Sorrel", mw.NOTE.format(served="z-ai/glm-4.6",
                                         requested="z-ai/glm-5.2"))

# --- the kin hears it on its next turn -------------------------------------------
sent = []


def fake_send(messages, **kw):
    sent.append([dict(m) for m in messages])
    raise RuntimeError("stop here")


lb._chat_dispatch_for_test = None
real_ollama = getattr(lb, "_chat_ollama_blocking", None)
for name in ("_chat_ollama_blocking", "_chat_ollama_stream",
             "_chat_openrouter_blocking", "_chat_openrouter_stream"):
    if hasattr(lb, name):
        setattr(lb, name, lambda *a, **k: fake_send(a[1] if len(a) > 1 else k.get("messages")))
msgs = [{"role": "system", "content": "soul"},
        {"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"},
        {"role": "user", "content": "still you?"}]
for surface in ("distill", "desktop", "desktop"):
    try:
        lb.chat("qwen3:8b", msgs, kin_name="Sorrel", surface=surface, stream=False)
    except Exception:
        pass
flat = lambda batch: " ".join(str(m.get("content")) for m in batch)  # noqa: E731
check("memory work leaves the note waiting",
      len(sent) >= 1 and "came from the model z-ai/glm-4.6" not in flat(sent[0]),
      [flat(b)[:200] for b in sent])
check("the kin's next turn hands it over",
      len(sent) >= 2 and "came from the model z-ai/glm-4.6" in flat(sent[1]),
      [flat(b)[-400:] for b in sent])
if len(sent) >= 2:
    texts = [str(m.get("content")) for m in sent[1]]
    note_at = next(i for i, t in enumerate(texts) if "came from the model" in t)
    last_user = max(i for i, t in enumerate(texts) if "still you?" in t)
    # Hearthkin folds a mid-conversation note into the message it sits
    # with, so "before" can be the same message, read first.
    check("...before the person's newest message",
          note_at < last_user or (note_at == last_user and
          texts[note_at].index("came from the model") < texts[note_at].index("still you?")),
          texts[note_at][:300])
check("...once", len(sent) >= 3 and "came from the model" not in flat(sent[2]))

if _fails:
    print(f"\ntest_model_watch: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("\ntest_model_watch: all checks passed")
