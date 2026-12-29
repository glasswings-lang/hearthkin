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
            label="K&in who have this tool:", all_label="Tick &all the kin",
            hint="(The same tick as on each kin's own Tools tab. Who may lead a "
                 "kin to use it on Telegram and Discord is still set for each "
                 "person there.)",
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

    def save(self):
        """Only the kin whose tick changed are written. Returns them."""
        now = self.kin_ticks.ticked()
        changed = [k for k, had in self._had.items() if had != (k in now)]
        for k in changed:
            shared_kin.give_tool(k, self.tool, k in now)
        return changed
