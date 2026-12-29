# SPDX-License-Identifier: CC0-1.0
"""Being told Ollama isn't answering only when a kin needs it (29 Dec 2026).

Run: python tests/test_ollama_missing.py
"""

import os
import sys
import tempfile

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="ollamamiss-")
os.environ.pop("OLLAMA_HOST", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import kin_persistence as kp  # noqa: E402
import model_utils as mu  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        print("     " + repr(detail))
        _fails.append(label)


def put(kin, **k):
    if kin not in kp.list_agents():
        kp.create_agent(kin)
    cfg = kp.load_agent_config(kin)
    cfg.update(k)
    kp.save_agent_config(kin, cfg)


kp.save_ollama_hosts([("Studio", "http://192.168.1.50:11434")])
put("Bracken", model="openrouter/some/model",
    ollama_host_name="http://192.168.1.50:11434")
check("kin on online services need no Ollama, whatever machine they once had",
      mu.ollama_machines_needed() == {}, mu.ollama_machines_needed())
put("Fennel", model="gemma3:12b", ollama_host_name="Studio")
put("Sorrel", model="qwen3:8b")
put("Tansy", model="qwen3:8b")
need = mu.ollama_machines_needed()
check("each machine is asked for once, for the kin that run on it", need == {
    "http://192.168.1.50:11434": [("Fennel", "gemma3:12b")],
    "http://localhost:11434": [("Sorrel", "qwen3:8b"), ("Tansy", "qwen3:8b")]},
    need)
t, m, here = mu.ollama_missing_words(
    {k: v for k, v in need.items() if "192" in k})
check("another computer: it's named, and nobody's sent to download anything",
      t == "Fennel can't reply right now" and "Studio" in m and not here
      and "Bracken" not in m and "pull" not in m, (t, m))
t, m, here = mu.ollama_missing_words(
    {k: v for k, v in need.items() if "localhost" in k})
check("this computer: it says how to get what those kin really use",
      here and "Sorrel and Tansy can't reply" in m
      and m.count("ollama pull qwen3:8b") == 1 and "ollama.com" in m, m)
check("nothing answering is a no, not a crash",
      mu.ollama_answers("http://127.0.0.1:9", timeout=1) is False)

print()
print(f"{len(_fails)} FAILED" if _fails else "ALL PASS")
sys.exit(1 if _fails else 0)
