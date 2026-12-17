# SPDX-License-Identifier: CC0-1.0
"""Every tool follows the person speaking, one tick list per person
(17 Dec 2026).

The person: "the real solution here would be to make every tool gated on a
per user basis ... it's confusing as hell", and "We can and should use the
same tools list everywhere. the presets are the confusing ones." Until then
tools came from a level (None / Read / Write / Full), except reach_out and
message_kin, which came from the PLACE: never in a group, even on the
person's own turn.

Pinned:
  * a level opens as the ticks it gave; "This is me" also gets message_kin,
    which they had in their own direct message;
  * a turn gets the kin's tools that the speaker's ticks allow, reach_out
    and message_kin included, the same in a direct message and a group;
    a tool the kin has switched off, or doesn't have, stays out;
  * load_tools grants the ticked proactive tools on a chat turn, and a
    "This is me" letter doesn't count against the daily limit;
  * what used to ask for a level now asks for tools: writing, commands;
  * the one-time change at start turns saved levels into ticks, writes it
    in the logbook, and leaves lists alone;
  * the person window (when wx is available on the hidden desktop) lists
    every tool, ticks the saved ones, starts a new person with none, and
    saves a list.

Run: python tests/test_per_person_tools.py
(the window part: python tests/_gui_runner.py tests/test_per_person_tools.py)
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="perperson-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import kin_persistence as kp  # noqa: E402
import tools as kin_tools  # noqa: E402
from tools import _buckets as B  # noqa: E402
from tools._person_settings import load_person  # noqa: E402
from hearthkin_paths import kin_dir, logs_dir  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail).replace("\n", "\n     "))
        _fails.append(label)


# -- levels become ticks -------------------------------------------------------
check("an old level opens as the ticks it gave",
      B.level_to_ticks("read") == sorted(B.BUCKETS["read"]))
check("...'none' as no ticks", B.level_to_ticks("none") == [])
check("...and 'This is me' also gets message_kin, which they had in their "
      "own direct message",
      "message_kin" in B.level_to_ticks("full", is_me=True)
      and "message_kin" not in B.level_to_ticks("full"))
check("a ticked list stays as it is",
      B.level_to_ticks(["web_search", "read_file"]) == ["read_file",
                                                        "web_search"])
check("a saved list survives loading (it used to become 'none')",
      load_person({"user_tools": {"7": ["read_file"]}}, "telegram", "7")
      ["bucket"] == ["read_file"])

# -- what a turn gets -------------------------------------------------------------
kin_list = ["read_file", "write_file", "exec"]
got = B.speaker_tools(kin_list, ("reach_out", "message_kin"),
                      ["read_file", "message_kin", "web_search"])
check("a turn gets the kin's tools the speaker's ticks allow, message_kin "
      "included", got == ["read_file", "message_kin"], got)
got = B.speaker_tools(kin_list, ("reach_out",), ["message_kin", "read_file"])
check("...not one the kin has switched off in its Tools tab",
      got == ["read_file"], got)
check("...and nothing at all for a kin with no tools of its own, so a model "
      "that can't call tools is never sent into a tool exchange",
      B.speaker_tools([], ("message_kin",), ["message_kin"], True) == [])
check("...and nothing for someone with no ticks",
      B.speaker_tools(kin_list, ("message_kin",), []) == [])
check("what asked for Write now asks for a writing tool",
      B.can_write(["note"]) and not B.can_write(["read_file"])
      and B.can_write("write"))
check("what asked for Full now asks for running commands",
      B.runs_commands(["exec"]) and not B.runs_commands(["write_file"])
      and B.runs_commands("full"))

# -- load_tools grants ticked proactive tools on a chat turn ---------------------
KIN = "Sorrel"
kin_dir(KIN).mkdir(parents=True, exist_ok=True)
kp.save_agent_config(KIN, {"model": "test-model"})
_s, ex = kin_tools.load_tools(["read_file", "message_kin"],
                              context={"agent_name": KIN},
                              granted=["read_file", "message_kin"],
                              speaker_is_me=False)
check("a chat turn gets message_kin when the speaker has it ticked",
      "message_kin" in ex, sorted(ex))
_s, ex = kin_tools.load_tools(["read_file", "message_kin"],
                              context={"agent_name": KIN})
check("...and not without the tick (granted nothing)",
      "message_kin" not in ex, sorted(ex))
import inspect  # noqa: E402
src = inspect.getsource(kin_tools.load_tools)
check("a 'This is me' speaker's letters don't count against the daily limit",
      "if speaker_is_me:" in src and 'context["kin_mail_prompted"] = True'
      in src)

# -- the surfaces use the shared rule ------------------------------------------
tg = (ROOT / "telegram_bot.py").read_text(encoding="utf-8")
dc = (ROOT / "discord_bot.py").read_text(encoding="utf-8")
check("Telegram's direct messages and groups both use the speaker's ticks",
      tg.count("self._speaker_tools(kin_tool_names, user_id)") >= 3
      and "granted=effective_tools" in tg)
check("...with no special case adding message_kin by place",
      'effective_tools = list(effective_tools) + ["message_kin"]' not in tg)
check("Discord too", "enabled = speaker_tools(_kin_tools, proactive_on_for(cfg), "
      "bucket," in dc and "granted=enabled" in dc)
check("a 'This is me' level not yet changed into ticks still gets message_kin",
      "message_kin" in B.speaker_tools(["read_file"], ("message_kin",),
                                       "full", True))
check("nothing asks for a level any more",
      '("write", "full")' not in tg and '("write", "full")' not in dc
      and '== "full"' not in tg)

# -- the one-time change at start --------------------------------------------------
cfg = kp.load_agent_config(KIN)
cfg["telegram"] = {"allow_from": [1, 2, 3],
                   "user_tools": {"1": "full", "2": "read",
                                  "3": ["web_search"]},
                   "user_is_operator": {"1": True}}
kp.save_agent_config(KIN, cfg)
n = kp.person_levels_to_ticks(KIN)
tools_now = kp.load_agent_config(KIN)["telegram"]["user_tools"]
check("levels saved before are turned into ticks once, at start",
      n == 2 and isinstance(tools_now["1"], list)
      and isinstance(tools_now["2"], list), tools_now)
check("...'This is me' keeps message_kin",
      "message_kin" in tools_now["1"], tools_now["1"])
check("...a list is left alone", tools_now["3"] == ["web_search"])
check("...and a second run changes nothing", kp.person_levels_to_ticks(KIN) == 0)
book = "".join(p.read_text(encoding="utf-8")
               for p in (logs_dir() / "what-changed").glob("*.txt"))
check("...written in the logbook", "ticked lists of tools" in book,
      book[-400:])

# -- the window ----------------------------------------------------------------------
if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() in ("1", "true", "yes"):
    import wx
    app = wx.App()
    kp.save_kin_tools(KIN, ["read_file", "write_file", "exec"])
    from dialogs.person_window import PersonWindow
    sec = {"allow_from": [1], "user_tools": {"1": "read"}}
    w = PersonWindow(None, "telegram", "1", load_person(sec, "telegram", "1"),
                     kin=KIN)
    names = w._tool_names
    ticked = [x for i, x in enumerate(names) if w.tools_ticks.IsChecked(i)]
    check("the person window lists every tool",
          set(kin_tools.list_available()) <= set(names), names)
    check("...ticks what was saved (a level opens as its ticks)",
          ticked == sorted(B.BUCKETS["read"]), ticked)
    check("...says when the kin doesn't have a tool",
          "(not switched on for this kin yet)" in w.tools_ticks.GetItemText(
              names.index("web_search")))
    i = names.index("write_file")
    w.tools_ticks.Check(i, True)
    check("...and saves a list", "write_file" in w.get_settings()["bucket"]
          and isinstance(w.get_settings()["bucket"], list))
    w.Destroy()
    w = PersonWindow(None, "telegram", "", None, kin=KIN)
    check("a new person starts with nothing ticked",
          not any(w.tools_ticks.IsChecked(i)
                  for i in range(len(w._tool_names))))
    w.Destroy()
else:
    print("(window checks skipped: run with tests/_gui_runner.py)")

if _fails:
    print(f"\n{len(_fails)} check(s) failed")
    sys.exit(1)
print("\ntest_per_person_tools: all checks passed")
