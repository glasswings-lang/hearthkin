# SPDX-License-Identifier: CC0-1.0
"""Preferences, Running tab: "Size and time limits" (app_limits.py)."""

import wx
import wx.lib.scrolledpanel as scrolled

import app_limits
from ._shared import _IntField


class LimitsDialog(wx.Dialog):
    """Every size and time limit, a number box each, saved as it's changed.

    `config` is the app's live settings; `save()` writes them."""

    def __init__(self, parent, config, save):
        super().__init__(parent, title="Size and time limits",
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._config = config
        self._save = save
        self.fields = {}

        panel = scrolled.ScrolledPanel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        for title, rows in app_limits.GROUPS:
            box = wx.StaticBox(panel, label=title)
            group = wx.StaticBoxSizer(box, wx.VERTICAL)
            for name, _default, low, high, label, about in rows:
                line = wx.BoxSizer(wx.HORIZONTAL)
                # Made just before its box, so NVDA names the box by it.
                line.Add(wx.StaticText(box, label=label),
                         flag=wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, border=6)
                field = _IntField(
                    box, value=app_limits.clean(
                        name, config.get(name, app_limits.DEFAULTS[name])),
                    min_val=low, max_val=high, size=(100, -1),
                    on_commit=lambda v, n=name: self._commit(n, v))
                line.Add(field)
                group.Add(line, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
                self.fields[name] = field
                if about:
                    # Read-only text box, so it can be reached and read.
                    note = wx.TextCtrl(
                        box, value=f"{about} Normally {_default:,}.",
                        style=wx.TE_MULTILINE | wx.TE_READONLY
                        | wx.TE_WORDWRAP | wx.TE_NO_VSCROLL)
                    note.SetMinSize((500, 56))
                    note.SetName("About: " + label.replace("&", "").rstrip(":"))
                    group.Add(note, flag=wx.EXPAND | wx.LEFT | wx.RIGHT
                              | wx.TOP, border=8)
            sizer.Add(group, flag=wx.EXPAND | wx.ALL, border=8)

        close_btn = wx.Button(panel, wx.ID_CLOSE, "&Close")
        close_btn.Bind(wx.EVT_BUTTON, self._on_close)
        sizer.Add(close_btn, flag=wx.ALIGN_RIGHT | wx.ALL, border=10)
        self.SetEscapeId(wx.ID_CLOSE)
        self.Bind(wx.EVT_CLOSE, self._on_close)
        panel.SetSizer(sizer)
        panel.SetupScrolling(scroll_x=False)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, proportion=1, flag=wx.EXPAND)
        self.SetSizer(outer)
        self.SetInitialSize((600, 600))
        self.Layout()

    def _commit(self, name, value):
        value = app_limits.clean(name, value)
        if self._config.get(name) != value:
            self._config[name] = value
            self._save()

    def _on_close(self, _event):
        for field in self.fields.values():
            field._commit(None)     # a number typed just before Escape counts
        if self.IsModal():
            self.EndModal(wx.ID_CLOSE)
        else:
            self.Destroy()
