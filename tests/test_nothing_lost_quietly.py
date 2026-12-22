"""The four places words could be lost without anyone being told (22 Dec 2026):

  1. A kin shown part of a file, because its answer limit cut the read, was
     allowed to replace the whole file.
  2. Consolidate saved a rewrite over a kin's memory even if it was cut off
     or empty, with no copy kept.
  3. Later parts of a long Telegram or Discord reply could fail to send and
     be reported as sent.
  4. A kin without tools was shown the first 6,000 characters of its notes,
     and all of them were filed away.

Run: python tests/test_nothing_lost_quietly.py
"""
import asyncio
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ.setdefault("HEARTHKIN_HOME", tempfile.mkdtemp(prefix="hk-lost-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import kin_persistence as kp  # noqa: E402
import llm_backend  # noqa: E402
import tools as T  # noqa: E402

FAILED = []


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        FAILED.append(name)


KIN = "Birch"
home = kp.agent_dir(KIN)
home.mkdir(parents=True, exist_ok=True)
kp.save_agent_config(KIN, {"model": "m", "tool_result_cap": 8000})


# ── 1. reading and replacing files ─────────────────────────────────

def turn(calls, cap):
    """One kin turn that makes `calls` one after another; returns answers."""
    schemas, ex = T.load_tools(["read_file", "write_file", "find_text",
                                "list_directory"],
                               context={"agent_name": KIN})
    it = iter(calls)
    answers = []

    def fake_chat(model, history, **kw):
        c = next(it, None)
        tc = [] if c is None else [{
            "id": "x", "function": {"name": c[0], "arguments": c[1]}}]
        return llm_backend.ChatResult(content="" if tc else "done",
                                      thinking="", tool_calls=tc, usage={})
    real = llm_backend.chat
    llm_backend.chat = fake_chat
    try:
        llm_backend.run_tool_loop(
            "m", [{"role": "user", "content": "go"}], schemas, ex,
            tool_result_cap=cap, max_iterations=60,
            on_tool_call=lambda n, a, r, e: answers.append(r))
    finally:
        llm_backend.chat = real
    return answers


journal = home / "journal.md"
LINES = [f"Day {i}: " + "words " * 12 for i in range(1, 401)]
journal.write_text("\n".join(LINES), encoding="utf-8", newline="")

a = turn([("read_file", {"path": "journal.md"}),
          ("write_file", {"path": "journal.md", "content": "gone"})], 8000)
check("a long file comes as a page that fits the limit", len(a[0]) <= 8000)
check("the page says how to read on", "Read on with start_line=" in a[0])
check("replacing it after seeing one page is refused", "refused" in a[1])
check("the file is untouched", journal.read_text(encoding="utf-8")
      == "\n".join(LINES))

# A page never ends mid-line, and following the advice reaches the end.
import re  # noqa: E402
calls, start, pages = [], 0, 0
while True:
    r = turn([("read_file", {"path": "journal.md", "start_line": start})],
             8000)[0]
    pages += 1
    calls.append(("read_file", {"path": "journal.md", "start_line": start}))
    m = re.search(r"Read on with start_line=(\d+)", r)
    if not m or pages > 20:
        break
    start = int(m.group(1))
check("following the advice reaches the end in a few pages",
      "(end of file)" in r and 2 < pages < 10)
a = turn(calls + [("write_file", {"path": "journal.md", "content": "new"})],
         8000)
got = "\n".join(re.sub(r"\n\n\[read_file:.*", "", x, flags=re.S).rstrip("\n")
                for x in a[:-1])
check("the pages together are the whole file", got == "\n".join(LINES))
check("once every page is read, replacing it is allowed",
      "refused" not in a[-1] and journal.read_text(encoding="utf-8") == "new")

journal.write_text("\n".join(LINES), encoding="utf-8", newline="")
a = turn(calls[:1] + calls[2:]
         + [("write_file", {"path": "journal.md", "content": "x"})], 8000)
check("skipping a page in the middle is still refused", "refused" in a[-1])
a = turn([("read_file", {"path": "journal.md"}),
          ("write_file", {"path": "journal.md", "content": "whole"})], 0)
check("no limit: read whole, then replace, still works",
      "refused" not in a[1] and "whole file (400 lines" in a[0])
long = home / "one-line.md"
long.write_text("word " * 6000, encoding="utf-8")
a = turn([("read_file", {"path": "one-line.md"}),
          ("write_file", {"path": "one-line.md", "content": "x"})], 8000)
check("one enormous line is shown in part and never counts as read",
      "only the first" in a[0] and len(a[0]) <= 8000 and "refused" in a[1])

for i in range(300):
    (home / "many").mkdir(exist_ok=True)
    (home / "many" / f"a-rather-long-file-name-{i:03}.md").write_text("needle")
a = turn([("find_text", {"text": "needle", "path": "many",
                         "max_results": 200})], 3000)
check("a cut answer keeps the tool's own advice at the end",
      "truncated at 3,000" in a[0] and "Narrow the path" in a[0])


# ── 2. Consolidate ─────────────────────────────────────────────────

import frame_shared  # noqa: E402


def consolidate(text, cut):
    seen = {}

    def fake(model, messages, *, options=None, **kw):
        seen.update(options or {})
        llm_backend._STOP.cut = cut
        return llm_backend.ChatResult(content=text, thinking="",
                                      tool_calls=[], usage={})
    real, frame_shared.llm_backend.chat_collect = \
        frame_shared.llm_backend.chat_collect, fake
    o, frame_shared.ollama = frame_shared.ollama, object()
    try:
        return frame_shared.consolidate_memory_blocking(
            "old memory", "m", {}, kin_name=KIN), seen
    except RuntimeError as e:
        return e, seen
    finally:
        frame_shared.llm_backend.chat_collect = real
        frame_shared.ollama = o


r, seen = consolidate("half a mem", True)
check("a cut-off rewrite is refused", isinstance(r, RuntimeError)
      and "unchanged" in str(r))
check("an empty rewrite is refused",
      isinstance(consolidate("  ", False)[0], RuntimeError))
check("a finished one is accepted", "tidy" in str(consolidate("tidy", False)[0]))
kp.save_agent_config(KIN, {"model": "m", "distill_note_tokens": 12345})
check("its room is the kin's own room-for-notes setting",
      consolidate("tidy", False)[1].get("num_predict") == 12345)

from frame.memory_mixin import MemoryMixin  # noqa: E402


class Win(MemoryMixin):
    def __init__(self):
        self.said, self._last_consolidation_at = [], {}
    _release_distill_slot = _invalidate_kin_text_cache = _set_status = \
        lambda self, *a: None
    _dialog_for = lambda self, a: None

    def _announce_problem(self, t):
        self.said.append(t)


kp.save_memory(KIN, "the old memory")
w = Win()
w._on_consolidate_done(KIN, "the tidy memory", None, "the old memory")
copies = [p.read_text(encoding="utf-8")
          for p in (home / "backups").glob("memory.md*.bak")]
check("a good one is saved", kp.load_memory(KIN) == "the tidy memory")
check("the old memory is kept as a copy", "the old memory" in copies)
w._on_consolidate_done(KIN, "older idea", None, "the old memory")
check("memory that changed meanwhile isn't overwritten, and it's said",
      kp.load_memory(KIN) == "the tidy memory" and w.said)


# ── 3. replies that don't send ─────────────────────────────────────

import telegram_bot as tb  # noqa: E402
import time as _time  # noqa: E402
_time_sleep, _time.sleep = _time.sleep, lambda s: None


def telegram(fail):
    """A bot whose nth send is handled by fail(n, text)."""
    out, n = [], [0]

    def api(token, method, params=None, **kw):
        n[0] += 1
        fail(n[0], method, params["text"])
        out.append((method, params["text"]))
        return {"result": {"message_id": n[0]}}
    tb.telegram_api_call = api
    b = tb.TelegramBot.__new__(tb.TelegramBot)
    b.agent_name = KIN
    b.get_config = lambda: {"bot_token": "t"}
    return b, out


LONG = "\n".join(f"line {i} " + "talk " * 30 for i in range(80))


def whole(out):
    seen = {}
    for k, (m, t) in enumerate(out):
        seen[k] = t
    return "\n".join(seen.values())


real_api = tb.telegram_api_call


def once(at):
    def f(n, method, text):
        if n == at:
            raise OSError("connection dropped")
    return f


for at in (1, 2, 3, 4):
    b, out = telegram(once(at))
    ed = b._make_stream_editor(5)
    ed.feed(LONG[:50])
    if not ed.finalize(LONG):
        b._send_chunked(5, LONG)
    said = whole(out)
    check(f"a long reply survives one dropped connection (call {at})",
          all(f"line {i} " in said for i in range(80)))

b, out = telegram(once(3))
ed = b._make_stream_editor(5)
ed.feed("I will look. ")
ed.feed(LONG)
ed.reset_turn()
check("so does what it said before using a tool",
      all(f"line {i} " in whole(out) for i in range(80)))


def dead(n, method, text):
    if n > 2:
        raise OSError("no network")


b, out = telegram(dead)
check("when it can't be sent, the sender says so",
      b._send_chunked(5, LONG) is False)
tb.telegram_api_call = lambda token, m, p=None, **k: (
    out.append((m, p["text"])), {"result": {"message_id": 1}})[1]
out.clear()
b._send_chunked(5, "hello")
check("and the person is told as soon as anything gets through",
      "couldn't be sent" in out[0][1] and out[1][1] == "hello")
out.clear()
b._send_chunked(5, "hello again")
check("told once, not every time", [t for _m, t in out] == ["hello again"])
tb.telegram_api_call = real_api
_time.sleep = _time_sleep

import discord_bot as db  # noqa: E402


class Chan:
    id = 9

    def __init__(self, bad):
        self.bad, self.n, self.out = bad, 0, []

    async def send(self, t):
        self.n += 1
        if self.bad(self.n):
            raise OSError("dropped")
        self.out.append(t)


async def discord_send(bad):
    b = db.DiscordBot.__new__(db.DiscordBot)
    b.agent_name = KIN
    c = Chan(bad)
    real, db.asyncio.sleep = db.asyncio.sleep, (lambda s, _r=asyncio.sleep: _r(0))
    try:
        await b._send_chunked(c, LONG)
    finally:
        db.asyncio.sleep = real
    return "\n".join(c.out)

said = asyncio.run(discord_send(lambda n: n == 2))
check("Discord tries a dropped piece again",
      all(f"line {i} " in said for i in range(80)) and "couldn't" not in said)
said = asyncio.run(discord_send(lambda n: 2 <= n <= 4))
check("and says so when it really can't", "couldn't be sent" in said)


# ── 4. notes for a kin without tools ───────────────────────────────

import toolless_memory as tlm  # noqa: E402

kp.save_agent_config(KIN, {"model": "m", "tool_result_cap": 5000})
for i in range(1, 7):
    kp.append_staging(KIN, "desktop", f"NOTE{i} " + "about the garden " * 100)
_p, secs = kp.split_staging_sections(kp.load_staging(KIN, "desktop"))
check("six notes are waiting", len(secs) == 6)
block, shown = tlm.build_block(KIN)
n = shown.get("desktop")
check("only as many as fit are shown, whole", 1 <= n < 6
      and all((f"NOTE{i} " in block) == (i <= n) for i in range(1, 7))
      and "stay pending" in block)
_r, archived = tlm.commit(
    KIN, "```memory/garden.md\nThe garden is thriving.\n```", [],
    shown_scopes=shown)
left = kp.load_staging(KIN, "desktop") or ""
check("the shown ones are filed away", archived == ["desktop"]
      and "NOTE1 " not in left)
check("the ones it didn't see are still waiting",
      all((f"NOTE{i} " in left) == (i > n) for i in range(1, 7)))

print()
if FAILED:
    print(f"FAILED {len(FAILED)}: " + "; ".join(FAILED))
    sys.exit(1)
print("test_nothing_lost_quietly: all checks passed")
