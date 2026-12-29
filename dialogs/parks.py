# SPDX-License-Identifier: CC0-1.0

"""dialogs.parks — the parks you've saved, and which kin go to each.

Tools menu, Parks. The person, 29 Dec 2026: "I'd hate for kin to lose the ability
to connect to other parks, but at the same time I'd want to be able to say, yes,
this one and this other one can also connect to this park."

A list of parks, each with a name and an address. Editing one has a tick list of
kin. Ticking a kin sends it there; a kin goes to one park at a time, so that
takes it out of the one it was in. Changing the address moves everyone who goes
there. Each kin still has its own password, asked for only when the one it has
doesn't work. What it all means underneath is in shared_kin.

Every change is made as each window is closed with Save, so there's nothing left
to save on the list itself."""

import wx

import shared_kin
from kin_persistence import list_agents, load_agent_config
from ._shared import KinTicks, rebuild_listbox
from .park_settings import _join_server_url, _split_server_url


def say_address(url):
    """An address the way a person would say it, in one piece:
    'example.com/park', '127.0.0.1:9000'."""
    host, port = _split_server_url(url)
    if not port or port == "8765":
        return host
    scheme, at, rest = host.rpartition("://")
    name, slash, path = rest.partition("/")
    return f"{scheme}{at}{name}:{port}{slash}{path}"


def _names(kin):
    if len(kin) < 2:
        return "".join(kin)
    return ", ".join(kin[:-1]) + " and " + kin[-1]


