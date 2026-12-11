# SPDX-License-Identifier: CC0-1.0
"""One list decides what a kin has with nobody watching (10 Dec 2026).

The person had been using "Leave these tools out of scheduled wake-ups" to
keep tools off heartbeats too: "it's what the dialog leads you to believe".
It never reached them: a heartbeat had a short fixed set of its own. Now a
heartbeat gets what a wake-up gets. Pinned:

  * a heartbeat has the kin's own tools, the web and commands included;
  * a tool ticked in the list is left out of heartbeats, as of wake-ups;
  * reach_out and message_kin come with the heartbeat, and the list can
    leave them out too;
  * the tools never given to a wake-up aren't given to a heartbeat;
  * commands follow the wake-up rule, and say "heartbeat" when refused;
  * the window says both: "wake-ups and heartbeats".

Run: python tests/test_heartbeat_tools_follow_list.py
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="hb-tools-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:500])
        _fails.append(label)


import hearthkin_cron as hc  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402
from kin_persistence import (DEFAULT_AGENT_CONFIG, save_agent_config,  # noqa: E402
                             save_kin_tools, load_agent_config)

KIN = "Sorrel"
kin_dir(KIN).mkdir(parents=True, exist_ok=True)
TOOLS = ["read_file", "write_file", "web_search", "fetch_url", "exec",
         "memory_search", "list_processes"]


class R:
    content = "no."
    messages_added = []
    stopped = False


def heartbeat(off, trust="untrusted"):
    cfg = dict(DEFAULT_AGENT_CONFIG, model="test-model", cron_tools_off=off,
               tool_trust=trust)
    save_agent_config(KIN, cfg)
    save_kin_tools(KIN, TOOLS)
    got = {}

    def fake(model, messages, **kw):
        got["names"] = [s["function"]["name"] for s in (kw.get("tools") or [])]
        got["exec"] = (kw.get("tool_executor") or {}).get("exec")
        return R()
    real = hc._cron_tool_loop
    hc._cron_tool_loop = fake
    try:
        hc.run_heartbeat(KIN, load_agent_config(KIN))
    finally:
        hc._cron_tool_loop = real
    return got


got = heartbeat([])
names = set(got.get("names") or [])
check("a heartbeat has the kin's own tools, the web and commands included",
      {"read_file", "write_file", "web_search", "fetch_url", "exec", "memory_search"} <= names,
      sorted(names))
check("...and reach_out and message_kin come with it",
      {"reach_out", "message_kin"} <= names, sorted(names))
check("...but not the tools never given to a wake-up",
      "list_processes" not in names, sorted(names))

got = heartbeat(["fetch_url", "exec", "reach_out"])
names = set(got.get("names") or [])
check("a tool ticked in the list is left out of heartbeats",
      "fetch_url" not in names and "exec" not in names and "web_search" in names,
      sorted(names))
check("...reach_out included, when ticked", "reach_out" not in names
      and "message_kin" in names, sorted(names))

# The same list, the same answer on a wake-up.
_s, _e, wake = hc._load_cron_tools(KIN)
check("a wake-up leaves out the same ticked tools",
      "fetch_url" not in wake and "exec" not in wake and "web_search" in wake, wake)

got = heartbeat([], trust="untrusted")
out = got["exec"]({"command": "dir"}) if got.get("exec") else ""
check("commands follow the wake-up rule, and say it was a heartbeat",
      "NOT RUN" in out and "heartbeat" in out and "nobody was there to ask" in out, out)
out = got["exec"]({"command": "dir", "background": True}) if got.get("exec") else ""
check("...background commands are refused, naming the heartbeat",
      "NOT RUN" in out and "on a heartbeat" in out, out)

# --- every tool is listed, so a tool can be kept out ahead of time (11 Dec) ---
import kin_persistence as kp  # noqa: E402
import tools as kt  # noqa: E402
offer = kp.wake_off_choices(["read_file"], [], ["reach_out"])
check("the list offers every tool, not only the ones switched on",
      set(kt.list_available()) <= set(offer), sorted(set(kt.list_available()) - set(offer)))
check("a tool the kin doesn't have says so",
      kp.wake_off_label("web_search", ["read_file"], ["reach_out"])
      == "web_search (not switched on for this kin yet)"
      and kp.wake_off_label("read_file", ["read_file"], ["reach_out"]) == "read_file"
      and "switched off for this kin" in kp.wake_off_label("message_kin", [], ["reach_out"]))
# Ticked while off, then switched on: still kept out of both.
TOOLS[:] = ["read_file", "write_file", "memory_search"]
got = heartbeat(["web_search"])
TOOLS[:] = ["read_file", "write_file", "memory_search", "web_search"]
got = heartbeat(["web_search"])
names = set(got.get("names") or [])
_s, _e, wake = hc._load_cron_tools(KIN)
check("a tool ticked before it was switched on stays out of heartbeats and wake-ups",
      "web_search" not in names and "web_search" not in wake
      and "memory_search" in names, (sorted(names), wake))

src = (ROOT / "dialogs" / "tool_settings.py").read_text(encoding="utf-8")
check("the window says both", "Leave these tools out of scheduled wake-ups and heartbeats" in src
      and "Tools left out of wake-ups and heartbeats" in src)

if _fails:
    print(f"\ntest_heartbeat_tools_follow_list: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("\ntest_heartbeat_tools_follow_list: all checks passed")
