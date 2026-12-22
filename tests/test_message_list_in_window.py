"""The message list inside the real chat page: a whole turn with tools in the
main window and in a room, then opening, editing and deleting messages
(22 Dec 2026). The model is a stand-in; the page, the reply code, the saving
and the list are the real ones. The rest of the program (bots, wake-ups, the
tray) is never started.

Run: python tests/_gui_runner.py tests/test_message_list_in_window.py
"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import time
from pathlib import Path

if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() not in ("1", "true", "yes"):
    print("SKIP -- builds a window; run on an isolated desktop with:")
    print("    python tests/_gui_runner.py " + __file__)
    sys.exit(0)

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="hk-listwin-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import wx  # noqa: E402
import kin_persistence as kp  # noqa: E402
import llm_backend as lb  # noqa: E402

FAILED = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        print("     ", repr(detail)[:900])
        FAILED.append(name)


spec = importlib.util.spec_from_loader("hk_mod", importlib.machinery.
                                       SourceFileLoader("hk_mod", str(
                                           ROOT / "hearthkin.pyw")))
hk = importlib.util.module_from_spec(spec)
sys.modules["hk_mod"] = hk
spec.loader.exec_module(hk)

for name in ("Ash", "Birch"):
    kp.agent_dir(name).mkdir(parents=True, exist_ok=True)
    kp.save_agent_config(name, dict(kp.DEFAULT_AGENT_CONFIG, model="stub",
                                    recall_enabled=False, num_ctx=32768))
    kp.save_kin_tools(name, ["read_file", "note"])
(kp.agent_dir("Ash") / "sea.md").write_text("The sea is grey today.\n",
                                            encoding="utf-8")
(kp.agent_dir("Birch") / "sea.md").write_text("Birch's own sea.\n",
                                              encoding="utf-8")

TURN = {"n": 0}


def chat(model, history, *, stream=False, **kw):
    """Says something, reads a file, then finishes."""
    TURN["n"] += 1
    done = history and history[-1].get("role") == "tool"
    said = ("It says the sea is grey. That's all of it." if done
            else "Let me look at it first. Opening it:")
    if not stream:
        return lb.ChatResult(content="ok", thinking="", tool_calls=[], usage={})

    def gen():
        for i in range(0, len(said), 6):
            yield lb.Chunk(content=said[i:i + 6])
        if not done:
            yield lb.Chunk(tool_calls=[{"index": 0, "id": "c1", "function": {
                "name": "read_file", "arguments": '{"path": "sea.md"}'}}])
        yield lb.Chunk(done=True)
    return gen()


lb.chat = chat
app = wx.App(False)


class Page(hk.Hearthkin):
    """The program's window with only its chat page built."""

    def __init__(self):
        wx.Frame.__init__(self, None, title="page", size=(900, 700))
        self.config = dict(kp.DEFAULT_CONFIG, user_name="Wren")
        self.asked = []
        for k, v in dict(
                conversation=[], current_agent=None, agent_cfg={},
                _soul_cache="", _memory_cache="", _render_window=0,
                _update_available_version=None, current_convo_file=None,
                _loading_agent=False, _active_model="stub", _stream_id=0,
                _streaming=False, _stream_buf="", _stream_user_text="",
                _think_buf="", _paint_cursor=0, _pending_tool_history=[],
                _pending_room_tool_history=[], _persisted_msg_count=0,
                _salvaged_intermediate=False, _salvaged_tool_names=[],
                _room_salvaged_intermediate=False, _room_salvaged_tool_names=[],
                _pending_approvals=[], _closing=False, bots={}, discord_bots={},
                _pending_attachment=None, _pending_attachment_rel=None,
                current_room=None, room_cfg={}, room_conversation=[],
                _room_active=False, _room_auto_mode=False, _auto_timer=None,
                _room_auto_count=0, _room_round_count=0, _room_round_index=0,
                _room_round_order=[], _room_active_order=[], _room_paused=True,
                _messages_since_distill={}, _voice_engine=None,
                _edit_kin_dialog=None).items():
            setattr(self, k, v)
        panel = wx.Panel(self)
        self._build_chat_tab(panel)
        self.Show()

    # Not what this is about.
    def _chime(self, *a, **k): pass
    def _maybe_auto_distill(self, *a, **k): pass
    def _maybe_hint_compact(self, *a, **k): pass
    def _room_maybe_kin_led(self, *a, **k): pass