class _ParkDialog(wx.Dialog):
    """One park: its name, its address, and the kin who go there."""

    def __init__(self, parent, name="", url="", taken=()):
        super().__init__(parent, title=f"Park — {name}" if name else "New park",
                         size=(560, 520),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._taken = set(taken)
        outer = wx.BoxSizer(wx.VERTICAL)
        name_label = wx.StaticText(self, label="&Name (whatever you call it):")
        self.name_field = wx.TextCtrl(self, value=name)
        addr_label = wx.StaticText(
            self, label="A&ddress (like example.com/park, or 127.0.0.1):")
        self.addr_field = wx.TextCtrl(self, value=say_address(url))
        for lab, fld in ((name_label, self.name_field),
                         (addr_label, self.addr_field)):
            outer.Add(lab, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
            outer.Add(fld, flag=wx.EXPAND | wx.LEFT | wx.RIGHT, border=8)

        known = {u: n for n, u in shared_kin.load_parks()}
        rows = []
        for kin in list_agents():
            cfg = load_agent_config(kin)
            at = str(cfg.get("park_server") or "").strip().rstrip("/")
            here = bool(url) and at == url
            rows.append((kin, "" if here or not at else
                         f"goes to {known.get(at) or say_address(at)}", here))
        self.was_here = [k for k, _w, here in rows if here]
        self.kin_ticks = KinTicks(
            self, rows, label="K&in who go to this park:",
            all_label="Tick &all the kin",
            hint="(A kin goes to one park at a time, so ticking it here takes "
                 "it out of any other. Each kin has its own password, and "
                 "you're asked for it only if the one it has doesn't work. A "
                 "kin whose park was switched off is switched to Chat. Untick "
                 "a kin and it goes back to a park of its own.)",
            hint_name="What ticking a kin does", at_least=1)
        self.kin_ticks.add_to(outer)

        row = wx.BoxSizer(wx.HORIZONTAL)
        row.AddStretchSpacer(1)
        ok = wx.Button(self, wx.ID_OK, label="&Save")
        ok.SetDefault()
        ok.Bind(wx.EVT_BUTTON, self._on_ok)
        row.Add(ok, flag=wx.RIGHT, border=6)
        row.Add(wx.Button(self, wx.ID_CANCEL, label="&Cancel"))
        outer.Add(row, flag=wx.EXPAND | wx.ALL, border=8)
        self.SetSizer(outer)

    def get_values(self):
        """(name, address, [kin ticked])"""
        return (" ".join(self.name_field.GetValue().replace("=", " ").split()),
                _join_server_url(self.addr_field.GetValue(), ""),
                self.kin_ticks.ticked())

    def _on_ok(self, event):
        name, url, _kin = self.get_values()
        if not name or not url:
            wx.MessageBox(
                "A park needs a name and an address.", "Not saved yet",
                wx.OK | wx.ICON_ERROR, self)
            (self.addr_field if name else self.name_field).SetFocus()
        elif name in self._taken:
            wx.MessageBox(
                f"You have a park called {name} already. Give this one another "
                "name.", "Not saved yet", wx.OK | wx.ICON_ERROR, self)
            self.name_field.SetFocus()
        else:
            event.Skip()


class _KinPasswordDialog(wx.Dialog):
    """Asks for one kin's password for one park."""

    def __init__(self, parent, kin, park, player):
        super().__init__(parent, title=f"{kin}'s password for {park}",
                         style=wx.DEFAULT_DIALOG_STYLE)
        outer = wx.BoxSizer(wx.VERTICAL)
        pw_label = wx.StaticText(
            self, label=f"{kin}'s &password (whoever runs the park gives it):")
        self.pw_field = wx.TextCtrl(self)
        player_label = wx.StaticText(self, label="Its &name in the park:")
        self.player_field = wx.TextCtrl(self, value=player)
        for lab, fld in ((pw_label, self.pw_field),
                         (player_label, self.player_field)):
            outer.Add(lab, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
            outer.Add(fld, flag=wx.EXPAND | wx.LEFT | wx.RIGHT, border=8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        ok = wx.Button(self, wx.ID_OK, label="&Save")
        ok.SetDefault()
        row.Add(ok, flag=wx.RIGHT, border=6)
        row.Add(wx.Button(self, wx.ID_CANCEL, label="Not no&w"))
        outer.Add(row, flag=wx.ALL, border=8)
        self.SetSizer(outer)
        self.Fit()


class ParksDialog(wx.Dialog):
    def __init__(self, parent):
        super().__init__(parent, title="Parks", size=(560, 420),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        outer = wx.BoxSizer(wx.VERTICAL)
        about = wx.TextCtrl(
            self,
            value="Time for Family parks you've saved, and the kin who go to "
                  "each. Save a park once here, then tick who goes. A kin that "
                  "isn't in any of these keeps whatever its own Park settings "
                  "say.",
            style=wx.TE_READONLY | wx.TE_MULTILINE | wx.TE_NO_VSCROLL
            | wx.TE_WORDWRAP)
        about.SetName("About saved parks")
        about.SetMinSize((-1, 64))
        outer.Add(about, flag=wx.EXPAND | wx.ALL, border=8)
        outer.Add(wx.StaticText(self, label="&Parks:"),
                  flag=wx.LEFT | wx.RIGHT, border=8)
        self.parks_list = wx.ListBox(self, style=wx.LB_SINGLE)
        self.parks_list.SetMinSize((-1, 140))
        self.parks_list.Bind(wx.EVT_LISTBOX_DCLICK, self._on_edit)
        outer.Add(self.parks_list, proportion=1,
                  flag=wx.EXPAND | wx.LEFT | wx.RIGHT, border=8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        for label, does in (("&Add…", self._on_add), ("&Edit…", self._on_edit),
                            ("&Remove…", self._on_remove)):
            btn = wx.Button(self, label=label)
            btn.Bind(wx.EVT_BUTTON, does)
            row.Add(btn, flag=wx.RIGHT, border=6)
        close = wx.Button(self, wx.ID_CANCEL, label="&Close")
        row.Add(close)
        outer.Add(row, flag=wx.ALL, border=8)
        self.SetSizer(outer)
        self._refresh()
        self.parks_list.SetFocus()

    def _refresh(self, at=None):
        self._parks = shared_kin.load_parks()
        labels = []
        for name, url in self._parks:
            who = shared_kin.who_goes(url)
            labels.append(f"{name}, at {say_address(url)}: "
                          + (_names(who) if who else "no kin"))
        rebuild_listbox(
            self.parks_list, labels or ["No parks saved yet"],
            saved_index=self.parks_list.GetSelection() if at is None else at)

    def _picked(self):
        i = self.parks_list.GetSelection()
        return i if 0 <= i < len(self._parks) else None

    def _on_add(self, _event):
        # A park kin go to already is offered, so its address needn't be typed.
        seen = shared_kin.seen_addresses()
        self._open(None, "", seen[0] if seen else "")

    def _on_edit(self, _event):
        i = self._picked()
        if i is not None:
            self._open(i, *self._parks[i])

    def _open(self, i, name, url):
        dlg = _ParkDialog(self, name, url, [
            n for j, (n, _u) in enumerate(self._parks) if j != i])
        if dlg.ShowModal() == wx.ID_OK:
            new_name, new_url, kin = dlg.get_values()
            if i is None:
                self._parks.append((new_name, new_url))
                i = len(self._parks) - 1
            else:
                self._parks[i] = (new_name, new_url)
            shared_kin.save_parks(self._parks)
            self._send(new_name, url, new_url, dlg.was_here, kin)
        dlg.Destroy()
        self._refresh(i)

    def _send(self, name, old_url, url, were, kin):
        """Send the kin ticked there, and take home the ones who aren't."""
        for k in were:
            if k not in kin:
                shared_kin.leave_park(k, old_url)
        shared_kin.move_park(old_url, url)
        waiting, away = [], ""
        if set(kin) - set(were):
            from audio import nvda_speak
            nvda_speak("Trying the park.")
        for k in kin:
            if k in were:
                continue
            how, why = ("away", away) if away else shared_kin.can_get_in(k, url)
            if how == "away":
                # Nobody's password can be tried, so nobody's asked for one.
                away = why
                shared_kin.go_to_park(k, url)
                continue
            password = player = None
            while how == "password":
                cfg = load_agent_config(k)
                ask = _KinPasswordDialog(
                    self, k, name, player or cfg.get("park_player") or k)
                said = ask.ShowModal()
                password = ask.pw_field.GetValue().strip()
                player = ask.player_field.GetValue().strip() or k
                ask.Destroy()
                if said != wx.ID_OK:
                    break
                how, why = shared_kin.can_get_in(k, url, password)
                if how != "in":
                    wx.MessageBox(why, f"{k} can't get in yet",
                                  wx.OK | wx.ICON_WARNING, self)
            if how == "in":
                shared_kin.go_to_park(k, url, password, player)
            else:
                waiting.append(k)
        if away:
            wx.MessageBox(
                away + "\n\nThe park is saved, and the kin you ticked are set to "
                "go there, but their passwords haven't been tried. Once it "
                "answers, press Verify connection in each kin's Park settings.",
                "The park didn't answer", wx.OK | wx.ICON_WARNING, self)
        elif waiting:
            wx.MessageBox(
                f"{_names(waiting)} still need" + ("s" if len(waiting) == 1 else "")
                + " a password for this park, so nothing about "
                + ("it" if len(waiting) == 1 else "them") + " was changed.",
                "Not everyone went", wx.OK | wx.ICON_INFORMATION, self)

    def _on_remove(self, _event):
        i = self._picked()
        if i is None:
            return
        name, url = self._parks[i]
        who = shared_kin.who_goes(url)
        if wx.MessageBox(
                f"Take {name} off this list?" + (
                    f"\n\n{_names(who)} will still go there. To bring kin "
                    "home, edit the park and untick them first." if who else ""),
                "Remove a saved park",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) == wx.YES:
            del self._parks[i]
            shared_kin.save_parks(self._parks)
            self._refresh(i)
