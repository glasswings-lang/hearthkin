"""The conversation is a list of messages, in the main window and rooms
(22 Dec 2026), not one long read-only text box.

Run: python tests/test_message_list.py
"""
import datetime
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("HEARTHKIN_HOME", tempfile.mkdtemp(prefix="hk-list-"))
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import chat_items as ci  # noqa: E402

FAILED = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        print("     ", repr(detail)[:700])
        FAILED.append(name)


now = datetime.datetime.now().replace(microsecond=0)
T = now.isoformat()
LONG = "A long letter. " * 4000 + "Its very last words."


def call(name, args="{}", id_=""):
    return {"id": id_, "function": {"name": name, "arguments": args}}


CHAT = [
    {"role": "user", "content": "Hello.", "ts": "2025-03-02T09:05:00"},
    {"role": "assistant", "content": "One moment:", "ts": T, "tool_calls": [
        call("read_file", '{"path": "a.md"}'), call("note")]},
    {"role": "tool", "tool_call_id": "", "content": "FIRST"},
    {"role": "tool", "tool_call_id": "", "content": "SECOND" + "x" * 900},
    {"role": "system", "content": "a note for the kin"},
    {"role": "assistant", "content": LONG, "ts": T, "thinking": "hm",
     "recalled": ["sea.md"]},
]
its = ci.build(CHAT, kin="Birch")
check("one item a message, tool calls under the words said before them",
      [i.kind for i in its] == ["message", "message", "tool", "tool", "message"])
check("each tool call has its own answer, ids or not",
      "FIRST" in its[2].label() and "SECOND" in its[3].label())
check("the list gives the start of a long answer, opening gives it all",
      "x" * 600 not in its[3].label() and "x" * 900 in its[3].words())
last = its[-1].label()
check("a long message is never shortened", "Its very last words." in last)
check("then what it used and recalled, then the time",
      last.index("last words") < last.index("used: read_file, note")
      < last.index("recalled: sea.md") < last.index("Received at"))
check("an older one says its day", "Sent at 2 Mar 2025, 09:05" in its[0].label())
check("no names in a chat of two", "Birch" not in last)
check("each switch leaves its part out",
      len(ci.build(CHAT, kin="Birch", show_tools=False)) == 3
      and "used:" not in ci.build(CHAT, kin="Birch", show_used=False)[-1].label()
      and "recalled:" not in ci.build(CHAT, kin="Birch",
                                      show_recalled=False)[-1].label())
room = ci.build([
    {"role": "user", "content": "Morning", "ts": T, "speaker": "You"},
    {"role": "assistant", "content": "Hi", "ts": T, "speaker": "Ash",
     "tool_calls": [call("note")]},
    {"role": "assistant", "content": "Hi too", "ts": T, "speaker": "Sorrel"},
    {"role": "assistant", "content": "Done", "ts": T, "speaker": "Ash"}],
    room=True)
check("in a room each kin's message opens with its name, yours doesn't",
      room[1].label().startswith("Ash.\nHi")
      and room[0].label().startswith("Morning"))
check("and each kin's tools are its own",
      "used:" not in room[3].label() and "used: note" in room[4].label())

if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() in ("1", "true", "yes"):
    import ctypes
    import wx
    from message_list import MessageList, ReadMessageDialog

    app = wx.App(False)
    top = wx.Frame(None)
    did = []

    class Acts:
        def message_open(self, i): did.append(("open", i))
        def message_copy(self, i): did.append(("copy", i))
        def message_delete(self, i): did.append(("delete", i))
        def message_menu(self, i): did.append(("menu", i))
        def message_type(self, c): did.append(("type", c))
        def message_older(self): did.append(("older",)); return True
    ml = MessageList(top, Acts())
    top.Show()
    ml.show(its)
    send = ctypes.windll.user32.SendMessageW
    send.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
                     ctypes.c_void_p]
    n = send(ml.GetHandle(), 0x18A, ml.GetCount() - 1, None)
    check("Windows is handed the whole of a long message", n == len(last), n)
    check("it opens on the newest", ml.GetSelection() == len(its) - 1)

    ml.SetSelection(0)
    ml.begin("Birch", ts=now)
    check("nothing's listed until there are words", len(ml.items) == len(its))
    ml.say("New words. ")
    ml.tool("note", {"text": "t"}, "saved", "Birch")
    ml.say("After the call.")
    ml.note("[stopped]")
    check("a reply grows as new messages, each tool call in its place",
          [i.kind for i in ml.items[-4:]] == ["message", "tool", "message",
                                              "note"])
    check("and you stay where you were reading", ml.GetSelection() == 0)

    ml.HasFocus = lambda: True
    ml.begin("Birch", ts=now)
    ml.say("One. ")
    ml.SetSelection(len(ml.items) - 1)
    before = ml.GetString(ml.GetSelection())
    ml.say("Two. ")
    check("a message isn't rewritten while you're on it",
          ml.GetString(ml.GetSelection()) == before)
    ml.finish()
    check("and is whole once it's finished",
          "One. Two." in ml.GetString(ml.GetSelection()))
    del ml.HasFocus

    rows = CHAT + [{"role": "user", "content": "And now?", "ts": T}]
    ml.show(ci.build(CHAT, kin="Birch"), keep_notes=False)
    ml.SetSelection(1)
    ml.show(ci.build(rows, kin="Birch"))
    check("saving keeps your place", ml.GetSelection() == 1
          and len(ml.items) == 6)
    del rows[0]
    ml.show(ci.build(rows, kin="Birch"))
    check("even when one above it is deleted",
          "One moment" in ml.current().label())
    check("what's shown matches what's held",
          ml.GetStrings() == [i.label() for i in ml.items])
    ml.note("[error: x]")
    ml.show(ci.build(rows, kin="Birch"), keep_notes=True)
    check("Hearthkin's own lines stay in place after a save",
          ml.items[-1].kind == "note")

    def key(code, ctrl=False):
        e = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
        e.SetKeyCode(code)
        e.SetControlDown(ctrl)
        ml.GetEventHandler().ProcessEvent(e)
    ml.SetSelection(2)
    for code, ctrl in ((wx.WXK_SPACE, False), (wx.WXK_RETURN, False),
                       (ord("C"), True), (wx.WXK_DELETE, False)):
        key(code, ctrl)
    check("Space and Enter open it, Ctrl+C copies, Delete asks to delete",
          [d[0] for d in did] == ["open", "open", "copy", "delete"]
          and all(d[1] is ml.items[2] for d in did), did)
    did.clear()
    ml.SetSelection(0)
    key(wx.WXK_UP)
    check("Up at the top brings in older ones", did == [("older",)], did)
    did.clear()
    e = wx.KeyEvent(wx.wxEVT_CHAR)
    e.SetUnicodeKey(ord("h"))
    ml.GetEventHandler().ProcessEvent(e)
    check("a letter typed there goes to the message box",
          did == [("type", "h")], did)

    rd = ReadMessageDialog(top, "Birch, 07:50", LONG)
    check("opening one shows all of it, read only, from the top",
          len(rd.box.GetValue()) == len(LONG) and not rd.box.IsEditable()
          and rd.box.GetInsertionPoint() == 0)
    rd.Destroy()
    top.Destroy()
else:
    print("(window checks skipped: set HEARTHKIN_GUI_TESTS=1)")

print()
if FAILED:
    print(f"FAILED {len(FAILED)}: " + "; ".join(FAILED))
    sys.exit(1)
print("test_message_list: all checks passed")