def pump(until, secs=20):
    end = time.time() + secs
    loop = wx.GUIEventLoop()
    with wx.EventLoopActivator(loop):
        while time.time() < end and not until():
            while loop.Pending():
                loop.Dispatch()
            loop.ProcessIdle()
            app.ProcessPendingEvents()
            time.sleep(0.01)
        for _ in range(20):
            app.ProcessPendingEvents()
            while loop.Pending():
                loop.Dispatch()
    return until()


page = Page()
ml = page.chat_display
page.current_agent = "Ash"
page.agent_cfg = kp.load_agent_config("Ash")
page._render_conversation()

page._send_message("What does the sea note say?")
check("the turn finishes", pump(lambda: not page._streaming and any(
    "sea is grey. That" in i.body for i in ml.items)), [i.label() for i in ml.items])
labels = [i.label() for i in ml.items]
check("main window: your message, its words, the tool call, its answer",
      [i.kind for i in ml.items] == ["message", "message", "tool", "message"],
      labels)
check("with the end of what it said before the call",
      "Opening it:" in labels[1], labels[1])
check("and what the tool gave back", "sea is grey today" in labels[2], labels[2])
check("the tools it used are named under the reply, then the time",
      "used: read_file" in labels[-1]
      and labels[-1].index("used:") < labels[-1].index("Received at"), labels[-1])
check("every item is tied to its saved row",
      all(i.row is not None for i in ml.items))
check("and Windows holds what the list holds", ml.GetStrings() == labels)

read = []
page._read_out = lambda title, text: read.append((title, text))
ml.SetSelection(2)
ml._do("message_open")
check("Space on a tool call opens all of it", "sea is grey today" in read[-1][1])


class Yes:
    def __init__(self, *a, **k): pass
    def ShowModal(self): return wx.ID_YES
    def Destroy(self): pass


real_dlg, wx.MessageDialog = wx.MessageDialog, Yes
ml.SetSelection(1)
page.message_delete(ml.current())
saved = kp.load_agent_conversation("Ash")
check("deleting a step takes its tool result with it, on disk too",
      [r["role"] for r in saved if r["role"] != "system"]
      == ["user", "assistant"], saved)
check("and off the list", len(ml.items) == 2, [i.label() for i in ml.items])

import dialogs  # noqa: E402


class Edit:
    def __init__(self, parent, editable, pick=None): self.pick = pick
    def ShowModal(self): return wx.ID_OK
    def get_selected_index(self): return self.pick
    def get_new_text(self): return "What does it say?"
    def Destroy(self): pass


real_edit, dialogs.EditMessageDialog = dialogs.EditMessageDialog, Edit
page.message_edit(ml.items[0])
check("editing from the menu edits that message",
      ml.items[0].body == "What does it say?"
      and kp.load_agent_conversation("Ash")[0]["content"] == "What does it say?")
page.conversation.clear()
page.current_agent = None

# ── a room ─────────────────────────────────────────────────────────
kp.create_room("Den", ["Ash", "Birch"])
page.current_room = "Den"
page.room_cfg = dict(kp.load_room_config("Den"), members=["Ash", "Birch"])
page._room_round_order = ["Ash", "Birch"]
page._render_room_conversation()
check("opening another conversation clears the last one's lines",
      not ml.items, [i.label() for i in ml.items])
page._send_to_room("Good morning, both.")
check("the round finishes", pump(lambda: not page._room_active and sum(
    "sea is grey. That" in i.body for i in ml.items) == 2),
    [i.label() for i in ml.items])
labels = [i.label() for i in ml.items]
check("a room: the same shape, each kin by name",
      [i.kind for i in ml.items] == ["message"] + ["message", "tool",
                                                   "message"] * 2
      and labels[1].startswith("Ash.\nLet me look")
      and labels[4].startswith("Birch.\nLet me look"), labels)
check("each kin's tools named under its reply",
      "used: read_file" in labels[3] and "used: read_file" in labels[6], labels)
ml.SetSelection(3)
page.message_delete(ml.current())
check("deleting works in a room", len(ml.items) == 6 and sum(
    "That's all" in str(r.get("content")) for r in
    kp.load_room_conversation("Den")) == 1)
dialogs.EditMessageDialog, wx.MessageDialog = real_edit, real_dlg

page.message_type("h")
check("typing on the list lands in the message box",
      page.input_box.GetValue() == "h")
page._closing = True
page.Destroy()

print()
if FAILED:
    print(f"FAILED {len(FAILED)}: " + "; ".join(FAILED))
    sys.exit(1)
print("test_message_list_in_window: all checks passed")
