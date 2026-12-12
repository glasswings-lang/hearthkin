# SPDX-License-Identifier: CC0-1.0
"""dialogs.places -- the places a kin can reach beyond its own folder
(1 Dec 2026).

The list lives outside the kin's folder (tools/_places.py), so only the
person changes it, here. One entry per line, read out plainly: what it is,
where, and whether the kin can write there. Adding something broad (a whole
drive, the home folder, another kin's folder, Hearthkin's own folder) asks
first and says what it would open. The person-only folder can't be added.

Keyboard: the list, "Can write here" and "Only while talking" for the
selected place, Add folder, Add file, Remove, Save, Cancel. Nothing is saved
until Save. "Only while talking" (12 Dec 2026): open in chat, shut on the
kin's wake-ups and heartbeats, when nobody is watching.
"""

from pathlib import Path

import wx

from hearthkin_paths import config_dir, kin_dir
from tools import _places


def label_for(entry):
    """How a place is read out: name, path, read only or read and write."""
    raw = entry["path"]
    real = _places.entry_path(raw)
    name = ("The kin inbox" if raw == _places.INBOX else
            "The house folder, shared by every kin" if raw == _places.HOUSE
            else "The logbook of what changed, shared by every kin"
            if raw == _places.LOGBOOK
            else ("Folder" if real.is_dir() else "File"))
    rw = "read and write" if entry.get("write") else "read only"
    if entry.get("chat_only"):
        rw += ", only while talking"
    return f"{name}: {real}, {rw}"


def broad_reason(path, kin):
    """Why adding `path` would open more than it looks like, or ""."""
    try:
        p = Path(path).expanduser().resolve()
    except Exception:
        return ""
    home = Path.home().resolve()
    hk = config_dir().resolve()
    kins = (config_dir() / "kin").resolve()
    if p.parent == p:
        return f"{p} is a whole drive: everything on it"
    if p == home:
        return "that's your whole home folder: your documents and everything else in it"
    if p == hk:
        return "that's all of Hearthkin's own folder: every kin's files, and your settings"
    if p == kins:
        return "that's the folder holding every kin: all of their files"
    if kins in p.parents or p == kins:
        other = p.relative_to(kins).parts[0] if p != kins else ""
        if other and other.casefold() != (kin or "").casefold():
            return f"that's inside {other}'s folder: {other}'s own files"
    if p in home.parents:
        return f"{p} holds your home folder and more"
    return ""


def refuse_reason(path):
    if _places.is_person_only(path):
        return ("That folder holds what only you decide, and no kin can be "
                "given it.")
    return ""


