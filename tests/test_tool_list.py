# SPDX-License-Identifier: CC0-1.0
"""One list of tools, and nothing about a tool typed out anywhere else
(tool_list.py, 29 Dec 2026: "so it *can't* drift").

  * every file in tools/ has a row, and every row a file;
  * no other file lists tools by name to decide who gets what, or where;
  * the windows and every surface are asked, for real, for a kin that has every
    tool, and each answers with the whole list but what its row says it can't.

Run: python tests/test_tool_list.py
"""

import ast
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="toollist-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import tool_list  # noqa: E402
import tools  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        print("     " + str(detail))
        _fails.append(label)


ALL = set(tool_list.TOOLS)
files = {p.stem for p in (ROOT / "tools").glob("*.py") if not p.stem.startswith("_")}
check("every file in tools/ has a row, and every row a file", files == ALL,
      f"no row: {sorted(files - ALL)}; no file: {sorted(ALL - files)}")
check("the registry is that list", list(tools._REGISTRY) == list(tool_list.TOOLS))

# Frozen or plain sets of three or more tools, anywhere else, are a second copy of
# something a row should say. (What a sentence most likely meant is guessing at
# words, not a rule about tools, so those files are left out, each by name.)
ABOUT_WORDS = {"chat_helpers.py", "turn_steering.py", "telegram_bot.py",
               "toolless_memory.py", "llm_backend.py"}
copies = []
for p in [*ROOT.glob("*.py"), *ROOT.glob("*.pyw"), *(ROOT / "frame").glob("*.py"),
          *(ROOT / "dialogs").glob("*.py"), *(ROOT / "tools").glob("*.py")]:
    if p.name == "tool_list.py" or p.name in ABOUT_WORDS:
        continue
    for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
        if isinstance(n, (ast.Set, ast.Dict)):
            names = [e.value for e in (n.keys if isinstance(n, ast.Dict) else n.elts)
                     if isinstance(e, ast.Constant) and e.value in ALL]
            if len(names) >= 3 and not (
                    p.name == "_buckets.py" and "write_file" in names) and not (
                    p.name == "hearthkin_cron.py" and isinstance(n, ast.Dict)):
                copies.append(f"{p.name}:{n.lineno} {names}")
check("nobody else keeps a list of their own", not copies, copies)

# ---- every surface, really asked
import hearthkin_cron as hc  # noqa: E402
import kin_persistence as kp  # noqa: E402
from tools._buckets import speaker_tools  # noqa: E402

KIN = "Sorrel"
kp.create_agent(KIN)
kp.save_kin_tools(KIN, [t for t in ALL if t not in tool_list.having("moment")])
have = kp.load_kin_tools(KIN)
import llm_backend  # noqa: E402
llm_backend.model_supports_images = lambda *_a: True


def names(got):
    return {s["function"]["name"] for s in got[0]}


cfg = kp.load_agent_config(KIN)
said = speaker_tools(have, kp.proactive_on_for(cfg), sorted(ALL), is_me=True)
ctx = {"agent_name": KIN}
surfaces = {
    "the main window": tools.load_tools(have, context=ctx, model="m",
                                        person_present=True),
    "a room": tools.load_tools(have, context=ctx, model="m",
                               granted=sorted(tool_list.having("moment"))),
    "Telegram": tools.load_tools(said, context=ctx, model="m", granted=said),
    "Discord": tools.load_tools(said, context=ctx, model="m", granted=said),
}
for where, got in surfaces.items():
    check(f"{where} has every tool", names(got) == ALL, ALL ^ names(got))
loader = next(f for n, f in vars(hc).items()
              if callable(f) and getattr(f, "__code__", None)
              and "cron_tools_off" in f.__code__.co_consts
              and "load_cron_tools" in f.__code__.co_consts)
got = loader(KIN)
check("a wake-up has every tool whose row says it works on one",
      names(got) == ALL - tool_list.NOT_ON_WAKE_UPS,
      (ALL - tool_list.NOT_ON_WAKE_UPS) ^ names(got))
hb = tools.load_tools([t for t in have if t not in hc._CRON_TOOL_DENYLIST],
                      context=ctx, model="m", proactive_wake=True)
check("so has a heartbeat", names(hb) == ALL - tool_list.NOT_ON_WAKE_UPS)
check("the words for what a kin did come from its row",
      hc._heartbeat_did([{"role": "assistant", "tool_calls": [
          {"id": str(i), "function": {"name": n, "arguments": a}}
          for i, (n, a) in enumerate((
              ("read_file", '{"path": "a/b.md"}'), ("read_file", "{}"),
              ("find_text", '{"path": ".", "text": "x"}'),
              ("message_kin", "{}"), ("tff", "{}"),
              ("set_wakeup", "{}")))]}])
      == ["you read b.md", "you read a file", 'you searched for "x"',
          "you used tff", "you set yourself a wake-up"])

print()
print(f"{len(_fails)} FAILED" if _fails else "ALL PASS")
sys.exit(1 if _fails else 0)
