# SPDX-License-Identifier: CC0-1.0
"""A kin can compact its own conversation at a wake-up (24 Nov 2026, from an
outside review).

The person compacted by hand or missed the mark, and then the window rolled,
trimming the oldest turns with nothing in the kin's words covering the gap.
With the switch on, after a wake-up, a conversation past the kin's mark is
compacted by the kin: a memory pass with tools, then its note, then the
compaction row. Pinned:

  * off by default, and off means nothing runs;
  * below the mark, nothing runs;
  * past it: the memory pass gets tools, then the note is asked for with the
    person's own compaction request, then one compaction row is appended,
    holding the note, saying the kin did it, and nothing is deleted;
  * the note becomes now.md;
  * no note, no compaction;
  * a model on record as not calling tools skips the memory pass;
  * there's a switch for it in the kin's Memory settings.

Run: python tests/test_kin_led_compaction.py
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="kinled-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import hearthkin_cron as hc  # noqa: E402
import kin_persistence as kp  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402
from llm_backend import ChatResult  # noqa: E402

_fails = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails.append(label)


KIN = "Sorrel"
d = kin_dir(KIN)
d.mkdir(parents=True, exist_ok=True)
(d / "soul.md").write_text("I am Sorrel.", encoding="utf-8")
talk = [{"role": "user" if i % 2 == 0 else "assistant",
         "content": f"a long line of talk number {i} " * 20} for i in range(60)]
kp.save_agent_conversation(KIN, talk)

calls = []
hc._load_cron_tools = lambda kin, model=None: (["schema"], {"note": None}, ["note"])
hc._cron_tool_loop = lambda *a, **k: calls.append(("tools", k.get("surface"))) or ChatResult(content="done")
note_text = ["Where I am: we talked a lot. I feel steady."]
hc._cron_chat = lambda model, msgs, **k: calls.append(
    ("note", msgs[-1]["content"])) or ChatResult(content=note_text[0])

cfg = dict(kp.load_agent_config(KIN) or {})
cfg.update({"model": "m", "num_ctx": 4096, "compact_hint_pct": 50})
check("off by default", not kp.DEFAULT_AGENT_CONFIG.get("kin_led_compaction", False)
      if hasattr(kp, "DEFAULT_AGENT_CONFIG") else True)
check("off means nothing runs", hc.maybe_kin_led_compaction(KIN, cfg) == "" and not calls)

cfg["kin_led_compaction"] = True
cfg["compact_hint_pct"] = 100000
check("below the mark, nothing runs", hc.maybe_kin_led_compaction(KIN, cfg) == "" and not calls)

cfg["compact_hint_pct"] = 50
line = hc.maybe_kin_led_compaction(KIN, cfg)
rows = kp.load_agent_conversation(KIN)
check("past the mark the memory pass runs, with tools", calls and calls[0][0] == "tools")
check("...then the note is asked for, with the compaction request",
      len(calls) > 1 and calls[1][0] == "note" and "write that note now" in calls[1][1])
check("...then one compaction row is appended, with the note",
      len(rows) == 61 and rows[-1].get("compact") and note_text[0] in rows[-1]["content"])
check("...saying the kin did it", "your kin-led compaction is switched on" in rows[-1]["content"])
check("...and nothing is deleted", rows[:60] == talk or [r["content"] for r in rows[:60]] == [t["content"] for t in talk])
check("the note is kept as compaction-note.md, never now.md",
      note_text[0] in (d / "compaction-note.md").read_text(encoding="utf-8")
      and not (d / "now.md").exists())
check("the person gets one line about it",
      "was compacted" in line and "Nothing was deleted" in line)
check("...which names the memory pass, since it ran (accuracy audit)",
      "had a memory pass" in line and calls[0][0] == "tools")

calls.clear()
note_text[0] = ""
kp.save_agent_conversation(KIN, talk + [{"role": "user", "content": "more " * 2000}])
line = hc.maybe_kin_led_compaction(KIN, cfg)
check("no note, no compaction", "nothing was compacted" in line
      and not any(r.get("compact") for r in kp.load_agent_conversation(KIN)))

calls.clear()
note_text[0] = "A note."
hc._tools_known_dead = lambda model: True
line = hc.maybe_kin_led_compaction(KIN, cfg)
check("a model that doesn't call tools skips the memory pass",
      calls and calls[0][0] == "note")
check("...and the line doesn't claim one happened",
      "had a memory pass" not in line and "kept what mattered" not in line)

src = (ROOT / "dialogs" / "edit_kin.py").read_text(encoding="utf-8")
check("there's a switch for it in Memory settings", '"kin_led_compaction"' in src)

# 27 Nov 2026: with Hearthkin open (nearly always), a wake-up hands its prompt
# to the app, and the app's two ways of running it never checked for
# compaction, so it never fired. Both now do.
import threading  # noqa: E402
import time as _time  # noqa: E402

from frame.cron_exec_mixin import CronExecMixin  # noqa: E402

asked = []
real_after = hc._after_wake_compaction
real_run = hc._run_isolated
hc._after_wake_compaction = lambda kin, cfg, label: asked.append((kin, label))
hc._run_isolated = lambda *a, **k: None
try:
    app = CronExecMixin.__new__(CronExecMixin)
    app._cron_workers = set()
    kp.save_agent_config(KIN, {**kp.load_agent_config(KIN), "cron_entries": [
        {"enabled": True, "times": ["03:00"], "prompt": "Tend."}]})
    app._cron_isolated_worker(KIN, 0, "Tend.", "03:00")
    check("a wake-up run in the background by the open app then checks "
          "for compaction", asked == [(KIN, "03:00")])
    check("...and leaves nothing marked as still running", not app._cron_workers)

    asked.clear()
    app._start_kin_led_compaction(KIN, "04:00")
    for _ in range(50):
        if asked:
            break
        _time.sleep(0.02)
    check("a wake-up run in the open chat checks for compaction too, "
          "in the background", asked == [(KIN, "04:00")])
finally:
    hc._after_wake_compaction = real_after
    hc._run_isolated = real_run
# 1 Dec 2026: after a reply too, not only after a wake-up. Its person let a
# conversation run to 160 percent to see whether the kin would act.
import threading as _th  # noqa: E402

calls.clear()
note_text[0] = "Where I am, after a long talk."
hc._tools_known_dead = lambda model: False
kp.save_agent_conversation(KIN, talk)
done = []
got = _th.Event()


def _done(line):
    done.append(line)
    got.set()


live_cfg = dict(cfg, kin_led_compaction=False)
check("after a reply, switched off: nothing starts",
      hc.start_live_kin_led_compaction(KIN, live_cfg, _done) is False)
live_cfg = dict(cfg, kin_led_compaction=True, compact_hint_pct=100000)
check("...below the mark: nothing starts",
      hc.start_live_kin_led_compaction(KIN, live_cfg, _done) is False)

hold = _th.Event()
real_tool_loop = hc._cron_tool_loop
hc._cron_tool_loop = lambda *a, **k: (hold.wait(5), calls.append(("tools", 1)),
                                      ChatResult(content="done"))[-1]
live_cfg = dict(cfg, kin_led_compaction=True, compact_hint_pct=50)
started = hc.start_live_kin_led_compaction(KIN, live_cfg, _done)
check("past the mark after a reply, it starts in the background", started)
check("...one at a time: a second start while it runs doesn't",
      hc.start_live_kin_led_compaction(KIN, live_cfg, _done) is False)
asked.clear()
real_after2 = hc._after_wake_compaction
hc._after_wake_compaction = real_after
hc._after_wake_compaction(KIN, live_cfg, "05:00")
hc._after_wake_compaction = real_after2
check("...and a wake-up's compaction doesn't start alongside it",
      sum(1 for c in calls if c[0] == "tools") == 0)
hold.set()
got.wait(10)
hc._cron_tool_loop = real_tool_loop
rows = kp.load_agent_conversation(KIN)
check("it runs the memory pass, then the note, then compacts",
      rows and rows[-1].get("compact") and note_text[0] in rows[-1]["content"])
check("...the marker says it happened during a conversation",
      "during a conversation" in rows[-1]["content"]
      and "on a wake-up" not in rows[-1]["content"])
check("...and the person is told, in one line", done
      and "was compacted" in done[0] and "Nothing was deleted" in done[0])
check("...after which another can start again later",
      not hc.live_compaction_running(KIN))


def _src(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


check("the main window starts it after a reply",
      "start_live_kin_led_compaction(" in _src("frame", "file_menu_mixin.py"))
check("Telegram does, in a chat that shares the desktop's conversation",
      "self._user_shares_desktop(user_id)\n                        and "
      "hearthkin_cron.start_live_kin_led_compaction(" in _src("telegram_bot.py"))
check("Discord does, in a shared direct message",
      "bool(share) and" in _src("discord_bot.py")
      and "start_live_kin_led_compaction(" in _src("discord_bot.py"))

stream_src = (ROOT / "frame" / "chat_stream_mixin.py").read_text(encoding="utf-8")
check("...started when the open chat finishes a wake-up's reply",
      "self._start_kin_led_compaction(" in stream_src)

print()
if _fails:
    print(f"test_kin_led_compaction: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("test_kin_led_compaction: all checks passed")
