# SPDX-License-Identifier: CC0-1.0
"""The conversation as a list, one message an item (22 Dec 2026).

Used by the main window and rooms alike. Up and Down go message to message;
Space or Enter opens the message in a read-only box; the context menu acts on
it. A plain Windows list box: it hands a screen reader the whole text of an
item, however long, where a list view would cut it.

New messages never move the person off the one they're on, and the one
they're on isn't rewritten under them while they read it.
"""

import datetime

import wx

from chat_items import Item, tool_line, with_notes


class MessageList(wx.ListBox):
    """`actions` is the frame: message_menu(item), message_open(item),
    message_copy(item), message_delete(item), message_older(),
    message_type(char)."""

    def __init__(self, parent, actions=None):
        super().__init__(parent, style=wx.LB_SINGLE | wx.LB_HSCROLL
                         | wx.LB_NEEDED_SB)
        self.actions = actions
        self.items = []
        self._live = None
        self._stale = False     # the item being read has newer words
        self.Bind(wx.EVT_SET_FOCUS, self._on_focus)
        self.Bind(wx.EVT_LISTBOX, self._on_moved)
        self.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self._do("message_open"))
        self.Bind(wx.EVT_KEY_DOWN, self._on_key)
        self.Bind(wx.EVT_CHAR, self._on_char)
        self.Bind(wx.EVT_CONTEXT_MENU, lambda e: self._do("message_menu"))

    # ── what's in it ───────────────────────────────────────────────
    def current(self):
        i = self.GetSelection()
        return self.items[i] if 0 <= i < len(self.items) else None

    def show(self, items, keep_notes=False):
        """Show these messages, changing only what differs. A reply still
        being written stays at the end."""
        old, at = self.items, self.GetSelection()
        held = old[at].key if 0 <= at < len(old) else None
        at_end = at < 0 or at >= len(old) - 1
        new = with_notes(items, [i for i in old if i.kind == "note"]
                         if keep_notes else [])
        if self._live is not None and self._live.body.strip():
            new.append(self._live)
        labels = [i.label() for i in new]
        same = 0
        have = self.GetStrings() if len(old) == self.GetCount() else []
        while same < min(len(have), len(labels)) and have[same] == labels[same]:
            same += 1
        self.items = new
        self._stale = False
        keys = [i.key for i in new]
        if held in keys:
            want = keys.index(held)
        elif at_end or not new:
            want = len(new) - 1
        else:
            want = min(at, len(new) - 1)
        if same == len(labels) == len(have):
            pass
        elif same or len(have) == len(labels):
            for i in range(same, min(len(have), len(labels))):
                if have[i] != labels[i]:
                    self.SetString(i, labels[i])
            for i in range(len(have) - 1, len(labels) - 1, -1):
                self.Delete(i)
            if len(labels) > len(have):
                self.Append(labels[len(have):])
        else:
            self.Set(labels)
        if want >= 0 and self.GetSelection() != want:
            self.SetSelection(want)

    def Clear(self):
        self.items, self._live, self._stale = [], None, False
        super().Clear()

    # ── as it happens ──────────────────────────────────────────────
    def _add(self, item):
        follow = not self.HasFocus() and (
            self.GetSelection() < 0
            or self.GetSelection() >= len(self.items) - 1)
        self.items.append(item)
        self.Append(item.label())
        if follow:
            self.SetSelection(len(self.items) - 1)

    def add(self, item):
        """A whole message, or anything else that's complete."""
        self.finish()
        self._add(item)

    def begin(self, who, mine=False, ts=None, named=False):
        """Someone starts a message; say() gives it words. Nothing is listed
        until there are some."""
        self.finish()
        self._live = Item("message", "", who, mine, ts, named=named)

    def say(self, text):
        """More words for the message being written."""
        if self._live is None:
            self._live = Item("message", ts=datetime.datetime.now())
        live = self._live
        live.body += text
        if not live.body.strip():
            return
        if live not in self.items:
            self._add(live)
            return
        i = self.items.index(live)
        if self.HasFocus() and self.GetSelection() == i:
            self._stale = True      # not while it's being read
            return
        self.SetString(i, live.label())

    # The old text box's name for it; the reply code writes with this.
    AppendText = say

    def next_part(self):
        """The same speaker goes on after a tool call, as a new message."""
        live = self._live
        if live is not None:
            self.begin(live.who, live.mine, datetime.datetime.now(),
                       live.named)

    def tool(self, name, args, result, who="", named=False):
        """One tool call, above whatever is said after it."""
        live = self._live
        self.finish()
        line, full = tool_line(name, args, result)
        self._add(Item("tool", line, who, ts=datetime.datetime.now(),
                       named=named, full=full))
        if live is not None:
            self._live = Item("message", "", live.who, live.mine,
                              datetime.datetime.now(), named=live.named)

    def note(self, text):
        """A line from Hearthkin itself. Kept in place until another
        conversation is opened."""
        if not str(text or "").strip():
            return
        self.finish()
        self._add(Item("note", str(text).strip(), ts=datetime.datetime.now()))

    def finish(self):
        """The message being written is complete."""
        self._live = None
        self._catch_up()

    def _catch_up(self):
        if not self._stale:
            return
        self._stale = False
        for i, item in enumerate(self.items):
            if self.GetString(i) != item.label():
                self.SetString(i, item.label())

    # ── keys ───────────────────────────────────────────────────────
    def _do(self, name, *args):
        if self.actions is None:
            return
        fn = getattr(self.actions, name, None)
        item = self.current()
        if fn is not None and (args or item is not None):
            fn(*(args or (item,)))

    def _on_focus(self, event):
        if self.GetSelection() < 0 and self.items:
            self.SetSelection(len(self.items) - 1)
        event.Skip()

    def _on_moved(self, event):
        # Off the one being read: it can catch up now.
        i = self.GetSelection()
        if self._stale and (self._live is None or not (
                0 <= i < len(self.items)) or self.items[i] is not self._live):
            self._catch_up()
        event.Skip()

    def _on_key(self, event):
        code, plain = event.GetKeyCode(), not event.HasAnyModifiers()
        if plain and code in (wx.WXK_SPACE, wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self._do("message_open")
        elif plain and code == wx.WXK_DELETE:
            self._do("message_delete")
        elif event.GetModifiers() == wx.MOD_CONTROL and code == ord("C"):
            self._do("message_copy")
        elif (plain and code in (wx.WXK_UP, wx.WXK_PAGEUP, wx.WXK_HOME)
              and self.GetSelection() <= 0 and self.actions is not None
              and self.actions.message_older()):
            pass                    # older ones were loaded above this one
        else:
            event.Skip()

    def _on_char(self, event):
        """A letter typed here goes to the message box, as in Unigram,
        instead of jumping to a message that starts with it."""
        code = event.GetUnicodeKey()
        if (code != wx.WXK_NONE and code > 32 and code != 127
                and not event.ControlDown() and not event.AltDown()):
            self._do("message_type", chr(code))
            return
        event.Skip()


class ReadMessageDialog(wx.Dialog):
    """One message in a read-only box. Escape goes back to it in the list."""

    def __init__(self, parent, title, text):
        super().__init__(parent, title=title, size=(720, 520),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        sizer = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(self, label="&Message:")
        self.box = wx.TextCtrl(self, value=text, style=wx.TE_MULTILINE
                               | wx.TE_READONLY | wx.TE_WORDWRAP | wx.TE_RICH2)
        close = wx.Button(self, wx.ID_CANCEL, "&Close")
        sizer.Add(label, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        sizer.Add(self.box, 1, wx.EXPAND | wx.ALL, 8)
        sizer.Add(close, flag=wx.ALIGN_RIGHT | wx.ALL, border=8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.box.SetInsertionPoint(0)
        self.box.SetFocus()
