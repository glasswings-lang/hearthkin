"""Settings the person had set and something else overrode (22 Dec 2026).
Each check sets a number and looks at what is really used.

Run: python tests/test_settings_really_count.py
"""
import asyncio
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ.setdefault("HEARTHKIN_HOME", tempfile.mkdtemp(prefix="hk-count-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import kin_persistence as kp  # noqa: E402
import llm_backend as lb  # noqa: E402

FAILED = []


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        FAILED.append(name)


KIN = "Sorrel"
kp.agent_dir(KIN).mkdir(parents=True, exist_ok=True)

# ── Reply length, for a kin with tools ─────────────────────────────
SENT = {}
SENTENCE = "This is one plain sentence about the sea. "


def stream(text, tool=None):
    def chat(model, history, *, stream=False, options=None, **kw):
        SENT.update(options or {})
        lb._reset_stop()

        def gen():
            for i in range(0, len(text), 7):
                yield lb.Chunk(content=text[i:i + 7])
            if tool:
                yield lb.Chunk(tool_calls=[{
                    "index": 0, "id": "a", "function": {
                        "name": tool, "arguments": "{}"}}])
            yield lb.Chunk(done=True)
        return gen()
    return chat


def reply(text, cap):
    shown = []
    real, lb.chat = lb.chat, stream(text)
    try:
        r = lb.run_tool_loop(
            "m", [{"role": "user", "content": "hi"}],
            [{"type": "function", "function": {"name": "write_file"}}], {},
            options={"num_predict": cap}, on_content=shown.append)
    finally:
        lb.chat = real
    return r.content, lb.take_cut_off(), "".join(shown)


got, cut, shown = reply(SENTENCE * 400, 500)
check("a reply stops near the person's number", 2000 <= len(got) <= 2500)
check("at the end of a sentence", got.rstrip().endswith("sea."))
check("and is marked as cut off", cut)
check("what's shown is what's kept", shown == got)
check("the request still leaves room to write a file",
      SENT["num_predict"] == lb.TOOL_LOOP_MIN_OUTPUT_TOKENS)
got, cut, _ = reply(SENTENCE * 20, 500)
check("a shorter reply is whole and unmarked",
      got == SENTENCE * 20 and not cut)
f = "Here it is.\n```memory/long.md\n" + "a line of the file\n" * 600 + "```\nDone."
got, cut, _ = reply(f, 500)
check("a long file written in the reply isn't cut", got == f and not cut)
got, cut, _ = reply("<think>" + SENTENCE * 200 + "</think>Hello.", 500)
check("reasoning doesn't use up the reply", got.endswith("Hello.") and not cut)
check("on automatic, a kin with a big window has more room for thinking",
      (lb.tool_reply_room(None), lb.tool_reply_room(32768),
       lb.tool_reply_room(200000), lb.tool_reply_room(1000000))
      == (8000, 8000, 25000, 32000))
_cfg0 = kp.load_json(kp.CONFIG_FILE, kp.DEFAULT_CONFIG)
kp.atomic_write_json(kp.CONFIG_FILE, dict(_cfg0, limit_reply_room_tokens=12345))
reply("Hi.", 500)
check("and the person's own number is the one sent", SENT["num_predict"] == 12345)
kp.atomic_write_json(kp.CONFIG_FILE, _cfg0)
got, cut, _ = reply(SENTENCE * 400, 9000)
check("a number above the file room is left to the provider",
      SENT["num_predict"] == 9000 and not cut)

# ── The rest ───────────────────────────────────────────────────────
import park_keeper as pk  # noqa: E402

ten = "```park\n" + "\n".join(f"look {i}" for i in range(10)) + "\n```"
for n, want in ((2, 2), (999, 10), (0, 10), (None, 6)):
    ran = []
    pk.route_reply(ten, lambda c: ran.append(c) or "ok", moves_max=n)
    check(f"park moves set to {n}: {want} of 10 run", len(ran) == want)

import hearthkin_cron as hc  # noqa: E402

kp.save_agent_config(KIN, {"model": "m", "remote_max_tool_calls": 4,
                           "tool_result_cap": 1234,
                           "heartbeat": {"history_tokens": 0}})
got = {}
real, lb.run_tool_loop = lb.run_tool_loop, \
    lambda *a, **k: got.update(k) or lb.ChatResult(
        content="", thinking="", tool_calls=[], usage={})
try:
    hc._cron_tool_loop("m", [], tools=[], tool_executor={}, kin_name=KIN)
    check("a heartbeat keeps to the kin's tool-call limit",
          got.get("max_tool_calls") == 4)
    got.clear()
    with hc.in_app_wake_limits({"remote_max_tool_calls": 0}):
        hc._cron_tool_loop("m", [], tools=[], tool_executor={}, kin_name=KIN)
    check("0 still means no limit", got.get("max_tool_calls") is None)
finally:
    lb.run_tool_loop = real

kept = {}
real_b, hc._build_messages = hc._build_messages, \
    lambda *a, **k: kept.update(k) or [{"role": "user", "content": "x"}]
real_l, hc._cron_tool_loop = hc._cron_tool_loop, \
    lambda *a, **k: lb.ChatResult(content="", thinking="", tool_calls=[],
                                  usage={})
kp.save_agent_tools(KIN, ["read_file"]) if hasattr(kp, "save_agent_tools") \
    else (kp.agent_dir(KIN) / "tools.json").write_text(
        '{"enabled": ["read_file"]}', encoding="utf-8")
try:
    hc.run_heartbeat(KIN, kp.load_agent_config(KIN))
finally:
    hc._build_messages, hc._cron_tool_loop = real_b, real_l
check("a heartbeat set to bring all that fits does",
      kept.get("history_tokens") == 0)

import turn_steering as ts  # noqa: E402
check("reasoning shown follows its own setting past one message",
      len(ts.reasoning_block("y" * 9000, cfg={"think_max_chars": 6000})) > 6000)

import telegram_bot as tb  # noqa: E402
b = tb.TelegramBot.__new__(tb.TelegramBot)
b.get_config = lambda: {"history_cap": 4}
check("a small Telegram history cap is used as set", b._history_cap() == 4)

import frame_shared as fs  # noqa: E402
kp.save_agent_config(KIN, {"model": "m", "distill_note_tokens": 32768})
big = fs._notes_words(KIN)
kp.save_agent_config(KIN, {"model": "m", "distill_note_tokens": 4096})
check("notes are asked for a length that suits their room",
      big > 12000 and fs._notes_words(KIN) < 1700)

import memory_recall as mr  # noqa: E402
mem = kp.agent_dir(KIN) / "memory"
mem.mkdir(exist_ok=True)
for i in range(6):
    (mem / f"boat{i}.md").write_text(
        "The harbour lantern flickered beside the wooden boat at midnight.",
        encoding="utf-8")
for i in range(12):     # unrelated notes, so the harbour ones stand out
    (mem / f"bread{i}.md").write_text(
        f"Bread recipe number{i} with flour and salt{i}.", encoding="utf-8")
for n in (1, 5):
    kp.save_agent_config(KIN, {"model": "m", "recall_hint_items": n,
                               "recall_max_items": 6,
                               "recall_min_overlap": 1})
    _b, used = mr.build_recall_block(
        KIN, [{"role": "user", "content":
               "the harbour lantern beside the wooden boat at midnight"}],
        budget_tokens=4000, hint=True, hint_items=n, distinctive_frac=1.0)
    check(f"pointers to its notes: set to {n}, {n} given", len(used) == n)

# Discord: pictures reach the kin and come back later.
import discord_bot as db  # noqa: E402
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


class Att:
    content_type, filename, size = "image/png", "a.png", len(PNG)

    async def read(self):
        return PNG


lb_real, lb.model_supports_images = lb.model_supports_images, lambda m: True
d = db.DiscordBot.__new__(db.DiscordBot)
d.agent_name = KIN
d.get_config = lambda: {"model": "m"}
refs = asyncio.run(d._download_images(
    types.SimpleNamespace(attachments=[Att()])))
lb.model_supports_images = lb_real
check("a Discord picture is one the model call can open",
      len(refs) == 1 and kp.attachment_abspath(KIN, refs[0]) is not None)
d._persist_turn(7, "user", "look", False, said="look", attachments=refs)
check("and is still there on a later turn",
      any(t.get("attachments") == refs for t in d._channel_history(7, False)))

src = (Path(__file__).resolve().parent.parent / "discord_bot.py").read_text(
    encoding="utf-8")
check("Discord sends the kin's provider order", "openrouter_provider=" in src)

print()
if FAILED:
    print(f"FAILED {len(FAILED)}: " + "; ".join(FAILED))
    sys.exit(1)
print("test_settings_really_count: all checks passed")
