# SPDX-License-Identifier: CC0-1.0
"""A kin switches its own model, saying why (12 Dec 2026).

tools/switch_my_model.py; the person's decision on 9 Dec: no approved list,
logged, not locked. Pinned:

  * a model that's there is switched to, from the next reply;
  * the reason goes into model_history.md, in the kin's words;
  * the logbook names the kin and its reason;
  * the kin gets its note on its next turn, with its reason;
  * the person is told (the app's listeners);
  * a name that isn't there changes nothing, and says why;
  * a list that can't be fetched changes nothing (a wrong model would leave
    the kin unable to reply, or to switch back);
  * no reason, no change;
  * the same model says so and changes nothing;
  * a model without tools is allowed, and the kin is told it can't switch
    back by itself;
  * on Telegram and Discord it's for people trusted with commands only.

Run: python tests/test_switch_my_model.py
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="switchmodel-")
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
import model_utils  # noqa: E402
from tools import switch_my_model as smm_mod  # noqa: E402
from tools.switch_my_model import switch_my_model  # noqa: E402
from tools import _buckets  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402
from kin_persistence import (DEFAULT_AGENT_CONFIG, save_agent_config,  # noqa: E402
                             load_agent_config, model_history_path)

KIN = "Sorrel"
kin_dir(KIN).mkdir(parents=True, exist_ok=True)
save_agent_config(KIN, dict(DEFAULT_AGENT_CONFIG, model="qwen3:8b"))

LOCAL = ["qwen3:8b", "gemma3:12b", "tinyllama:latest"]
ONLINE = [{"id": "moonshotai/kimi-k3", "supported_parameters": ["tools"]},
          {"id": "some/notools", "supported_parameters": []}]
lb.list_ollama_models = lambda host=None: {"data": [{"id": n} for n in LOCAL]}
lb.list_openrouter_models = lambda **kw: ONLINE
model_utils._model_supports_tools = lambda name: name != "tinyllama"

heard = []
mw.switch_listeners.append(lambda kin, old, new, s: heard.append((kin, old, new, s)))


def model():
    return load_agent_config(KIN).get("model")


r = switch_my_model("gemma3:12b", "", agent_name=KIN)
check("no reason, no change", model() == "qwen3:8b" and "say why" in r, r)

r = switch_my_model("gemma3:12bb", "I want to try it", agent_name=KIN)
check("a name that isn't there changes nothing, and says why",
      model() == "qwen3:8b" and "isn't installed" in r, r)

r = switch_my_model("qwen3:8b", "staying", agent_name=KIN)
check("the same model says so", "already on qwen3:8b" in r, r)

REASON = "Gemma holds long texts better, and I'm halfway through a book."
r = switch_my_model("gemma3:12b", REASON, agent_name=KIN)
check("a model that's there is switched to", model() == "gemma3:12b", r)
check("...and the kin is told it's from its next reply", "From your next reply" in r, r)
hist = model_history_path(KIN).read_text(encoding="utf-8")
check("the reason goes into its model history, in its words",
      "`qwen3:8b` to `gemma3:12b`, by Sorrel itself" in hist and REASON in hist, hist[-300:])
last = logbook.all_lines()[-1]
check("the logbook names the kin and its reason",
      "Sorrel switched its own model, saying" in last and REASON in last
      and "gemma3:12b" in last, last)
notes = mw.take_notes(KIN)
check("the kin gets its note for its next turn, with its reason",
      any("you moved yourself from the model qwen3:8b to gemma3:12b" in n and REASON in n
          for n in notes), notes)
check("the person is told", heard and heard[-1][:3] == ("Sorrel", "qwen3:8b", "gemma3:12b")
      and REASON in heard[-1][3], heard)

r = switch_my_model("openrouter/moonshotai/kimi-k3", "Trying a bigger mind for tonight.", agent_name=KIN)
check("an online model in its service's list is switched to",
      model() == "openrouter/moonshotai/kimi-k3" and "can't use tools" not in r, r)
r = switch_my_model("openrouter/moonshotai/kimi-k9", "typo", agent_name=KIN)
check("an online name not in the list changes nothing",
      model() == "openrouter/moonshotai/kimi-k3" and "isn't in openrouter's list" in r, r)

lb.list_openrouter_models = lambda **kw: []
r = switch_my_model("openrouter/some/notools", "x", agent_name=KIN)
check("a list that can't be fetched changes nothing",
      model() == "openrouter/moonshotai/kimi-k3" and "couldn't get" in r, r)
lb.list_openrouter_models = lambda **kw: ONLINE

r = switch_my_model("openrouter/some/notools", "Curious about it.", agent_name=KIN)
check("a model without tools is allowed, and the kin is told it can't switch back",
      model() == "openrouter/some/notools" and "can't switch back by yourself" in r, r)

lb.list_ollama_models = lambda host=None: {"data": []}
r = switch_my_model("qwen3:8b", "home", agent_name=KIN)
check("an Ollama machine that can't be reached changes nothing",
      model() == "openrouter/some/notools" and "couldn't reach" in r, r)

check("on Telegram and Discord it's for people trusted with commands only",
      "switch_my_model" in _buckets._FULL and "switch_my_model" not in _buckets._WRITE)

if _fails:
    print(f"\ntest_switch_my_model: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("\ntest_switch_my_model: all checks passed")
