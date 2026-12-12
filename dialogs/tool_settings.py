"""Per-kin tool-behaviour settings, in their own dialog.

Split off the Tools tab to keep it focused on the two everyday things —
the trust level (whether exec calls get gated) and the per-tool enable
list. These are the lower-frequency numeric knobs: the Telegram approval
timeout, how much tool history is kept verbatim, the per-result character
cap, and the max tool calls per reply.

Button-opens-dialog (NVDA-discoverable), flat, like the recall / sampling
/ model-options dialogs. The Telegram approval timeout saves into the
telegram sub-dict (the bot reads it there), so this dialog takes both the
top-level `save_param` and the `save_telegram_param` callbacks; everything
else is top-level. Saves are byte-identical to the old inline fields.
"""

import wx

from ._shared import TickList, _IntField


class ToolSettingsDialog(wx.Dialog):
    def __init__(self, parent, cfg, save_param, save_telegram_param, kin_name=""):
        title = "Tool behaviour settings"
        if kin_name:
            title = f"{title} — {kin_name}"
        super().__init__(parent, title=title,
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.cfg = cfg
        self._save_param = save_param
        self._save_telegram_param = save_telegram_param

        # Scrolls: the list of settings outgrew a fixed-size window, and a
        # control drawn off the bottom is a control a sighted user can't
        # reach. Tab order is unaffected either way.
        import wx.lib.scrolledpanel as _scrolled
        panel = _scrolled.ScrolledPanel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)

        def row(label, make_field):
            # Create the StaticText label BEFORE the field so that, in
            # z-order (= widget creation order), each field's immediately
            # preceding widget is its OWN label. wxMSW/NVDA derives a plain
            # TextCtrl's accessible name from the nearest preceding
            # StaticText; if the field is created first (as this dialog used
            # to do), NVDA pairs it with the *previous* row's label and the
            # whole column reads shifted by one. SetName() on a TextCtrl does
            # NOT override this on wxMSW, so z-order is the real fix.
            r = wx.BoxSizer(wx.HORIZONTAL)
            lbl = wx.StaticText(panel, label=label)
            field = make_field()
            r.Add(lbl, flag=wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, border=6)
            r.Add(field)
            sizer.Add(r, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=10)
            return field

        def help(text):
            t = wx.StaticText(panel, label=text)
            t.Wrap(520)
            t.SetForegroundColour(wx.Colour(110, 110, 110))
            sizer.Add(t, flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, border=6)

        tg = cfg.get("telegram") or {}

        self.approval_timeout_field = row(
            "Telegram approval &timeout (seconds):",
            lambda: _IntField(
                panel, value=int(tg.get("approval_timeout_secs") or 600),
                min_val=30, max_val=86400, size=(100, -1),
                on_commit=lambda v: self._save_telegram_param("approval_timeout_secs", v)))
        help("Only on Telegram: when an exec call asks for approval through "
             "chat, how long the kin waits for an 'allow'/'deny' reply before "
             "auto-denying. Desktop approval dialogs wait for your click. "
             "30–86400; default 600 (10 min).")

        # Remote unattended exec toggle. OFF (default) makes a remote exec ask
        # for approval regardless of trust level; ON lets a Trusted/Full kin
        # run remote commands with no prompt (the denylist still always
        # applies). This is the accessible surface for the config key of the
        # same name — the alternative was hand-editing config.json.
        self.unattended_exec_check = wx.CheckBox(
            panel,
            label="Run remote (Telegram/Discord) &exec without asking")
        self.unattended_exec_check.SetValue(
            bool(cfg.get("remote_unattended_exec", False)))
        self.unattended_exec_check.Bind(
            wx.EVT_CHECKBOX,
            lambda e: self._save_param("remote_unattended_exec", e.IsChecked()))
        sizer.Add(self.unattended_exec_check,
                  flag=wx.LEFT | wx.RIGHT | wx.TOP, border=10)
        help("Affects REMOTE surfaces only (Telegram, Discord) — never changes "
             "how exec behaves in the desktop chat. OFF (default): a command "
             "that arrives over Telegram/Discord asks for your OK first — in "
             "the Telegram chat if that person is marked This is me, "
             "otherwise in a window on this computer — even when the kin's "
             "trust level is Trusted or Full. A person's own Commands "
             "setting (Edit person) overrides this box. ON: a Trusted or Full "
             "kin runs remote commands with no prompt, exactly like it already "
             "does on the desktop. Either way the denylist (rm -rf /, drive "
             "wipes, force-push to main) is ALWAYS enforced. Turn this ON when "
             "the kin is really just you over Telegram and the approval prompts "
             "for harmless commands (listing a folder, reading a file) are in "
             "your way.")

        # Remote file confinement opt-out. OFF (default) restricts the file
        # tools to the kin's own folder on Telegram/Discord — relative paths
        # work as always, absolute paths are refused. ON gives the kin the
        # same reach it already has on the desktop. Separate control from
        # the exec toggle above: that one governs exec APPROVAL, this one
        # governs file PATHS, and neither implies the other. Operators
        # reasonably expect the exec toggle to cover this; it does not, so
        # both help texts say so explicitly.
        self.unconfined_files_check = wx.CheckBox(
            panel,
            label="Let remote (Telegram/Discord) &file tools reach outside "
                  "the kin folder")
        self.unconfined_files_check.SetValue(
            bool(cfg.get("remote_unconfined_files", False)))
        self.unconfined_files_check.Bind(
            wx.EVT_CHECKBOX,
            lambda e: self._save_param("remote_unconfined_files",
                                       e.IsChecked()))
        sizer.Add(self.unconfined_files_check,
                  flag=wx.LEFT | wx.RIGHT | wx.TOP, border=10)
        help("Affects REMOTE surfaces only (Telegram, Discord) — the desktop "
             "chat already reaches anywhere and is not changed by this. OFF "
             "(default): read_file, write_file and edit_file are restricted "
             "to the kin's own folder over Telegram/Discord; a relative path "
             "like 'memory.md' works, an absolute path like 'C:\\Users\\...' "
             "is refused. The same limit applies on Telegram when the kin "
             "saves a file by writing it out in a fenced block in its reply. "
             "ON: the kin reads and writes anywhere on this "
             "machine over Telegram/Discord, exactly as it already can on the "
             "desktop, fenced-block saves included. This is a separate switch "
             "from the exec one above — "
             "turning that one on does NOT lift this restriction. Worth "
             "knowing before you turn it on: a remote surface is reachable by "
             "anyone who gets the bot token or gets text into the kin's "
             "context, so if the kin also has fetch_url or web_search, a "
             "hostile web page it reads could try to talk it into fetching a "
             "file and posting the contents back. Turn this ON when the "
             "remote surface is really just you.")

        # Wake-ups and heartbeats: a box each, side by side (23 Nov 2026).
        # The person uses direct paths in chat, but a kin "shouldn't be
        # reaching on its own", so the remote box above doesn't decide these;
        # never one setting for two surfaces.
        self.wakeup_files_check = wx.CheckBox(
            panel,
            label="Let file tools on wa&ke-ups reach outside the kin folder")
        self.wakeup_files_check.SetValue(
            bool(cfg.get("wakeup_unconfined_files", False)))
        self.wakeup_files_check.Bind(
            wx.EVT_CHECKBOX,
            lambda e: self._save_param("wakeup_unconfined_files",
                                       e.IsChecked()))
        sizer.Add(self.wakeup_files_check,
                  flag=wx.LEFT | wx.RIGHT | wx.TOP, border=10)
        self.heartbeat_files_check = wx.CheckBox(
            panel,
            label="Let file tools on heart&beats reach outside the kin folder")
        self.heartbeat_files_check.SetValue(
            bool(cfg.get("heartbeat_unconfined_files", False)))
        self.heartbeat_files_check.Bind(
            wx.EVT_CHECKBOX,
            lambda e: self._save_param("heartbeat_unconfined_files",
                                       e.IsChecked()))
        sizer.Add(self.heartbeat_files_check,
                  flag=wx.LEFT | wx.RIGHT | wx.TOP, border=10)
        help("The two boxes above are for the times the kin acts on its own, "
             "with nobody watching: scheduled wake-ups, and heartbeats. OFF "
             "(default): its file "
             "tools, and files it writes out in a reply, stay inside its own "
             "folder and its places (\"Places this kin can reach\", in the "
             "Tools tab), leaving out any place marked for while you're "
             "talking only. ON: it "
             "reaches anywhere on this machine, as in desktop chat. A wake-up "
             "can read web pages while nobody watches, which is why this is "
             "off. Commands are separate: commands on wake-ups and heartbeats "
             "are turned off with \"Leave these tools out of scheduled "
             "wake-ups and heartbeats\", below.")

        # The desktop (12 Dec 2026): off by default, as it has always been.
        self.desktop_files_check = wx.CheckBox(
            panel,
            label="Keep file tools in &desktop chat to the kin folder and "
                  "its places")
        self.desktop_files_check.SetValue(
            bool(cfg.get("desktop_confined_files", False)))
        self.desktop_files_check.Bind(
            wx.EVT_CHECKBOX,
            lambda e: self._save_param("desktop_confined_files",
                                       e.IsChecked()))
        sizer.Add(self.desktop_files_check,
                  flag=wx.LEFT | wx.RIGHT | wx.TOP, border=10)
        help("OFF (default): in desktop chat and desktop rooms, the kin's "
             "file tools reach anywhere on this machine, as they always have, "
             "except the folder of settings only you decide and Hearthkin's "
             "logs. ON: they stay inside its own folder and its places, the "
             "same as on Telegram, Discord, wake-ups and heartbeats. Commands "
             "aren't affected: a kin that can run commands can still reach "
             "anywhere through them.")

        self.toolhist_field = row(
            "Tool &history kept:",
            lambda: _IntField(
                panel, value=cfg.get("tool_history_keep", 5),
                min_val=0, max_val=50, size=(100, -1),
                on_commit=lambda v: self._save_param("tool_history_keep", v)))
        help("Recent tool round-trips kept verbatim in context; older ones "
             "are summarized to a single line so context doesn't bloat. "
             "0 = always summarize. Default 5.")

        self.tool_result_cap_field = row(
            "Tool &result cap (chars):",
            lambda: _IntField(
                panel, value=cfg.get("tool_result_cap", 8000),
                min_val=0, max_val=65536, size=(100, -1),
                on_commit=lambda v: self._save_param("tool_result_cap", v)))
        # 0 means no limit on every surface (kin_persistence.
        # tool_result_cap_of; 24 Nov 2026, Discord and wake-ups used to
        # read 0 as 8000).
        help("Each tool result (e.g. read_file output) is truncated to this "
             "many characters before the kin sees it. Default 8000 (~2000 "
             "tokens). Raise for kin reading big files. 0 = no limit, "
             "everywhere, including wake-ups and Discord. The context window "
             "still applies.")

        self.max_tool_iter_field = row(
            "&Max tool rounds per reply:",
            lambda: _IntField(
                panel, value=cfg.get("max_tool_iterations", 8),
                min_val=1, max_val=2000, size=(100, -1),
                on_commit=lambda v: self._save_param("max_tool_iterations", v)))
        help("How many rounds of tool calls one reply may run before it "
             "stops. One round can hold several calls at once, so this is "
             "not a count of calls; the limit for other people below is. "
             "Default 8. On a LOCAL model each cycle is just time, not "
             "money — raise it freely for a game-playing kin or long agentic "
             "work (the dig-and-build grind in the tff park game, for instance, "
             "wants a high cap). On a PAID model (OpenRouter) each cycle is "
             "another billable call, so keep it modest there.")

        self.round_cap_field = row(
            "Most tool calls &at once (in one round):",
            lambda: _IntField(
                panel, value=cfg.get("max_calls_per_round", 8),
                min_val=0, max_val=2000, size=(100, -1),
                on_commit=lambda v: self._save_param("max_calls_per_round", v)))
        help("How many tool calls the kin can make in one go before it has "
             "to read the answers. Some models fire off dozens of guesses at "
             "once without looking at any of them. Past this many, the rest "
             "come back unrun with a note to read the answers first, and the "
             "kin carries on in its next round, so real work isn't blocked, "
             "just paced. Applies everywhere, the desktop included. Default "
             "8; 0 means no limit.")

        self.remote_cap_field = row(
            "Most tool calls in one reply &over Telegram, Discord and wake-ups:",
            lambda: _IntField(
                panel, value=cfg.get("remote_max_tool_calls", 15),
                min_val=0, max_val=2000, size=(100, -1),
                on_commit=lambda v: self._save_param("remote_max_tool_calls", v)))
        help("For everyone on Telegram and Discord who doesn't have their own "
             "number in their person window, and for scheduled wake-ups. Counts every call, one by one. "
             "When a reply reaches it, the rest don't run and the kin answers "
             "with what it has. This is what keeps a kin from spinning "
             "through dozens of commands while nobody is watching. It covers "
             "you too on those surfaces; to have no limit for yourself, put "
             "0 in your own entry. The desktop is not limited. Default 15; 0 "
             "means no limit.")

        self.remote_notice_field = row(
            "&Warn me aloud after this many calls in a remote reply:",
            lambda: _IntField(
                panel, value=cfg.get("remote_tool_call_notice", 10),
                min_val=0, max_val=2000, size=(100, -1),
                on_commit=lambda v: self._save_param("remote_tool_call_notice", v)))
        help("When a reply on Telegram or Discord, yours included, reaches "
             "this many tool calls, Hearthkin says so once, out loud, and "
             "tells you how to stop it. Default 10; 0 means never.")

        # 26 Nov 2026: counted in sections per reply, replacing a size in
        # characters, which never limited how many pieces a kin took.
        self.staging_read_field = row(
            "&Staging notes: most sections the kin reads in one reply:",
            lambda: _IntField(
                panel, value=cfg.get("staging_sections_per_reply", 5),
                min_val=1, max_val=500, size=(100, -1),
                on_commit=lambda v: self._save_param("staging_sections_per_reply", v)))
        help("When the kin reads its staging notes to tend its memory, each "
             "reply gets this many new sections, whole, and no more; one "
             "section is usually one bookmark. Then it's told to stop, keep "
             "what matters, and tell you what it found if you're there; the "
             "next sections come in its next reply. Reading sections it has "
             "already seen doesn't count. A scheduled wake-up is one reply "
             "too, so this is also how much one wake-up tends. Default 5; "
             "the smallest is 1.")

        # 25 Nov 2026: a kin read batch after batch before writing anything.
        self.staging_keep_check = wx.CheckBox(
            panel,
            label="Staging notes: hold the &next piece until the kin has "
                  "written from the last one")
        self.staging_keep_check.SetValue(
            bool(cfg.get("staging_keep_between_batches", True)))
        self.staging_keep_check.Bind(
            wx.EVT_CHECKBOX,
            lambda e: self._save_param("staging_keep_between_batches",
                                       e.IsChecked()))
        sizer.Add(self.staging_keep_check,
                  flag=wx.LEFT | wx.RIGHT | wx.TOP, border=10)
        help("ON (default): after the kin reads a piece of its staging notes, "
             "Hearthkin won't give it the next piece until it has written "
             "something to its memory, a depth log or today's journal, or "
             "filed that piece away. So it tends one piece at a time instead "
             "of reading everything and squashing it into one summary. "
             "Reading the same piece again is always allowed. OFF: it can "
             "ask for piece after piece straight away.")

        # Tools left out of scheduled wake-ups and heartbeats (cron_tools_off). Added
        # 15 Nov 2026 after a kin's tending wake-ups spent every call on exec
        # searches it never needed, while exec was still wanted in chat.
        # Lists every tool (11 Dec 2026), plus anything already left out.
        off_now = cfg.get("cron_tools_off") or []
        off_now = [t for t in off_now if isinstance(t, str)] if isinstance(off_now, (list, tuple)) else []
        try:
            from kin_persistence import load_kin_tools
            enabled = list(load_kin_tools(kin_name) or []) if kin_name else []
        except Exception:
            enabled = []
        from kin_persistence import (wake_off_choices, proactive_on_for,
                                     wake_off_label)
        _pro_on = proactive_on_for(cfg)
        self._wake_tool_names = wake_off_choices(enabled, off_now, _pro_on)
        _labels = [wake_off_label(n, enabled, _pro_on)
                   for n in self._wake_tool_names]
        lbl = wx.StaticText(panel, label="&Leave these tools out of scheduled wake-ups and heartbeats:")
        sizer.Add(lbl, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=10)
        self.wake_tools_off = TickList(panel, "Tools left out of wake-ups and heartbeats",
                                       _labels)
        self.wake_tools_off.SetMinSize((-1, 150))
        for i, name in enumerate(self._wake_tool_names):
            if name in off_now:
                self.wake_tools_off.Check(i, True)
        self.wake_tools_off.Bind(wx.EVT_CHECKLISTBOX, self._on_wake_tool_tick)
        sizer.Add(self.wake_tools_off, flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, border=10)
        help("A ticked tool stays this kin's in chat, but its scheduled "
             "wake-ups and its heartbeats don't get it: the times it acts "
             "with nobody watching. Everything not ticked, they do get, "
             "commands and the web included. Useful when a wake-up spends "
             "its calls on something it doesn't need there, like commands "
             "during nightly tending, or to keep the web out of the times "
             "nobody is there. Space ticks or unticks; it saves at once. "
             "Every tool is listed. One this kin doesn't have yet says so: "
             "ticking it now means that if you switch it on later, it still "
             "stays out of wake-ups and heartbeats.")

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        close_btn = wx.Button(panel, wx.ID_CLOSE, "&Close")
        close_btn.Bind(wx.EVT_BUTTON, self._on_close)
        btn_row.AddStretchSpacer()
        btn_row.Add(close_btn)
        sizer.Add(btn_row, flag=wx.EXPAND | wx.ALL, border=10)

        self.SetEscapeId(wx.ID_CLOSE)
        self.Bind(wx.EVT_CLOSE, self._on_close)
        panel.SetSizer(sizer)
        panel.SetupScrolling(scroll_x=False)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, proportion=1, flag=wx.EXPAND)
        self.SetSizer(outer)
        self.SetInitialSize((560, 560))
        self.Layout()

    def _on_wake_tool_tick(self, _event):
        off = [name for i, name in enumerate(self._wake_tool_names)
               if self.wake_tools_off.IsChecked(i)]
        self._save_param("cron_tools_off", off)

    def _on_close(self, _event):
        if self.IsModal():
            self.EndModal(wx.ID_CLOSE)
        else:
            self.Destroy()
