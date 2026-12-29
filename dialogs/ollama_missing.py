# SPDX-License-Identifier: CC0-1.0

"""dialogs.ollama_missing — which kin can't reply because their Ollama machine
isn't answering.

It was one of Windows' ready-made message windows with a check box asked for. The
call that named its Cancel button doesn't exist, so making it failed every time,
and a plain message with only OK came up instead: the check box and the button
that did something had never been seen by anybody. (The person, 29 Dec 2026:
"There was no check box in the dialog though?") Ordinary controls now, which can
be read, reached and tested. Pinned by tests/test_ollama_missing_window.py."""

import threading

import wx

from model_utils import ollama_missing_words, ollama_not_answering


class OllamaMissingDialog(wx.Dialog):
    """`missing` is {address: [(kin, model), ...]}. ShowModal gives wx.ID_OK for
    Get Ollama. Try again asks every machine once more and says how it went,
    without closing: the way to put this right is to wake a computer or start a
    program, and then find out."""

    def __init__(self, parent, missing):
        title, message, here = ollama_missing_words(missing)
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
        self.again = wx.Button(self, label="&Try again")
        self.again.Bind(wx.EVT_BUTTON, self._on_again)
        # Getting Ollama is no help when it's another computer that's asleep.
        self.get = wx.Button(self, wx.ID_OK, label="&Get Ollama")
        self.get.Show(here)
        self.not_now = wx.Button(self, wx.ID_CANCEL, label="&Not now")
        self.not_now.SetDefault()
        row.Add(self.again, 0, wx.RIGHT, 6)
        row.Add(self.get, 0, wx.RIGHT, 6)
        row.Add(self.not_now)
        outer.Add(row, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(outer)
        self.message.SetFocus()
        self._trying = False

    def _on_again(self, _event):
        if self._trying:
            return
        self._trying = True
        self._say("Trying.")

        def ask():
            try:
                missing = ollama_not_answering()
            except Exception:
                missing = None
            wx.CallAfter(self._tried, missing)
        threading.Thread(target=ask, daemon=True).start()

    def _tried(self, missing):
        """How it went. `missing` is None if it couldn't be asked."""
        if not self:                    # closed meanwhile
            return
        self._trying = False
        if missing is None:
            self._say("Hearthkin couldn't check just now.")
            return
        if not missing:
            title, message, here = "Everyone can reply now", (
                "Everyone can reply now. You can close this."), False
            self.not_now.SetLabel("&Close")
            self.not_now.SetFocus()
            self.again.Hide()
            self.never.Hide()
        else:
            title, message, here = ollama_missing_words(missing)
        self.SetTitle(title)
        self.message.SetValue(message)
        self.message.SetName(title)
        self.get.Show(here)
        self.Layout()
        # Only the first line of it: the rest hasn't changed, and is there to read.
        self._say(message.split("\n", 1)[0])

    def _say(self, words):
        try:
            from audio import nvda_speak
            nvda_speak(words)
        except Exception:
            pass
