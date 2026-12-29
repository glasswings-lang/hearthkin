# SPDX-License-Identifier: CC0-1.0

"""dialogs.ollama_missing — which kin can't reply because their Ollama machine
isn't answering.

It was one of Windows' ready-made message windows with a check box asked for. The
call that named its Cancel button doesn't exist, so making it failed every time,
and a plain message with only OK came up instead: the check box and the button
that did something had never been seen by anybody. (The person, 29 Dec 2026:
"There was no check box in the dialog though?") Ordinary controls now, which can
be read, reached and tested. Pinned by tests/test_ollama_missing_window.py."""

import wx


class OllamaMissingDialog(wx.Dialog):
    """ShowModal gives wx.ID_OK for the button that does something."""

    def __init__(self, parent, title, message, here):
        super().__init__(parent, title=title, size=(560, 360),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        outer = wx.BoxSizer(wx.VERTICAL)
        self.message = wx.TextCtrl(
            self, value=message,
            style=wx.TE_READONLY | wx.TE_MULTILINE | wx.TE_WORDWRAP)
        self.message.SetName(title)
        outer.Add(self.message, 1, wx.EXPAND | wx.ALL, 8)
        self.never = wx.CheckBox(self, label="&Don't tell me this again")
        outer.Add(self.never, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.AddStretchSpacer(1)
        # Getting Ollama is no help when it's another computer that's asleep.
        self.does = wx.Button(
            self, wx.ID_OK, label="&Get Ollama" if here else "&Open kin settings")
        self.not_now = wx.Button(self, wx.ID_CANCEL, label="&Not now")
        self.not_now.SetDefault()
        row.Add(self.does, 0, wx.RIGHT, 6)
        row.Add(self.not_now)
        outer.Add(row, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(outer)
        self.message.SetFocus()
