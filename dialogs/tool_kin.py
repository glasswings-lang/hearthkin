# SPDX-License-Identifier: CC0-1.0

"""dialogs.tool_kin — which kin have one tool, all in one place.

Opened from the Tools tab, for the tool picked in its list. The Tools tab is one
kin at a time, so giving a new tool to a houseful meant opening every one of them.
shared_kin.who_has_tool and give_tool do the work."""

import wx

import shared_kin
from ._shared import KinTicks


class ToolKinDialog(wx.Dialog):
    def __init__(self, parent, tool):
        super().__init__(parent, title=f"Which kin have {tool}", size=(480, 420),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.tool = tool
        self._had = shared_kin.who_has_tool(tool)
        outer = wx.BoxSizer(wx.VERTICAL)
        self.kin_ticks = KinTicks(
            self, [(k, "", has) for k, has in self._had.items()],
            label=f"K&in who have {tool}:", all_label="Tick &all the kin",
            hint=f"(Only {tool}, not your other tools. The same tick as on each kin's own Tools tab. Ticking a kin "
                 "gives it the tool with you on Telegram and Discord, too, if "
                 "you're set as This is me there. For anybody else, it's still "
                 "ticked in their own window.)",
            hint_name="What ticking a kin does", at_least=1)
        self.kin_ticks.add_to(outer)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.AddStretchSpacer(1)
        ok = wx.Button(self, wx.ID_OK, label="&Save")
        ok.SetDefault()
        row.Add(ok, flag=wx.RIGHT, border=6)
        row.Add(wx.Button(self, wx.ID_CANCEL, label="&Cancel"))
        outer.Add(row, flag=wx.EXPAND | wx.ALL, border=8)
        self.SetSizer(outer)

    def said(self, changed):
        """What saving did, for saying out loud."""
        def names(kin):
            return kin[0] if len(kin) == 1 else (
                ", ".join(kin[:-1]) + " and " + kin[-1])
        on = [k for k in changed if not self._had[k]]
        off = [k for k in changed if self._had[k]]
        parts = ([f"{self.tool} is on for {names(on)} now."] if on else []) + (
            [f"{self.tool} is off for {names(off)} now."] if off else [])
        return " ".join(parts) or f"Nothing changed for {self.tool}."

    def save(self):
        """Only the kin whose tick changed are written. Returns them."""
        now = self.kin_ticks.ticked()
        changed = [k for k, had in self._had.items() if had != (k in now)]
        for k in changed:
            shared_kin.give_tool(k, self.tool, k in now)
        return changed
