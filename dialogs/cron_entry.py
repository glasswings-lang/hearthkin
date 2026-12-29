# SPDX-License-Identifier: CC0-1.0

"""dialogs.cron_entry - extracted from the former monolithic dialogs.py."""

import re

import wx
from ._shared import KinTicks, TickList, _HistoryField


class CronEntryDialog(wx.Dialog):
    """Edit one cron entry's time, prompt, and enabled state. Invoked by
    EditKinDialog's cron section when the user clicks Add entry or Edit
    entry. Returns the new {time, prompt, enabled} dict via get_entry()
    if the user clicks OK.

    Time format is validated as HH:MM 24-hour on save (with one-digit
    hours like '8:00' normalized to '08:00'). Empty prompts are
    rejected. Both checks show a wx.MessageBox and keep the dialog open
    on failure so the user can correct without retyping the rest."""

    def __init__(self, parent, kin, entry=None):
        super().__init__(
            parent,
            title=f"Wake-up — {kin}",
            size=(560, 580),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.kin = kin
        defaults = entry or {}
        self._orig_entry = defaults
        default_prompt = (
            defaults.get("prompt")
            or f"I'm {kin}. What do I want to do today?"
        )

        # Fire-times. One HH:MM, or several comma-separated
        # ("09:00, 15:00, 21:00") so a routine that happens several times a
        # day is ONE entry, not one-per-time. Pre-fill from whatever shape the
        # entry already has (a times list, an interval, or a legacy single
        # time) by expanding it to explicit times.
        from cron_helpers import cron_entry_fire_times
        _fire = cron_entry_fire_times(defaults) if defaults else []
        _times_value = ", ".join(_fire) if _fire else "08:00"
        time_label = wx.StaticText(
            self, label="&Times (like 9:00 pm or 21:00; commas between several):")
        self.times_field = wx.TextCtrl(self, value=_times_value)

        # Which days it runs (1 Dec 2026, for a weekly wake-up). Nothing
        # ticked, or all seven, is every day. The task still fires daily;
        # on other days the wake-up stops before the model is called.
        days_label = wx.StaticText(
            self, label="&Days it runs (none ticked means every day):")
        self.days_list = TickList(self, "Days")
        self.days_list.Set(["Monday", "Tuesday", "Wednesday", "Thursday",
                            "Friday", "Saturday", "Sunday"])
        _days = (defaults or {}).get("days")
        if isinstance(_days, list):
            for _d in _days:
                if isinstance(_d, int) and 0 <= _d <= 6:
                    self.days_list.Check(_d, True)
        self.days_list.SetMinSize((-1, 150))
        # Or one day, and never again (29 Dec 2026).
        from cron_helpers import once_day, say_day
        _once = once_day(defaults)
        once_label = wx.StaticText(
            self, label="Or &just once, on this day (like tomorrow, Friday or "
                        "3 January; empty = it keeps coming):")
        self.once_field = wx.TextCtrl(
            self, value=say_day(_once).split(" ", 1)[1] if _once else "")

        # Inline overlap warning, hidden until an overlap is found on OK. A
        # read-only multi-line TextCtrl (not StaticText) so it's tab-reachable
        # and NVDA reads it; created right after the time field so it lands
        # next in tab order — right where someone correcting the time is.
        self.overlap_warning = wx.TextCtrl(
            self, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.BORDER_SIMPLE,
        )
        self.overlap_warning.SetMinSize((-1, 52))
        # Nothing precedes it that can act as a buddy label, so without a
        # name NVDA announces the warning as an unnamed edit field.
        self.overlap_warning.SetName("Time overlap warning")
        self.overlap_warning.Hide()
        # The time the user has already been warned about and chosen to keep,
        # so a second OK on the same clashing time goes through — warn once,
        # then it's their call.
        self._overlap_ack_time = None

        prompt_label = wx.StaticText(self, label="&Prompt:")
        self.prompt_field = wx.TextCtrl(
            self, value=default_prompt, style=wx.TE_MULTILINE,
        )
        self.prompt_field.SetMinSize((-1, 100))

        # Which kin it's for (29 Dec 2026): written once, saved to each one
        # that's ticked. See shared_kin. Not there with only one kin.
        import shared_kin
        self._has = shared_kin.who_has(defaults, kin)
        self._was_on = {k for k, how in self._has.items() if how == "on"}
        self.kin_ticks = KinTicks(
            self, [(kin, "", True)] + [
                (k, {"own": "has its own version of this one",
                     "words": "has one with the same words"}.get(how, ""),
                 how == "on") for k, how in self._has.items()],
            label="K&in this is for:", all_label="Tick &all the kin",
            hint="(Everything in this window is saved for each kin ticked "
                 "here, except the model that runs it and where its message "
                 "goes: those stay each kin's own. Untick a kin and this "
                 "wake-up is taken away from it. A kin that has one like "
                 "this already, and isn't ticked, keeps it as it is; tick it "
                 "and this one takes its place.)",
            hint_name="What ticking a kin does")

        self.enabled_check = wx.CheckBox(
            self, label="&Enabled — fire this entry on schedule",
        )
        self.enabled_check.SetValue(bool(defaults.get("enabled", True)))

        # Own history (see hearthkin_cron.own_history_path). Off by default:
        # most wake-ups keep their continuity by sharing the chat. A job that
        # writes something apart from the chat -- fiction, a separate journal
        # -- is better off seeing only its own past runs, and keeping them out
        # of the conversation.
        self.own_history_check = wx.CheckBox(
            self, label="&Keep this job's history separate from the chat",
        )
        self.own_history_check.SetValue(bool(defaults.get("own_history")))
        own_history_hint = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP | wx.TE_NO_VSCROLL,
            value="(When ticked, this job sees only its own past runs, not "
                  "the chat, and its runs aren't saved into the chat. Good "
                  "for fiction or writing jobs. Unticked, it shares the chat "
                  "as usual.)",
        )
        own_history_hint.SetMinSize((-1, 56))
        own_history_hint.SetName("What a separate history does")

        # How much recent conversation it brings (6 Dec 2026). Wake-ups
        # always brought all of it that fit, and nothing said so; heartbeats
        # had a size nobody could see. hearthkin_cron.entry_history_tokens.
        try:
            _hist = max(0, int(defaults.get("history_tokens", 0) or 0))
        except (TypeError, ValueError):
            _hist = 0
        hist_label = wx.StaticText(
            self, label="Recent conversation it &brings, in tokens (2K is "
                        "about 1,500 words):")
        self.hist_field = _HistoryField(self, value=_hist)
        self.hist_field.SetName(
            "Recent conversation it brings, in tokens. Arrow through the "
            "sizes or type one. All that fits is how wake-ups have always "
            "worked. 2K is about 1,500 words. Less costs less on every run.")
        self._hist_label = hist_label

        # Outcome-based tend retry. Only meaningful for tending entries (ones
        # that hand the kin staging to process). When > 0, if this wake-up has
        # pending staging but the kin's reply calls no tools, it's re-prompted
        # to issue the real call. 0 = off. (A choice, not a SpinCtrl — NVDA.)
        retry_label = wx.StaticText(
            self, label="&Retry tending if no tool call fired:",
        )
        self.retry_choice = wx.Choice(self, choices=["0 (off)", "1", "2", "3"])
        try:
            _init_retry = max(0, min(3, int(defaults.get("tend_retry", 0) or 0)))
        except (TypeError, ValueError):
            _init_retry = 0
        self.retry_choice.SetSelection(_init_retry)
        # A StaticText here would buddy-label nothing — the next control
        # already has its own label — so this guidance would reach sighted
        # users only. Read-only TextCtrl puts it in tab order.
        retry_hint = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP | wx.TE_NO_VSCROLL,
            value="(Only matters for tending wake-ups. Leave at 0 for "
                  "check-in prompts that don't use tools.)",
        )
        retry_hint.SetMinSize((-1, 40))
        retry_hint.SetName("When tend retry applies")

        # One more try, for ANY job (see hearthkin_cron._maybe_gesture_retry).
        # The tend retry above only covers tending; a journal job that says
        # "let me write today's entry" and calls nothing had no second chance.
        # Judged by whether a tool ran, not by the wording. Off by default: a
        # check-in job that just talks has nothing to retry.
        self.gesture_retry_check = wx.CheckBox(
            self,
            label="&Give it one more try if no tool runs",
        )
        self.gesture_retry_check.SetValue(bool(defaults.get("gesture_retry")))
        gesture_retry_hint = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP | wx.TE_NO_VSCROLL,
            value="(For jobs meant to use tools, like writing a journal "
                  "entry. If a run ends without any tool actually running, "
                  "say it only described the writing, it gets one reminder "
                  "and one more turn. If there was really nothing to do, it "
                  "can just say so. Only once, so it can't loop.)",
        )
        gesture_retry_hint.SetMinSize((-1, 56))
        gesture_retry_hint.SetName("What one more try does")

        # Skip when there's nothing to tend (24 Nov 2026, from an outside
        # review): a tending job with no pending notes ran the model anyway
        # (one kin spent a night's calls searching its own log). Off by
        # default, and meant only for tending jobs, never a kin's own-time
        # or journal wake-ups.
        self.only_if_tending_check = wx.CheckBox(
            self,
            label="Only run when there are memory &notes to tend",
        )
        self.only_if_tending_check.SetValue(
            bool(defaults.get("only_if_tending")))
        only_if_tending_hint = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP | wx.TE_NO_VSCROLL,
            value="(For a tending job. If no memory notes are waiting, this "
                  "wake-up is skipped without calling the model, and a line "
                  "says so in the wake-up log. Leave it off for a kin's own "
                  "time or a journal wake-up, which have work whether or not "
                  "notes are waiting.)",
        )
        only_if_tending_hint.SetMinSize((-1, 56))
        only_if_tending_hint.SetName("When a wake-up is skipped")

        # --- Which model runs this wake-up (15 Nov 2026) ---
        # Blank = the kin's own model. A job can be handed to another model
        # (a steadier one for tool-heavy work, say) while chat stays put.
        # The label is created right before the read-only box it names
        # (wxMSW takes a TextCtrl's name from the preceding StaticText).
        self._wake_model = ""
        _m = defaults.get("model")
        if isinstance(_m, str):
            self._wake_model = _m.strip()
        try:
            from kin_persistence import load_agent_config as _lac
            self._kin_cfg = _lac(kin) or {}
        except Exception:
            self._kin_cfg = {}
        model_label = wx.StaticText(self, label="Model that runs this wake-up:")
        self.model_display = wx.TextCtrl(
            self, style=wx.TE_READONLY | wx.TE_MULTILINE | wx.TE_NO_VSCROLL | wx.TE_WORDWRAP)
        self.model_display.SetMinSize((-1, 44))
        self.model_display.SetName("Model that runs this wake-up")
        self.model_btn = wx.Button(self, label="Choose a &model for this wake-up…")
        self.model_btn.Bind(wx.EVT_BUTTON, self._on_choose_model)
        self.model_own_btn = wx.Button(self, label="&Use the kin's own model")
        self.model_own_btn.Bind(wx.EVT_BUTTON, self._on_use_own_model)
        self._show_wake_model()

        # --- Where does this wake-up's message go? (destination addressing) ---
        # A cron reply is always recorded in the kin's own chat history +
        # journal. This picks where it's ALSO sent outward. The kin's Telegram
        # DMs and groups are listed so the operator can address the output
        # somewhere specific (the live pain: cron output never reached groups).
        # Leaving everything unticked keeps the historic behavior. A read-only
        # multi-line TextCtrl for the explainer so NVDA reads it in tab order.
        # dest_label is created further down, immediately before the checklist
        # it names. It reads as though it belongs up here beside the explainer,
        # and on screen it still sits there -- but the accessible name comes
        # from creation order, not sizer order, and only a StaticText that is
        # the IMMEDIATELY preceding sibling counts. Created here it named the
        # explainer instead, and the checklist was left announcing as a bare
        # "check list box".
        dest_help = wx.TextCtrl(
            self,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.BORDER_SIMPLE,
            value=(
                "Tick specific places to send this scheduled message exactly "
                "there — a Telegram group, a Telegram or Discord DM, a "
                "Discord channel. Leave everything unticked to "
                "keep the old behavior (it goes to everyone who has 'Mirror "
                "desktop messages' on, on Telegram or Discord). 'Desktop "
                "only' records it in the kin's "
                "chat and journal and sends it nowhere outward."
            ),
        )
        dest_help.SetMinSize((-1, 62))
        # Parallel to the checklist rows: (surface, id, label).
        self._dest_rows = [("desktop", "", "Desktop only")]
        choices = ["Desktop only — record it, send nowhere outward"]
        try:
            # Telegram and Discord, from the one list reach_out and the
            # heartbeat use too (reach_places).
            from kin_persistence import load_agent_config
            import reach_places
            for p in reach_places.place_rows(load_agent_config(kin) or {}):
                choices.append(p["display"])
                self._dest_rows.append((p["surface"], p["id"], p["label"]))
        except Exception:
            pass
        # Created here, immediately before the list, because that is the only
        # position wxMSW will take a label from. Still added to the sizer above
        # the explainer, so nothing moves on screen.
        dest_label = wx.StaticText(self, label="&Send this message to:")
        self.dest_list = TickList(self, "Send to", choices)
        self.dest_list.SetMinSize((-1, 110))
        _existing = {
            (d.get("surface"), str(d.get("id", "")))
            for d in (defaults.get("destinations") or [])
            if isinstance(d, dict)
        }
        for _i, (_s, _rid, _lbl) in enumerate(self._dest_rows):
            if (_s, str(_rid)) in _existing:
                self.dest_list.Check(_i, True)

        ok_btn = wx.Button(self, wx.ID_OK, label="&OK")
        cancel_btn = wx.Button(self, wx.ID_CANCEL, label="&Cancel")
        ok_btn.SetDefault()
        ok_btn.Bind(wx.EVT_BUTTON, self._on_ok)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(time_label, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        sizer.Add(
            self.times_field,
            flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            border=8,
        )
        sizer.Add(days_label, flag=wx.LEFT | wx.RIGHT, border=8)
        sizer.Add(self.days_list,
                  flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)
        sizer.Add(once_label, flag=wx.LEFT | wx.RIGHT, border=8)
        sizer.Add(self.once_field,
                  flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)
        sizer.Add(
            self.overlap_warning,
            flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8,
        )
        sizer.Add(prompt_label, flag=wx.LEFT | wx.RIGHT, border=8)
        sizer.Add(
            self.prompt_field,
            proportion=1,
            flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM,
            border=8,
        )
        self.kin_ticks.add_to(sizer)
        sizer.Add(
            self.enabled_check, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8,
        )
        sizer.Add(
            self.own_history_check, flag=wx.LEFT | wx.RIGHT, border=8,
        )
        sizer.Add(
            own_history_hint,
            flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8,
        )
        sizer.Add(self._hist_label, flag=wx.LEFT | wx.RIGHT, border=8)
        sizer.Add(self.hist_field,
                  flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)
        sizer.Add(retry_label, flag=wx.LEFT | wx.RIGHT, border=8)
        sizer.Add(
            self.retry_choice,
            flag=wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8,
        )
        sizer.Add(retry_hint, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)
        sizer.Add(
            self.gesture_retry_check, flag=wx.LEFT | wx.RIGHT, border=8,
        )
        sizer.Add(
            gesture_retry_hint,
            flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8,
        )
        sizer.Add(
            self.only_if_tending_check, flag=wx.LEFT | wx.RIGHT, border=8,
        )
        sizer.Add(
            only_if_tending_hint,
            flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8,
        )
        sizer.Add(model_label, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        sizer.Add(self.model_display, flag=wx.EXPAND | wx.LEFT | wx.RIGHT, border=8)
        model_row = wx.BoxSizer(wx.HORIZONTAL)
        model_row.Add(self.model_btn, flag=wx.RIGHT, border=4)
        model_row.Add(self.model_own_btn)
        sizer.Add(model_row, flag=wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM, border=8)
        sizer.Add(dest_label, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        sizer.Add(
            dest_help, flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)
        sizer.Add(
            self.dest_list,
            flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)
        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        btn_row.AddStretchSpacer(1)
        btn_row.Add(ok_btn, flag=wx.RIGHT, border=4)
        btn_row.Add(cancel_btn)
        sizer.Add(btn_row, flag=wx.EXPAND | wx.ALL, border=8)
        self.SetSizer(sizer)

    def get_kin(self):
        """(whether this kin is ticked, [the other kin that are])"""
        ticked = self.kin_ticks.ticked()
        return self.kin in ticked, [k for k in ticked if k != self.kin]

    def _show_wake_model(self):
        own = (self._kin_cfg.get("model") or "").strip() or "none set"
        if self._wake_model:
            text = f"{self._wake_model} (this wake-up only; the kin's own is {own})"
        else:
            text = f"The kin's own model: {own}"
        self.model_display.SetValue(text)
        self.model_own_btn.Enable(bool(self._wake_model))

    def _on_choose_model(self, _event):
        try:
            from model_browser import ModelBrowserDialog
        except ImportError as e:
            wx.MessageBox(f"The model list couldn't open: {e}", "Error",
                          wx.OK | wx.ICON_ERROR, self)
            return
        current = self._wake_model or (self._kin_cfg.get("model") or "").strip()
        dlg = ModelBrowserDialog(
            self, current_model=current,
            ollama_host=str(self._kin_cfg.get("ollama_host_name", "") or ""),
            show_machine_picker=False)
        try:
            if dlg.ShowModal() == wx.ID_OK:
                self.set_wake_model(dlg.get_selected_model() or "")
        finally:
            dlg.Destroy()
        self.model_btn.SetFocus()

    def _on_use_own_model(self, _event):
        self.set_wake_model("")
        self.model_btn.SetFocus()

    def set_wake_model(self, model):
        """Set this wake-up's model; the kin's own (or "") means none of its own."""
        m = (model or "").strip()
        if m == (self._kin_cfg.get("model") or "").strip():
            m = ""
        self._wake_model = m
        self._show_wake_model()

    def _on_ok(self, event):
        raw = self.times_field.GetValue().strip()
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        normed, bad = [], []
        from cron_helpers import _norm_hhmm
        for p in parts:
            t = _norm_hhmm(p)
            if t:
                normed.append(t)
            else:
                bad.append(p)
        if not normed or bad:
            problem = (f" Couldn't read: {', '.join(repr(b) for b in bad)}."
                       if bad else "")
            wx.MessageBox(
                "Give one or more times, like 8:00 am, 2:30 pm or 21:00. "
                "Separate several with commas, like "
                "'9 am, 3 pm, 9 pm'." + problem,
                "Invalid time",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return  # don't Skip — dialog stays open
        from cron_helpers import read_day
        once = self.once_field.GetValue().strip()
        if once and (read_day(once) is None or len(set(normed)) > 1):
            wx.MessageBox(
                "A wake-up for one day needs just one time."
                if read_day(once) else
                f"Couldn't read the day {once!r}, or it's gone already. Write "
                "it like tomorrow, Friday or 3 January, or leave it empty for "
                "a wake-up that keeps coming.",
                "Just once", wx.OK | wx.ICON_ERROR, self)
            self.once_field.SetFocus()
            return
        # De-dup, sort, and re-render canonical so the field is tidy.
        normed = sorted(dict.fromkeys(normed))
        self.times_field.SetValue(", ".join(normed))
        prompt = self.prompt_field.GetValue().strip()
        if not prompt:
            wx.MessageBox(
                "Prompt can't be empty. The model needs something to "
                "respond to when the wake-up fires.",
                "Missing prompt",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return
        mine, others = self.get_kin()
        if not (mine or others):
            wx.MessageBox(
                "Tick at least one kin for this wake-up. To get rid of it, "
                "press Cancel, then Remove on the list of wake-ups.",
                "Nobody ticked", wx.OK | wx.ICON_ERROR, self)
            return
        # Overlap warning. An enabled entry firing at the same minute as
        # another kin's enabled cron can queue behind it if both use the same
        # Ollama, and time out. (Until 24 Nov 2026 this said "the kin share one
        # GPU" as fact; Hearthkin can't know where a kin's model runs.) Warn once (naming who), then let the user keep it
        # if they mean to. Disabled entries never fire, so skip the check.
        if self.enabled_check.GetValue():
            # Check every fire-time; collect which times clash with whom.
            clashes_by_time = {}
            for t in normed:
                try:
                    from kin_persistence import cron_time_collisions
                    cl = cron_time_collisions(self.kin, t)
                except Exception:
                    cl = []
                if cl:
                    clashes_by_time[t] = sorted({k for k, _ in cl})
            # Kin that share this one always wake together. That's said when
            # it's news, not every time the words are changed.
            for t in list(clashes_by_time):
                rest = [k for k in clashes_by_time[t]
                        if k not in others and k not in self._was_on]
                if rest:
                    clashes_by_time[t] = rest
                else:
                    del clashes_by_time[t]
            from cron_helpers import cron_entry_fire_times
            together = ([self.kin] if mine else []) + others
            if len(together) > 1 and (
                    set(others) != self._was_on
                    or cron_entry_fire_times(self._orig_entry) != normed
                    or not self._orig_entry.get("enabled")):
                clashes_by_time[""] = together
            ack_key = ",".join(normed + together)
            if clashes_by_time and self._overlap_ack_time != ack_key:
                self._overlap_ack_time = ack_key
                bits = [
                    f"{t} overlaps {', '.join(ks)}'s wake-up" if t else
                    f"{', '.join(ks[:-1])} and {ks[-1]} will wake at the "
                    "same time"
                    for t, ks in sorted(clashes_by_time.items())
                ]
                msg = (
                    "Heads up — " + "; ".join(bits) + ". If these kin use "
                    "the same Ollama, one waits for the other and can time "
                    "out. Kin on an online provider don't wait for each "
                    "other. Change the times above, or press OK again to "
                    "keep them anyway."
                )
                self.overlap_warning.SetValue(msg)
                if not self.overlap_warning.IsShown():
                    self.overlap_warning.Show()
                    self.Layout()
                try:
                    from audio import nvda_speak
                    nvda_speak(msg)
                except Exception:
                    pass
                self.times_field.SetFocus()
                self.times_field.SelectAll()
                return  # keep the dialog open so they can adjust
        event.Skip()  # accept — normal OK behavior closes the dialog

    def get_entry(self):
        # Preserve any other keys the entry already had (forward-compatible),
        # then overwrite the fields this dialog owns.
        out = dict(getattr(self, "_orig_entry", {}) or {})
        times = [t.strip() for t in self.times_field.GetValue().split(",") if t.strip()]
        out.update({
            "times": times,
            "prompt": self.prompt_field.GetValue().strip(),
            "enabled": bool(self.enabled_check.GetValue()),
            "tend_retry": int(self.retry_choice.GetSelection()),
            "gesture_retry": bool(self.gesture_retry_check.GetValue()),
            "only_if_tending": bool(self.only_if_tending_check.GetValue()),
        })
        self.hist_field._commit(None)   # a size typed, then OK at once
        _h = self.hist_field.GetIntValue()
        if _h:
            out["history_tokens"] = _h
        else:
            out.pop("history_tokens", None)
        days = [i for i in range(7) if self.days_list.IsChecked(i)]
        if days and len(days) < 7:
            out["days"] = days
        else:
            out.pop("days", None)
        from cron_helpers import read_day
        once = read_day(self.once_field.GetValue()) \
            if self.once_field.GetValue().strip() else None
        out.pop("once", None)
        out.pop("done", None)
        if once:
            out["once"] = once.isoformat()
            out.pop("days", None)
        # Own history keeps ONE name for the job's life, so unticking and
        # ticking again picks the same history back up instead of starting
        # an empty one. An entry set up by hand with a name keeps that name.
        prev = out.get("own_history")
        name = (prev if isinstance(prev, str) and prev.strip()
                else out.get("own_history_name"))
        if self.own_history_check.GetValue():
            if not (isinstance(name, str) and name.strip()):
                import datetime as _dt
                name = "job-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            out["own_history"] = name
            out["own_history_name"] = name
        else:
            out["own_history"] = False
            if isinstance(name, str) and name.strip():
                out["own_history_name"] = name
        if self._wake_model:
            out["model"] = self._wake_model
        else:
            out.pop("model", None)
        # Migrate off the shapes this dialog no longer emits — it always
        # produces an explicit `times` list now, so a stale single `time` or
        # interval spec left behind would confuse cron_entry_fire_times.
        for _k in ("time", "every_minutes", "active_start", "active_end"):
            out.pop(_k, None)
        # Destinations from the checklist. Outward picks (DM/group) win; else
        # "Desktop only" -> explicit send-nowhere; else omit the key entirely
        # so the entry falls back to the legacy mirror-to-DM behavior.
        checked = [
            self._dest_rows[i]
            for i in range(len(self._dest_rows))
            if self.dest_list.IsChecked(i)
        ]
        outward = [(s, rid, lbl) for (s, rid, lbl) in checked if s != "desktop"]
        if outward:
            out["destinations"] = [
                {"surface": s, "id": rid, "label": lbl}
                for (s, rid, lbl) in outward
            ]
        elif any(s == "desktop" for (s, _r, _l) in checked):
            out["destinations"] = [{"surface": "desktop"}]
        else:
            out.pop("destinations", None)
        return out