class PlacesDialog(wx.Dialog):
    def __init__(self, parent, kin):
        super().__init__(parent, title=f"Places {kin} can reach",
                         size=(720, 520))
        self.kin = kin
        self.entries = [dict(e) for e in _places.load_raw(kin)]

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        intro = wx.TextCtrl(
            panel, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP
            | wx.TE_NO_VSCROLL,
            value=(f"Besides its own folder, {kin} can reach these places on "
                   f"Telegram, Discord, wake-ups and heartbeats. (On the "
                   f"desktop its file tools reach anywhere, unless you've "
                   f"switched on \"Keep file tools in desktop chat to the "
                   f"kin folder and its places\" in Tool settings.) A place "
                   f"marked \"only while talking\" is shut on its wake-ups "
                   f"and heartbeats, when nobody is watching. {kin} "
                   f"can't change this list; only you can, here. Anything a "
                   f"kin writes in a shared place in a turn where it read the "
                   f"web is marked, so the others know."))
        intro.SetMinSize((-1, 100))
        intro.SetName("What this list does")
        s.Add(intro, flag=wx.EXPAND | wx.ALL, border=8)

        s.Add(wx.StaticText(panel, label="&Places:"),
              flag=wx.LEFT | wx.RIGHT, border=8)
        self.lst = wx.ListBox(panel, style=wx.LB_SINGLE)
        self.lst.SetName("Places")
        self.lst.Bind(wx.EVT_LISTBOX, lambda e: self._sync_write())
        s.Add(self.lst, proportion=1,
              flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)

        self.write_check = wx.CheckBox(panel, label="Can &write here")
        self.write_check.Bind(wx.EVT_CHECKBOX, self._on_write)
        s.Add(self.write_check, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)
        self.chat_only_check = wx.CheckBox(
            panel, label="Only while &talking, not on wake-ups or heartbeats")
        self.chat_only_check.Bind(wx.EVT_CHECKBOX, self._on_chat_only)
        s.Add(self.chat_only_check, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM,
              border=8)

        row = wx.BoxSizer(wx.HORIZONTAL)
        self.add_folder_btn = wx.Button(panel, label="Add &folder…")
        self.add_folder_btn.Bind(wx.EVT_BUTTON, self._on_add_folder)
        self.add_file_btn = wx.Button(panel, label="Add f&ile…")
        self.add_file_btn.Bind(wx.EVT_BUTTON, self._on_add_file)
        self.remove_btn = wx.Button(panel, label="&Remove")
        self.remove_btn.Bind(wx.EVT_BUTTON, self._on_remove)
        for b in (self.add_folder_btn, self.add_file_btn, self.remove_btn):
            row.Add(b, flag=wx.RIGHT, border=6)
        s.Add(row, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)

        btns = wx.BoxSizer(wx.HORIZONTAL)
        ok = wx.Button(panel, wx.ID_OK, label="&Save")
        ok.Bind(wx.EVT_BUTTON, self._on_save)
        btns.Add(ok, flag=wx.RIGHT, border=6)
        btns.Add(wx.Button(panel, wx.ID_CANCEL, label="&Cancel"))
        s.Add(btns, flag=wx.ALIGN_RIGHT | wx.ALL, border=8)
        panel.SetSizer(s)
        self._fill(0)
        self.lst.SetFocus()

    # -- list ------------------------------------------------------------
    def _fill(self, select=None):
        self.lst.Set([label_for(e) for e in self.entries])
        if self.entries:
            i = 0 if select is None else max(0, min(select, len(self.entries) - 1))
            self.lst.SetSelection(i)
        self._sync_write()

    def _sync_write(self):
        i = self.lst.GetSelection()
        has = i != wx.NOT_FOUND and i < len(self.entries)
        self.write_check.Enable(has)
        self.chat_only_check.Enable(has)
        self.remove_btn.Enable(has)
        self.write_check.SetValue(bool(has and self.entries[i].get("write")))
        self.chat_only_check.SetValue(
            bool(has and self.entries[i].get("chat_only")))

    def _on_write(self, _e):
        i = self.lst.GetSelection()
        if i == wx.NOT_FOUND:
            return
        self.entries[i]["write"] = self.write_check.GetValue()
        self.lst.SetString(i, label_for(self.entries[i]))

    def _on_chat_only(self, _e):
        i = self.lst.GetSelection()
        if i == wx.NOT_FOUND:
            return
        self.entries[i]["chat_only"] = self.chat_only_check.GetValue()
        self.lst.SetString(i, label_for(self.entries[i]))

    # -- adding ----------------------------------------------------------
    def add_path(self, path, confirm=None):
        """Add `path` (read only to begin with). `confirm(question) -> bool`
        is asked for something broad; returns a message, or "" when added."""
        why = refuse_reason(path)
        if why:
            return why
        try:
            real = Path(path).expanduser().resolve()
        except Exception:
            return "That path can't be used."
        for e in self.entries:
            try:
                if _places.entry_path(e["path"]).resolve() == real:
                    return "That place is already on the list."
            except Exception:
                pass
        broad = broad_reason(real, self.kin)
        if broad:
            ask = confirm or self._ask
            if not ask(f"Open this to {self.kin}? {broad[0].upper()}{broad[1:]}."):
                return "Not added."
        self.entries.append({"path": str(real), "write": False})
        self._fill(len(self.entries) - 1)
        return ""

    def _ask(self, question):
        return wx.MessageBox(question, "Are you sure?",
                             wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
                             self) == wx.YES

    def _on_add_folder(self, _e):
        with wx.DirDialog(self, f"A folder {self.kin} can reach") as d:
            if d.ShowModal() == wx.ID_OK:
                msg = self.add_path(d.GetPath())
                if msg and msg != "Not added.":
                    wx.MessageBox(msg, "Places", wx.OK, self)

    def _on_add_file(self, _e):
        with wx.FileDialog(self, f"A file {self.kin} can reach",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as d:
            if d.ShowModal() == wx.ID_OK:
                msg = self.add_path(d.GetPath())
                if msg and msg != "Not added.":
                    wx.MessageBox(msg, "Places", wx.OK, self)

    def _on_remove(self, _e):
        i = self.lst.GetSelection()
        if i == wx.NOT_FOUND:
            return
        del self.entries[i]
        self._fill(i)

    def _on_save(self, _e):
        _places.save_raw(self.kin, self.entries)
        self.EndModal(wx.ID_OK)
