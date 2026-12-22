# SPDX-License-Identifier: CC0-1.0
"""What can be done to one message in the conversation list, in the main
window and rooms alike (22 Dec 2026). message_list.MessageList calls these."""

import wx

from frame_shared import append_failure_log, save_room_conversation


class MessageActionsMixin:

    def _message_rows(self):
        return (self.room_conversation if self.current_room is not None
                else self.conversation)

    def _message_row_index(self, item):
        if item is None or item.row is None:
            return None
        for i, r in enumerate(self._message_rows()):
            if r is item.row:
                return i
        return None

    def _message_is_last_reply(self, item):
        if item.kind != "message" or item.mine or item.row is None:
            return False
        for r in reversed(self._message_rows()):
            if r.get("role") == "assistant" and not r.get("tool_calls"):
                return r is item.row
            if r.get("role") == "user":
                return False
        return False

    def message_menu(self, item):
        menu = wx.Menu()

        def put(label, fn):
            it = menu.Append(wx.ID_ANY, label)
            menu.Bind(wx.EVT_MENU, lambda e: fn(item), it)
        put("&Open\tSpace", self.message_open)
        put("&Copy\tCtrl+C", self.message_copy)
        if item.kind == "message" and item.row is not None:
            put("&Edit…", self.message_edit)
            if item.thinking:
                put("&Reasoning", self.message_reasoning)
            if self._message_is_last_reply(item):
                put("Re&generate", lambda _i: self._on_regen(None))
            put("&Delete…\tDel", self.message_delete)
        self.chat_display.PopupMenu(menu)
        menu.Destroy()

    def _read_out(self, title, text):
        from message_list import ReadMessageDialog
        dlg = ReadMessageDialog(self, title, text)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()
        self.chat_display.SetFocus()

    def _message_title(self, item, what=""):
        when = item.when()
        name = (item.who or "Hearthkin") if item.kind != "note" else "Hearthkin"
        return (f"{name}{what}" + (f", {when}" if when else ""))

    def message_open(self, item):
        self._read_out(self._message_title(item), item.words())

    def message_reasoning(self, item):
        self._read_out(self._message_title(item, "'s reasoning"),
                       item.thinking)

    def message_copy(self, item):
        text = (item.full or item.body or "").strip()
        ok = False
        if wx.TheClipboard.Open():
            try:
                ok = wx.TheClipboard.SetData(wx.TextDataObject(text))
                wx.TheClipboard.Flush()
            finally:
                wx.TheClipboard.Close()
        self._set_status("Message copied." if ok else
                         "Couldn't copy: the clipboard is busy. Try again.",
                         speak=True)

    def message_edit(self, item):
        self._on_edit_message(None, row=item.row)

    def message_type(self, char):
        self.input_box.SetFocus()
        self.input_box.WriteText(char)

    def message_older(self):
        """At the top: bring in the older ones, staying on this message.
        True when there were any."""
        if self.current_room is not None or not self.current_agent:
            return False
        if not 0 < self._render_window < len(self.conversation):
            return False
        self._on_load_older(None)
        return True

    def message_delete(self, item):
        """Take one message out of the conversation, after asking."""
        if self._streaming or getattr(self, "_room_active", False):
            self._set_status("Wait for the current reply to finish first.",
                             speak=True)
            return
        at = self._message_row_index(item)
        if at is None or item.kind != "message":
            self._set_status("That line isn't a saved message, so there's "
                             "nothing to delete.", speak=True)
            return
        rows, who = self._message_rows(), item.who or "the kin"
        whose = "your message" if item.mine else f"{who}'s message"
        dlg = wx.MessageDialog(
            self, f"Delete {whose}? The kin won't see it in this "
                  "conversation any more. This can't be undone.",
            "Delete message", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING)
        yes = dlg.ShowModal() == wx.ID_YES
        dlg.Destroy()
        if not yes:
            return
        before = list(rows)
        before_file = getattr(self, "current_convo_file", None)
        gone = rows[at]
        ids = {c.get("id") for c in gone.get("tool_calls") or []
               if isinstance(c, dict)}
        end = at + 1
        # A step's tool results can't stand without the step.
        while ids and end < len(rows) and rows[end].get("role") == "tool" \
                and rows[end].get("tool_call_id") in ids:
            end += 1
        del rows[at:end]
        if self.current_room is not None:
            try:
                save_room_conversation(self.current_room, rows)
            except Exception as e:
                rows[:] = before
                append_failure_log("save_failures.log", self.current_room,
                                   "save_room_conversation (delete message)", e)
                self._set_status("Couldn't save, so nothing was deleted. "
                                 "Details are in logs/save_failures.log.",
                                 speak=True)
                return
            self._render_room_conversation()
        else:
            self._render_conversation()
            self._persist_current_conversation()
            if self._put_back_if_unsaved(before, before_file,
                                         "delete the message"):
                return
        self._set_status("Message deleted.", speak=True)
        self.chat_display.SetFocus()
