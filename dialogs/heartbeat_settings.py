# SPDX-License-Identifier: CC0-1.0

"""dialogs.heartbeat_settings — per-kin proactive-heartbeat settings.

A focused sub-dialog, opened from the Cron tab's "Heartbeat…" button, so the
low-frequency heartbeat knobs stay out of the tab (the suite convention:
everyday controls on the tab, per-concern knobs behind a '… settings…'
button). Edits cfg["heartbeat"]: enabled, every_minutes, the active-hours
window, and where the kin's reach-outs go. Returns the dict via
get_heartbeat(); the caller persists it with the parent's _save_param."""

import re

import wx
from ._shared import KinTicks, TickList, _HistoryField


class HeartbeatSettingsDialog(wx.Dialog):
    def __init__(self, parent, kin, heartbeat=None):
        super().__init__(
            parent, title=f"Heartbeat — {kin}", size=(580, 560),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.kin = kin
        hb = dict(heartbeat or {})
        self._orig = hb

        # Named because it's the first thing you tab to and nothing precedes
        # it to lend it a name — it announced as a bare "edit, read only",
        # which tells you nothing about what dialog you just opened.
        info = wx.TextCtrl(
            self,
            name="What a heartbeat is",
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.BORDER_SIMPLE,
            value=(
                "A heartbeat gives this kin a quiet moment, on a timer, to "
                "reach out to you on its own — but only if it genuinely has "
                "something to say. Most of the time it will stay silent, and "
                "silence sends nothing. If it writes something but doesn't "
                "send it, it is asked once whether it meant to, and its answer "
                "is respected. Words it was never asked about are kept in "
                "logs\\heartbeat_unsent.log so they aren't lost. It only runs "
                "while Hearthkin is open.\n\n"
                "When: every so many minutes, counted from its last heartbeat, "
                "inside the hours you set -- or, if you fill in clock times, at "
                "those times instead. Opening Hearthkin doesn't set one off. "
                "It can also wait until you've been quiet with this kin "
                "for a while (your last message to it on the desktop, "
                "Telegram, Discord or in a room); 0 means it doesn't wait.\n\n"
                "Turning it on here is all it takes — the kin's ability to "
                "reach out is part of this feature; there's no separate tool "
                "to enable.\n\n"
                "About cost: each heartbeat runs the model at least once even "
                "when the kin decides to stay quiet, and twice when it is "
                "asked about something it wrote. On a kin that runs on your "
                "own machine that's free; on a kin using a paid online "
                "provider, keep the interval long so quiet check-ins don't "
                "add up."
            ),
        )
        info.SetMinSize((-1, 128))

        self.enable_check = wx.CheckBox(
            self, label="&Enable proactive heartbeat for this kin")
        self.enable_check.SetValue(bool(hb.get("enabled", False)))

        try:
            _every = int(hb.get("every_minutes", 120) or 120)
        except (TypeError, ValueError):
            _every = 120
        every_label = wx.StaticText(self, label="Give it a moment every (&minutes):")
        self.every_field = wx.TextCtrl(self, value=str(_every))

        start_label = wx.StaticText(self, label="Only between — &start (like 9:00 am or 09:00):")
        self.start_field = wx.TextCtrl(self, value=str(hb.get("active_start", "09:00")))
        end_label = wx.StaticText(self, label="and e&nd (like 10:00 pm or 22:00):")
        self.end_field = wx.TextCtrl(self, value=str(hb.get("active_end", "22:00")))

        # Fixed clock times (6 Dec 2026), asked for by the kin: "a fixed
        # heartbeat ... four times a day". Filled in, they replace the
        # minutes and the hours above. heartbeat_clock.fixed_times.
        from cron_helpers import cron_entry_fire_times
        _times = cron_entry_fire_times({"times": hb.get("times") or []})             if isinstance(hb.get("times"), list) else []
        times_label = wx.StaticText(
            self, label="Or at these &times instead (like 9 am, 1 pm, 5 pm, "
                        "9 pm; empty = use the minutes):")
        self.times_field = wx.TextCtrl(self, value=", ".join(_times))
        self.times_field.SetName(
            "Or at these times instead, separated by commas, like 9 am, 1 pm, "
            "5 pm, 9 pm. Filled in, they replace the minutes and the hours "
            "above. Empty means it goes every so many minutes.")

        # How much recent conversation a heartbeat brings (6 Dec 2026). It
        # was only in the kin's file, so the person couldn't see it: "the
        # less I can see, the shittier it is."
        try:
            _hist = max(0, int(hb.get("history_tokens", 2500)))
        except (TypeError, ValueError):
            _hist = 2500
        hist_label = wx.StaticText(
            self, label="Recent conversation it &brings, in tokens (2K is "
                        "about 1,500 words):")
        self.hist_field = _HistoryField(self, value=_hist)
        self.hist_field.SetName(
            "Recent conversation it brings, in tokens. Arrow through the "
            "sizes or type one. 2K is about 1,500 words. All that fits brings "
            "as much as the kin can hold. More costs more on every heartbeat.")

        # Wait until the person has been quiet with this kin (6 Dec 2026).
        # Before, nothing looked: a heartbeat could come two minutes after a
        # conversation ended. heartbeat_clock.py.
        try:
            _quiet = max(0, int(hb.get("quiet_minutes", 0) or 0))
        except (TypeError, ValueError):
            _quiet = 0
        quiet_label = wx.StaticText(
            self, label="Wait until I've been &quiet with this kin for "
                        "(minutes, 0 = don't wait):")
        self.quiet_field = wx.TextCtrl(self, value=str(_quiet))
        self.quiet_field.SetName(
            "Wait until I've been quiet with this kin for (minutes, 0 = "
            "don't wait). Counts from your last message to it anywhere: "
            "desktop, Telegram, Discord or a room it's in.")

        # How often this kin may write to each other kin (kin_mail), on
        # heartbeats and wake-ups alike. A cap like every other, so it's the
        # person's to set, not a number in the code (22 Nov 2026).
        try:
            _kpd = int(hb.get("kin_messages_per_day", 1))
        except (TypeError, ValueError):
            _kpd = 1
        kin_msgs_label = wx.StaticText(
            self, label="Messages it may write to each other &kin a day, "
                        "heartbeats and wake-ups (0 = none):")
        self.kin_msgs_field = wx.TextCtrl(self, value=str(max(0, _kpd)))
        self.kin_msgs_field.SetName(
            "Messages it may write to each other kin a day, heartbeats and "
            "wake-ups (0 = none)")

        # House news (22 Dec 2026), asked for by the kin. house_news.py.
        self.news_check = wx.CheckBox(
            self, label="&House news: tell it what the other kin have been "
                        "doing, and them about it")
        self.news_check.SetValue(bool(hb.get("house_news", True)))

        # Which kin it's for (29 Dec 2026). shared_kin.
        import shared_kin
        self.kin_ticks = KinTicks(
            self, [
                (k, {"own": "was sharing, and has changed since",
                     "same": "set the same as this one"}.get(how, ""),
                 how == "on")
                for k, how in shared_kin.who_beats(hb, kin).items()],
            label="Other k&in this is for:", all_label="Tick &all the kin",
            hint=f"({kin}'s heartbeat, and also the heartbeat of every kin "
                 "ticked here. Everything in this window is saved for each of "
                 "them, except the two settings below about places: where a "
                 "kin's messages go stays its own. A kin you untick keeps the "
                 "heartbeat it has now, and stops changing when this one "
                 "does.)",
            hint_name="What ticking a kin does", at_least=1)

        dest_label = wx.StaticText(self, label="Send its reach-outs t&o:")
        # Parallel to the Choice: (surface, id).
        self._dest_rows = [("desktop", "")]
        # The name the kin is shown and must say back. Taken from the SOURCE
        # config, never parsed back out of the display string — a label like
        # "Book club (Tuesdays)" loses its tail to that, and two groups whose names
        # differ only inside brackets would collide into one unaddressable name.
        self._dest_labels = ["Desktop"]
        choices = ["Desktop — the kin's own chat (you see it next time you open it)"]
        try:
            # Telegram and Discord people, groups and channels, from the one
            # list wake-ups and reach_out use too (reach_places).
            from kin_persistence import load_agent_config
            import reach_places
            for p in reach_places.place_rows(load_agent_config(kin) or {}):
                choices.append(p["display"])
                self._dest_rows.append((p["surface"], p["id"]))
                self._dest_labels.append(p["label"])
        except Exception:
            pass
        self.dest_choice = wx.Choice(self, choices=choices)
        cur = hb.get("destination") or {"surface": "desktop"}
        cur_key = (cur.get("surface", "desktop"), str(cur.get("id", "")))
        sel = 0
        for i, (s, rid) in enumerate(self._dest_rows):
            if (s, str(rid)) == cur_key:
                sel = i
                break
        self.dest_choice.SetSelection(sel)

        # ─── Other places this kin may write to, unprompted ───────────
        # The default above is where a reach-out goes when the kin doesn't say
        # where. THIS is the list it may name instead — and it is the entire
        # security model: a kin can reach nowhere that isn't ticked here.
        # Off for every kin until an operator ticks something.
        allow_info = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP,
            value=(
                "Below: anywhere else this kin may write to on its own. "
                "Nothing is ticked by default, and a kin can never reach a "
                "place that isn't ticked here — this list is the whole of what "
                "it can do.\n"
                "Tick a group and the kin can start a conversation there "
                "without being spoken to first. Everyone in that group will "
                "hear it, so tick the ones you're in."
            ),
        )
        allow_info.SetName("What ticking a place does")
        allow_info.SetMinSize((-1, 78))
        allow_label = wx.StaticText(
            self, label="Other places it may &write to (Space toggles):")
        # Skip row 0 — "desktop" is the kin's own chat, which is the default
        # target, not somewhere it addresses.
        self._allow_rows = self._dest_rows[1:]
        # "(Space toggles)" has to be in the NAME. The StaticText above is
        # never announced (this list has its own SetName, which wins), so the
        # one instruction telling you HOW to tick a place reached sighted
        # users only — on a list whose entire purpose is ticking.
        self.allow_list = TickList(self, "Places", choices[1:])
        self.allow_list.SetName("Other places it may write to (Space toggles)")
        self.allow_list.SetMinSize((-1, 100))
        cur_allowed = {
            (str(d.get("surface", "")), str(d.get("id", "")))
            for d in (hb.get("allowed_destinations") or [])
            if isinstance(d, dict)
        }
        for i, (s, rid) in enumerate(self._allow_rows):
            if (s, str(rid)) in cur_allowed:
                self.allow_list.Check(i, True)
        # The labels the kin will actually be shown and must say back.
        self._allow_labels = self._dest_labels[1:]

        ok_btn = wx.Button(self, wx.ID_OK, label="Sa&ve")
        cancel_btn = wx.Button(self, wx.ID_CANCEL, label="&Cancel")
        ok_btn.SetDefault()
        ok_btn.Bind(wx.EVT_BUTTON, self._on_ok)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(info, flag=wx.EXPAND | wx.ALL, border=8)
        sizer.Add(self.enable_check, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)
        for lab, fld in ((every_label, self.every_field),
                         (start_label, self.start_field),
                         (end_label, self.end_field),
                         (times_label, self.times_field),
                         (quiet_label, self.quiet_field),
                         (hist_label, self.hist_field)):
            sizer.Add(lab, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
            sizer.Add(fld, flag=wx.EXPAND | wx.LEFT | wx.RIGHT, border=8)
        sizer.Add(kin_msgs_label, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        sizer.Add(self.kin_msgs_field, flag=wx.EXPAND | wx.LEFT | wx.RIGHT,
                  border=8)
        sizer.Add(self.news_check, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        self.kin_ticks.add_to(sizer)
        sizer.Add(dest_label, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        sizer.Add(
            self.dest_choice,
            flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)
        sizer.Add(allow_info, flag=wx.EXPAND | wx.LEFT | wx.RIGHT, border=8)
        sizer.Add(allow_label, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        sizer.Add(self.allow_list, proportion=1,
                  flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)
        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        btn_row.AddStretchSpacer(1)
        btn_row.Add(ok_btn, flag=wx.RIGHT, border=4)
        btn_row.Add(cancel_btn)
        sizer.Add(btn_row, flag=wx.EXPAND | wx.ALL, border=8)
        self.SetSizer(sizer)

    def get_kin(self):
        """[the other kin ticked]"""
        return self.kin_ticks.ticked()

    def _on_ok(self, event):
        for fld, name in ((self.start_field, "start"), (self.end_field, "end")):
            v = fld.GetValue().strip()
            from cron_helpers import _norm_hhmm
            t = _norm_hhmm(v)
            if t:
                fld.SetValue(t)   # saved 24-hour, as always
            else:
                wx.MessageBox(
                    f"The {name} time needs to look like 9:00 am, 10 pm or "
                    f"22:30. Got: {v!r}",
                    "Invalid time", wx.OK | wx.ICON_ERROR, self)
                fld.SetFocus()
                return  # keep dialog open
        times, bad = self._read_times()
        if bad:
            wx.MessageBox(
                "Each time needs to look like 9:00 am, 10 pm or 22:30, with "
                f"commas between them. This one isn't: {bad!r}",
                "Invalid time", wx.OK | wx.ICON_ERROR, self)
            self.times_field.SetFocus()
            return
        self.times_field.SetValue(", ".join(times))
        event.Skip()

    def _read_times(self):
        """(sorted times, first unreadable piece or None)."""
        from cron_helpers import _norm_hhmm
        out = []
        for piece in re.split(r"[,;]", self.times_field.GetValue()):
            piece = piece.strip()
            if not piece:
                continue
            t = _norm_hhmm(piece)
            if not t:
                return [], piece
            if t not in out:
                out.append(t)
        return sorted(out), None

    def get_heartbeat(self):
        out = dict(self._orig)
        try:
            every = max(5, min(1440, int(self.every_field.GetValue().strip() or "120")))
        except (TypeError, ValueError):
            every = 120

        def _norm(v, fb):
            from cron_helpers import _norm_hhmm
            return _norm_hhmm(v) or fb

        try:
            kpd = max(0, min(100, int(self.kin_msgs_field.GetValue().strip() or "1")))
        except (TypeError, ValueError):
            kpd = 1
        try:
            quiet = max(0, min(1440, int(self.quiet_field.GetValue().strip() or "0")))
        except (TypeError, ValueError):
            quiet = 0
        self.hist_field._commit(None)   # a size typed, then OK at once
        hist = self.hist_field.GetIntValue()
        times, _bad = self._read_times()
        surface, rid = self._dest_rows[max(0, self.dest_choice.GetSelection())]
        dest = {"surface": surface}
        if surface != "desktop" and rid:
            dest["id"] = rid
        allowed = []
        for i, (s, rid) in enumerate(self._allow_rows):
            if not self.allow_list.IsChecked(i):
                continue
            allowed.append({
                # The label is the contract: it's what the kin is shown in its
                # tool schema and what it must say back to send there.
                "label": self._allow_labels[i],
                "surface": s,
                "id": str(rid),
            })
        out.update({
            "enabled": bool(self.enable_check.GetValue()),
            "every_minutes": every,
            "active_start": _norm(self.start_field.GetValue(), "09:00"),
            "active_end": _norm(self.end_field.GetValue(), "22:00"),
            "destination": dest,
            "allowed_destinations": allowed,
            "kin_messages_per_day": kpd,
            "quiet_minutes": quiet,
            "times": times,
            "history_tokens": hist,
            "house_news": self.news_check.GetValue(),
        })
        return out
