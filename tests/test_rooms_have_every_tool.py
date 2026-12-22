# SPDX-License-Identifier: CC0-1.0
"""A kin in a room can reach out and write to another kin (22 Dec 2026).

The person, in a room of six: "could those of you who have the reach_out tool
use it to put it into my individual chat with you?" None of them had it.
"Every tool follows the person speaking" (17 Dec 2026) had been built for
Telegram and Discord only; rooms were left out and the person wasn't told,
and the main window had message_kin but not reach_out.

Pinned, through the room's own turn code:
  * a room turn has reach_out and message_kin beside the kin's own tools, and
    is told so; one switched off in the kin's Tools tab stays off;
  * reach_out from a room lands in that kin's own conversation;
  * letters don't count against the daily limit, except on Auto-continue;
  * a ```to: block in a room reply is sent; a reply that just opens by
    speaking to another kin isn't;
  * the main window has both too, and a wake-up there still follows its
    leave-out list.

Run: python tests/_gui_runner.py tests/test_rooms_have_every_tool.py
"""

import os
import sys
import tempfile
import types
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="roomtools-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() not in ("1", "true", "yes"):
    print("SKIP -- loads the window code; run on an isolated desktop with:")
    print("    python tests/_gui_runner.py " + __file__)
    sys.exit(0)

import wx  # noqa: E402
import block_hints  # noqa: E402
import kin_mail  # noqa: E402
import kin_persistence as kp  # noqa: E402
import llm_backend  # noqa: E402
import tools as kin_tools  # noqa: E402
from frame.chat_send_mixin import ChatSendMixin  # noqa: E402
from frame.rooms_mixin import RoomsMixin  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:600])
        _fails.append(label)


wx.CallAfter = lambda *a, **k: None        # no window, no event loop
for k in ("Ash", "Birch"):
    kin_dir(k).mkdir(parents=True, exist_ok=True)
    kp.save_agent_config(k, {"model": "test-model", "heartbeat": {
        "destination": {"surface": "desktop"}, "kin_messages_per_day": 1}})
    kp.save_kin_tools(k, ["read_file"])


class Frame(RoomsMixin, ChatSendMixin):
    current_agent = None
    current_room = "table"
    room_cfg = {}
    room_conversation = []
    config = {}
    _stream_id = 1
    _current_room_speaker = "Ash"
    _room_auto_mode = False

    def _wrap_exec_executor(self, ex, kin):
        return ex

    def _chime(self, *a):
        pass

    def _maybe_log_tool_name_as_text(self, *a):
        pass


turn = {}


def fake_loop(model, messages, *, tools, tool_executor, **k):
    turn.update(names=[t["function"]["name"] for t in tools],
                run=tool_executor, system=messages[0]["content"])
    return types.SimpleNamespace(content="hello", thinking="",
                                 messages_added=[], usage={})


llm_backend.run_tool_loop = fake_loop


def room_turn(auto=False, kin="Ash"):
    f = Frame()
    f._room_auto_mode = auto
    f._current_room_speaker = kin
    f._run_room_tool_loop_inline(
        1, kin, "test-model",
        [{"role": "system", "content": "soul"},
         {"role": "user", "content": "hi"}],
        {}, False, False, 8192, kp.load_kin_tools(kin))
    return turn


t = room_turn()
check("a room turn has reach_out and message_kin beside the kin's own tools",
      set(t["names"]) == {"read_file", "reach_out", "message_kin"}, t["names"])
check("...and is told it has them",
      "reach_out" in t["system"] and "message_kin" in t["system"])

said = t["run"]["reach_out"]({"message": "Here's the part for you alone."})
rows = kp.load_agent_conversation("Ash")
check("reach_out from a room lands in that kin's own conversation",
      any(r.get("content") == "Here's the part for you alone."
          and r.get("source") == "reach_out" for r in rows), said)

oks = [t["run"]["message_kin"]({"to": "Birch", "message": f"note {i}"})
       for i in range(3)]
check("letters in a room don't count against the daily limit",
      all("is with Birch" in o for o in oks), oks)
t = room_turn(auto=True)
first = t["run"]["message_kin"]({"to": "Birch", "message": "on my own"})
second = t["run"]["message_kin"]({"to": "Birch", "message": "and again"})
check("...except while the kin are going round by themselves",
      "is with Birch" in first and "is with Birch" not in second,
      (first, second))

cfg = kp.load_agent_config("Birch")
cfg["proactive_tools_off"] = ["reach_out"]
kp.save_agent_config("Birch", cfg)
check("one switched off in the kin's Tools tab stays off in a room",
      set(room_turn(kin="Birch")["names"]) == {"read_file", "message_kin"},
      turn["names"])

# Blocks in the reply.
kin_mail.take_waiting("Birch", record=False)
import reply_actions  # noqa: E402
notes, sent = reply_actions.after_reply(
    "Ash", "```to:Birch\nthe tea's on\n```", kin_mail_ok=True, prompted=True)
got = kin_mail.take_waiting("Birch", record=False)
check("a to: block is sent", sent == 1 and got
      and "the tea's on" in got[0]["text"], got)
src = (ROOT / "frame" / "rooms_mixin.py").read_text(encoding="utf-8")
check("...and a room acts on a real block only, never on a reply that just "
      "opens \"Birch,\"",
      "kin_mail.FENCE_RE.search(reply_to_save)" in src
      and "kin_mail_ok=_mail" in src
      and not kin_mail.FENCE_RE.search("Birch, welcome to the table."))
hint = kp.load_app_prompt("kin_message_chat_hint", "Ash")
check("a kin with no tools is told about the block in a room",
      hint in block_hints.for_turn("Ash", "room", [], person_present=True))

# The main window.
_s, ex = kin_tools.load_tools(["read_file"], context={"agent_name": "Ash"},
                              person_present=True)
check("the main window has both", {"reach_out", "message_kin"} <= set(ex),
      sorted(ex))
_s, ex = kin_tools.load_tools(["read_file"], context={"agent_name": "Ash"},
                              cron_turn=True, exclude={"reach_out"})
check("a wake-up there still follows its leave-out list",
      "reach_out" not in ex and "message_kin" in ex, sorted(ex))
_s, ex = kin_tools.load_tools(["read_file"], context={"agent_name": "Ash"})
check("someone with neither ticked still gets neither",
      not {"reach_out", "message_kin"} & set(ex), sorted(ex))

if _fails:
    print(f"\n{len(_fails)} check(s) failed")
    sys.exit(1)
print("\ntest_rooms_have_every_tool: all checks passed")
