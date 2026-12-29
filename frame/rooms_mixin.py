"""RoomsMixin — extracted from hearthkin.pyw (2026-07 modularisation).

One cohesive slice of the Hearthkin frame's behavior. Mixed into the
Hearthkin(wx.Frame) class in hearthkin.pyw; every method here runs with
the frame as `self`. Moved verbatim — no logic changed.
"""
import tool_list
from frame_shared import (
    load_app_prompt,
    APP_NAME, CONFIG_FILE, DEFAULT_ROOM_CONFIG, ROOMS_DIR, RoomEditDialog,
    _extract_chunk_content, _extract_chunk_thinking, _num_ctx_of, append_failure_log,
    atomic_write_json, build_system_prompt, clean_kin_reply, create_room, datetime,
    delete_room, extract_inline_thinking, format_ts_prefix, kin_tools, list_agents,
    list_rooms, llm_backend, load_agent_config, load_kin_tools, load_memory,
    load_memory_for_prompt,
    load_room_config, load_room_conversation, load_soul, logging, now_iso, ollama,
    resolve_kin_ollama_host, save_room_config, save_room_conversation,
    strip_model_annotation, threading, time, wx,
)


class RoomsMixin:

    # --- Rooms --- #

    def _refresh_rooms_state(self):
        """Enable/disable the Edit Room button based on whether any rooms exist."""
        if hasattr(self, "edit_room_btn"):
            self.edit_room_btn.Enable(bool(list_rooms()))

    def _load_room(self, name):
        # The Activity line's "recalled N memories" belongs to the last room.
        self._room_recall_used = None
        # If we're leaving a single-kin chat, fire the kin's on-close
        # distillation trigger so a kin → room transition doesn't
        # silently skip distillation the way kin → kin doesn't
        # (audit H14).
        if self.current_agent and self.current_room is None:
            self._maybe_distill_on_close(self.current_agent)
        self._exit_room_mode()
        self._loading_agent = True
        try:
            self.current_room = name
            self.room_cfg = load_room_config(name)
            self.room_conversation = load_room_conversation(name)

            # Filter members down to ones that still exist on disk
            existing = set(list_agents())
            valid = [m for m in self.room_cfg.get("members", []) if m in existing]
            missing = [m for m in self.room_cfg.get("members", []) if m not in existing]

            self._room_round_count = 0
            self._room_round_index = 0
            self._room_round_order = list(valid)
            self._room_auto_count = 0
            self._room_auto_mode = False
            self._room_paused = True
            self._room_active = False
            self._room_last_user_input = time.monotonic()

            self.auto_check.Show()
            self.auto_check.SetValue(False)
            self.round_label.Show()
            self._rounds_label.Show()
            # Kick the Load-older button so it drops the stale kin-mode label
            # ("Load older messages (606 older)") on entry — the refresh
            # function already knows to hide it when current_room is set, it
            # just wasn't being called from this path.
            self._refresh_load_older_button()
            self.continue_btn.Show()
            self._refresh_continue_button()
            # Regenerate in a room redoes the last kin's turn (12 Nov 2026;
            # _regen_room_turn). It used to be switched off here.
            self.regen_btn.Enable(True)

            # Visually clear and re-render existing transcript
            self.chat_display.Clear()
            self._render_room_conversation()

            members_str = ", ".join(valid) if valid else "(no valid members)"
            warn = f" — missing: {', '.join(missing)}" if missing else ""
            self._set_status(f"Loaded room: {name} [{members_str}]{warn}")
            self._update_round_label()

            shared_note = self._shared_ollama_note()
            if shared_note:
                self._append_block_plain(shared_note)

            # Mode radio + selectors: switch to room mode
            if hasattr(self, "mode_kin_radio"):
                self._mode_set_kin(False)
                self._apply_mode_visibility()
            if hasattr(self, "room_choice"):
                self._refresh_room_list(select=name)
            # Room mode is text-only for v1 — hide the Talk button.
            self._refresh_talk_button_visibility()
            # Image attachments aren't supported in rooms yet (the
            # @-mention routing design is a follow-up). Hide the
            # attach UI entirely so it doesn't sit in tab order.
            self._refresh_attach_button_state()

            # Force a layout pass so the new buttons show
            self.continue_btn.GetParent().Layout()

            self.config["last_target_kind"] = "room"
            self.config["last_room"] = name
            atomic_write_json(CONFIG_FILE, self.config)
            self.SetTitle(f"{APP_NAME} — Room: {name}")
            # Refresh the inline token label and Usage tab now that state
            # has flipped to room mode. _load_agent already does this for
            # kin loads; without it here, the Usage tab keeps showing the
            # previously active kin until the next keystroke.
            self._update_token_display()
        finally:
            self._loading_agent = False

    def _exit_room_mode(self):
        """Persist conversation, cancel any in-flight stream, hide room UI."""
        if self.current_room is None:
            return
        # Cancel any in-flight stream (mark generation stale)
        self._stream_id += 1
        self._streaming = False
        self._room_active = False
        self._room_auto_mode = False
        if self._auto_timer is not None:
            try:
                self._auto_timer.Stop()
            except Exception:
                pass
        try:
            save_room_conversation(self.current_room, self.room_conversation)
        except Exception as e:
            append_failure_log(
                "save_failures.log",
                self.current_room or "?",
                "save_room_conversation (exit room)",
                e,
            )
        self.current_room = None
        self.room_cfg = {}
        self.room_conversation = []
        self._room_round_order = []
        self.auto_check.Hide()
        self.round_label.Hide()
        self._rounds_label.Hide()
        self.continue_btn.Hide()
        self.round_label.SetValue("")
        # And on exit — refresh so the button reflects whatever kin the frame
        # is returning to, rather than staying hidden from the room state.
        self._refresh_load_older_button()
        self.regen_btn.Enable(True)
        self.send_btn.Enable(True)
        self.stop_btn.Disable()
        try:
            self.continue_btn.GetParent().Layout()
        except Exception:
            pass

    def _shared_ollama_note(self):
        """The heads-up shown when a room is loaded, or "" when it doesn't
        apply.

        It applies only when two or more of the room's kin use DIFFERENT
        models on the SAME Ollama machine: then that machine may have to load
        one model before each of those kin's turns. Kin on an online provider,
        or on different Ollama machines, never wait on each other, so they
        never trigger it. Hearthkin knows each kin's model and Ollama machine
        (its settings); it does not know whether the machine can hold both
        models at once, so the note says "if".

        Until 24 Nov 2026 this fired whenever models differed and said
        "Ollama swaps the next kin's model weights into GPU memory" as fact,
        even for kin on another machine or an online provider."""
        by_host = {}
        for kin in self._room_round_order:
            cfg = load_agent_config(kin) or {}
            model = strip_model_annotation(cfg.get("model", ""))
            if not model or llm_backend.is_hosted_model(model):
                continue
            host = (resolve_kin_ollama_host(cfg.get("ollama_host_name", ""))
                    or llm_backend._resolve_ollama_host())
            label = cfg.get("ollama_host_name") or (
                "this computer" if "localhost" in host or "127.0.0.1" in host
                else host)
            by_host.setdefault(host, (label, {}))[1].setdefault(
                model, []).append(kin)
        lines = []
        for host, (label, models) in by_host.items():
            if len(models) < 2:
                continue
            who = "; ".join(f"{', '.join(kins)} on {m}"
                            for m, kins in sorted(models.items()))
            lines.append(
                f"Heads-up: these kin use different models on the same Ollama "
                f"({label}): {who}. If that machine can't hold those models "
                f"at once, Ollama loads each one before its kin's turn, so "
                f"those turns start more slowly.")
        return "\n".join(lines)

    def _room_shows(self, what):
        """This room's "Show tool calls" / "Show what reply blocks did"
        (23 Nov 2026), `what` "tool_calls" or "block_actions": the room's
        own config, show_<what>; on unless switched off."""
        try:
            from kin_persistence import load_room_config
            cfg = load_room_config(self.current_room) if self.current_room else {}
            return bool((cfg or {}).get("show_" + what, True))
        except Exception:
            return True

    def _render_room_conversation(self, keep_notes=False):
        """Show the room's messages (chat_items.build), the same list and the
        same rules as the main window. Hearthkin's notes to a kin and other
        bookkeeping aren't messages, so they aren't in it."""
        import chat_items
        self.chat_display.show(chat_items.build(
            self.room_conversation, room=True,
            own_name=(self.config.get("user_name", "") or "").strip(),
            show_tools=self._room_shows("tool_calls"),
            show_used=self._room_shows("tool_summary"),
            show_recalled=self._room_shows("recall_summary")),
            keep_notes=keep_notes)

    def _update_round_label(self):
        if self.current_room is None:
            self.round_label.SetValue("")
            return
        cap = self.room_cfg.get("max_auto_rounds", 10)
        auto = self._room_auto_count
        total = self._room_round_count
        if self._room_auto_mode:
            self.round_label.SetValue(
                f"Round {total} (auto: {auto}/{cap})" if cap else
                f"Round {total} (auto: {auto})")
        else:
            self.round_label.SetValue(f"Round {total}")

    def _append_block_plain(self, text):
        self.chat_display.note(text)

    def _normalize_member_names(self, raw_names, kin):
        """Match user-entered names against kin list, case-insensitively.
        Returns (canonical_in_order, unrecognized)."""
        kin_by_lower = {k.lower(): k for k in kin}
        canonical = []
        unrecognized = []
        for raw in raw_names:
            hit = kin_by_lower.get(raw.strip().lower())
            if hit is not None:
                if hit not in canonical:
                    canonical.append(hit)
            else:
                if raw.strip():
                    unrecognized.append(raw)
        return canonical, unrecognized

    def _on_new_room(self, event):
        kin = list_agents()
        if not kin:
            wx.MessageBox("Create at least one kin first.", "No kin", wx.OK | wx.ICON_INFORMATION)
            return
        dlg = RoomEditDialog(self, title="New room", available_kin=kin)
        if dlg.ShowModal() == wx.ID_OK:
            res = dlg.get_result()
            name = res["name"]
            normalized, unknown = self._normalize_member_names(res["members"], kin)
            if not name:
                wx.MessageBox("Room name cannot be empty.", "Error", wx.OK | wx.ICON_WARNING)
            elif (ROOMS_DIR / name).exists():
                wx.MessageBox(f"A room named '{name}' already exists.", "Error", wx.OK | wx.ICON_WARNING)
            elif not normalized:
                # Members are ticked in a list, and the button is "Check
                # all" (accuracy audit, 24 Nov 2026: "You typed", "Insert all").
                wx.MessageBox(
                    "No kin are ticked as members.\n\n"
                    "Tick at least one, or use Check all.",
                    "No members",
                    wx.OK | wx.ICON_WARNING,
                )
            else:
                if unknown:
                    wx.MessageBox(
                        f"These weren't recognized and will be ignored: {', '.join(unknown)}",
                        "Heads up",
                        wx.OK | wx.ICON_INFORMATION,
                    )
                cfg = dict(DEFAULT_ROOM_CONFIG)
                cfg["members"] = normalized
                cfg["context_note"] = res["context_note"]
                cfg["max_auto_rounds"] = res["max_auto_rounds"]
                cfg["auto_inactivity_min"] = res["auto_inactivity_min"]
                cfg["per_turn_token_cap"] = res["per_turn_token_cap"]
                cfg["distill_to_memory"] = res["distill_to_memory"]
                cfg["show_tool_calls"] = bool(res.get("show_tool_calls", True))
                cfg["show_block_actions"] = bool(res.get("show_block_actions", True))
                cfg["show_tool_summary"] = bool(res.get("show_tool_summary", True))
                cfg["show_recall_summary"] = bool(res.get("show_recall_summary", True))
                # The two sharing boxes, as editing a room saves them: a new
                # room used to drop both, so they were off until the room
                # was edited again (found 22 Nov 2026, fixed 14 Dec).
                cfg["private_sees"] = bool(res.get("private_sees"))
                cfg["sees_private"] = bool(res.get("sees_private"))
                if create_room(name, cfg["members"]):
                    save_room_config(name, cfg)
                    self._room_write_sharing(name, cfg["members"],
                                             cfg["private_sees"],
                                             cfg["sees_private"])
                    self._refresh_room_list(select=name)
                    self._refresh_rooms_state()
                    self._load_room(name)
        dlg.Destroy()

    def _pick_room(self, action_label):
        """Return a room name to act on. Uses current_room if set; otherwise prompts."""
        if self.current_room:
            return self.current_room
        rooms = list_rooms()
        if not rooms:
            wx.MessageBox("No rooms exist yet. Use Room → New room to create one.",
                          "No rooms", wx.OK | wx.ICON_INFORMATION)
            return None
        choice = wx.SingleChoiceDialog(self, f"Pick a room to {action_label}:",
                                       f"{action_label.title()} room", rooms)
        result = None
        if choice.ShowModal() == wx.ID_OK:
            result = choice.GetStringSelection()
        choice.Destroy()
        return result

    def _on_edit_room(self, event):
        target = self._pick_room("edit")
        if not target:
            return
        cfg = load_room_config(target)
        kin = list_agents()
        dlg = RoomEditDialog(
            self,
            # Parallel to the kin dialog's "{kin_name}'s settings" — NVDA
            # reads the title on open, and it should say the same kind of
            # thing the kin's does. New-room creation passes its own title.
            title=f"{target}'s settings",
            initial_name=target,
            initial_cfg=cfg,
            available_kin=kin,
            name_locked=True,
        )
        if dlg.ShowModal() == wx.ID_OK:
            res = dlg.get_result()
            normalized, unknown = self._normalize_member_names(res["members"], kin)
            if not normalized:
                wx.MessageBox(
                    "A room needs at least one member.\n\n"
                    "Tick at least one, or use Check all.",
                    "No members",
                    wx.OK | wx.ICON_WARNING,
                )
            else:
                new_cfg = dict(cfg)
                new_cfg["members"] = normalized
                new_cfg["context_note"] = res["context_note"]
                new_cfg["max_auto_rounds"] = res["max_auto_rounds"]
                new_cfg["auto_inactivity_min"] = res["auto_inactivity_min"]
                new_cfg["per_turn_token_cap"] = res["per_turn_token_cap"]
                new_cfg["distill_to_memory"] = res["distill_to_memory"]
                new_cfg["private_sees"] = bool(res.get("private_sees"))
                new_cfg["sees_private"] = bool(res.get("sees_private"))
                new_cfg["show_tool_calls"] = bool(res.get("show_tool_calls", True))
                new_cfg["show_block_actions"] = bool(res.get("show_block_actions", True))
                new_cfg["show_tool_summary"] = bool(res.get("show_tool_summary", True))
                new_cfg["show_recall_summary"] = bool(res.get("show_recall_summary", True))
                save_room_config(target, new_cfg)
                self._room_write_sharing(target, normalized,
                                         new_cfg["private_sees"],
                                         new_cfg["sees_private"])
                if unknown:
                    wx.MessageBox(
                        f"Ignored unrecognized names: {', '.join(unknown)}",
                        "Heads up",
                        wx.OK | wx.ICON_INFORMATION,
                    )
                if self.current_room == target:
                    self._load_room(target)  # rebuilds with new config
                else:
                    self._set_status(f"Edited room: {target}")
        dlg.Destroy()

    def _on_delete_room(self, event):
        target = self._pick_room("delete")
        if not target:
            return
        dlg = wx.MessageDialog(
            self,
            f"Delete room '{target}'? Its conversation history will be removed. The kin themselves are not affected.",
            "Delete room",
            wx.YES_NO | wx.CANCEL | wx.NO_DEFAULT | wx.ICON_WARNING,
        )
        if dlg.ShowModal() == wx.ID_YES:
            if self.current_room == target:
                self._exit_room_mode()
            delete_room(target)
            self._refresh_room_list()
            self._refresh_rooms_state()
            self._set_status(f"Deleted room: {target}")
            if self.current_room is None:
                agents = list_agents()
                if agents:
                    self._load_agent(agents[0])
        dlg.Destroy()

    def _on_continue(self, event):
        if not self.current_room or self._room_active or not self._room_paused:
            return
        if not self._room_round_order:
            self._set_status("Room has no valid members.")
            return
        self._room_paused = False
        self._room_round_index = 0
        rotation = self._room_round_count % max(1, len(self._room_round_order))
        members = self._room_round_order
        # 2-kin rotation lockout. With N=2 members and rotation-by-1
        # each round, the last speaker of round N is always the first
        # speaker of round N+1 — a mathematical property of rotating
        # a 2-element list. Result: every round boundary produces a
        # consecutive same-speaker pair, which is BOTH visually weird
        # AND maximizes impersonation gravity when the two kin share
        # a model (as a kin and a clone of it do). Forcing rotation=0 for
        # the 2-kin case means the order is always [A, B] each round,
        # giving an alternating A B A B A B sequence across boundaries
        # at the cost of A always going first. For 2 kin specifically,
        # consistent-first-speaker is a smaller cost than every-other-
        # turn being the same speaker. 3+ kin rooms work fine with
        # rotation, so we only special-case the 2-kin shape.
        if len(members) == 2:
            rotation = 0
        self._room_active_order = members[rotation:] + members[:rotation]
        self.continue_btn.Enable(False)
        self._run_next_kin_in_round()

    # The same button, and the same Alt+N, in both states. In an empty room it
    # used to sit disabled ("nothing to continue until a round happens"), so
    # the only way to let the kin open a room was ticking auto-continue, which
    # started a round as a side effect. Letting them begin is now a thing the
    # room offers on purpose.
    LET_THEM_BEGIN_LABEL = "Let them begi&n"
    CONTINUE_LABEL = "Co&ntinue round"

    def _continue_button_state(self):
        """(label, enabled) for the Continue button, from the room's state."""
        empty = not any(m.get("role") in ("user", "assistant")
                        for m in self.room_conversation)
        idle = (self._room_paused and not self._room_active
                and bool(self._room_round_order))
        if empty:
            return self.LET_THEM_BEGIN_LABEL, idle
        return self.CONTINUE_LABEL, idle and self._room_round_count > 0

    def _refresh_continue_button(self):
        if self.current_room is None:
            return
        label, enabled = self._continue_button_state()
        if self.continue_btn.GetLabel() != label:
            self.continue_btn.SetLabel(label)
            try:
                self.continue_btn.GetParent().Layout()
            except Exception:
                pass
        self.continue_btn.Enable(enabled)

    def _on_auto_toggle(self, event):
        if self.current_room is None:
            return
        self._room_auto_mode = self.auto_check.GetValue()
        if self._room_auto_mode:
            self._room_auto_count = 0
            self._room_last_user_input = time.monotonic()
            # Start an inactivity timer (fires every 30s, checks idle threshold)
            if self._auto_timer is None:
                self._auto_timer = wx.Timer(self)
                self.Bind(wx.EVT_TIMER, self._on_auto_tick, self._auto_timer)
            self._auto_timer.Start(30000)
            # If we're already paused, kick off the next round
            if self._room_paused and not self._room_active:
                self._on_continue(None)
        else:
            if self._auto_timer is not None:
                self._auto_timer.Stop()
        self._update_round_label()

    def _room_idle_too_long(self):
        """Minutes without a word from the person that pause this room's own
        rounds, once that long has gone by; else 0. Set to 0, never: the box
        used to turn a typed 0 into 1, the shortest wait there was, where 0
        means no limit everywhere else (22 Dec 2026)."""
        try:
            idle = int(self.room_cfg.get("auto_inactivity_min", 15))
        except (TypeError, ValueError):
            idle = 15
        if idle <= 0:
            return 0
        gone = (time.monotonic() - self._room_last_user_input) / 60.0
        return idle if gone >= idle else 0

    def _on_auto_tick(self, event):
        if self.current_room is None or not self._room_auto_mode:
            return
        idle_min = self._room_idle_too_long()
        if idle_min:
            self._room_auto_mode = False
            self.auto_check.SetValue(False)
            self._auto_timer.Stop()
            self._set_status(
                f"Auto mode paused — {idle_min} min of inactivity. Hit Continue to resume."
            )
            self._update_round_label()

    def _send_to_room(self, user_text):
        # A picture picked with Attach image (12 Nov 2026; rooms had none).
        # Saved into every member's attachments folder under the same name
        # (the name is the picture's own fingerprint), so each kin finds it
        # where its own pictures live. Each kin whose model can see is sent
        # it; the others are told one was shared (_room_fit_images).
        refs = []
        src = getattr(self, "_pending_attachment", None)
        if src is not None:
            try:
                from kin_persistence import save_attachment
                for member in (self._room_round_order or []):
                    refs = [save_attachment(member, src)]
            except ValueError as e:
                self.input_box.SetValue(user_text)
                wx.MessageBox(f"Couldn't attach that image: {e}",
                              "Attach image", wx.OK | wx.ICON_WARNING)
                return
            self._pending_attachment = None
            self._pending_attachment_rel = None
            try:
                self.attached_label.SetValue("")
                self.attached_label.Hide()
                self.clear_attach_btn.Hide()
            except Exception:
                pass
        # Append user message to room transcript
        ts = now_iso()
        row = {"role": "user", "content": user_text, "ts": ts,
               "speaker": "You"}
        if refs:
            row["attachments"] = refs
        # Who's fronting, as on every surface (fronting.py): a room is one
        # conversation of its own.
        import fronting
        fronting.stamp(row, self.current_room, "room")
        # Writing in a room is speaking to every kin in it, for a heartbeat
        # that waits until the person has been quiet (heartbeat_clock.py).
        try:
            import heartbeat_clock
            for _m in (getattr(self, "room_cfg", None) or {}).get("members", []) or []:
                _name = _m.get("name") if isinstance(_m, dict) else _m
                if _name:
                    heartbeat_clock.note_person_spoke(_name)
        except Exception:
            pass
        self.room_conversation.append(row)
        self._room_share_out(row)
        try:
            save_room_conversation(self.current_room, self.room_conversation)
        except Exception as e:
            # Had no error handling at all. If the save failed the user
            # would see their message in the UI but never reach disk —
            # and there'd be nothing in the failure log to explain it.
            append_failure_log(
                "save_failures.log",
                self.current_room or "?",
                "save_room_conversation (user input)",
                e,
            )
        self._append_block("You", user_text + (
            "\n[image attached]" if refs else ""), datetime.datetime.now())
        self._sync_message_list()

        # User typing breaks the auto-round chain (counter resets)
        self._room_auto_count = 0
        self._room_last_user_input = time.monotonic()

        if not self._room_round_order:
            self._set_status("Room has no valid members.")
            return

        # Start a new round, rotated by total round count
        self._room_paused = False
        self._room_round_index = 0
        rotation = self._room_round_count % max(1, len(self._room_round_order))
        members = self._room_round_order
        # 2-kin rotation lockout — same fix _on_continue carries (see
        # the long comment there): rotating a 2-element list guarantees
        # a consecutive same-speaker pair at every round boundary, max
        # impersonation gravity for same-model pairs (audit L-B18).
        if len(members) == 2:
            rotation = 0
        self._room_active_order = members[rotation:] + members[:rotation]
        self._run_next_kin_in_round()

    def _run_next_kin_in_round(self):
        if self._room_round_index >= len(self._room_active_order):
            self._finish_round()
            return
        kin_name = self._room_active_order[self._room_round_index]
        if self._room_turn_waits_for_compaction(kin_name):
            return
        self._stream_one_kin_in_room(kin_name)

    def _room_turn_waits_for_compaction(self, kin_name):
        """True when this kin is compacting its history in this room right
        now, and its turn has been put off a second to check again.

        19 Dec 2026: anywhere a kin compacts for itself, a turn taken
        mid-compaction was built from the history as it stood a moment
        before, still full, and went out at nearly the whole window. The
        room keeps its history in this window, so its turn can't simply wait
        on a thread: it's put off and tried again each second, the line
        said once, and the turn goes ahead (reading the room fresh, its
        compaction row included) as soon as the compaction is done. Never
        longer than hearthkin_cron.live_compaction_wait_secs()."""
        import time
        import hearthkin_cron
        room = self.current_room
        if not room or not hearthkin_cron.live_compaction_running(
                f"{kin_name}|room:{room}"):
            self._room_turn_held_since = None
            return False
        held = getattr(self, "_room_turn_held_since", None)
        if not held:
            self._room_turn_held_since = held = time.monotonic()
            try:
                self._compact_say(hearthkin_cron.compaction_wait_line(kin_name))
            except Exception:
                pass
        if time.monotonic() - held >= hearthkin_cron.live_compaction_wait_secs():
            self._room_turn_held_since = None
            return False
        wx.CallLater(1000, self._run_next_kin_in_round)
        return True

    # -- sharing a room with each kin's own conversation (21 Nov 2026) ----
    # The same two switches as a Telegram group or Discord channel, read by
    # the one rule (chat_helpers.visible_rows / sharing_settings). They're
    # set in the room's settings and written into each member's config.

    def _room_write_sharing(self, room, members, private_sees, sees_private):
        """Put a room's two switches into every kin's config: on for its
        members as set, gone for anyone who isn't a member."""
        from kin_persistence import save_agent_config
        for kin in list_agents():
            try:
                cfg = load_agent_config(kin) or {}
                rm = dict(cfg.get("rooms") or {})
                changed = False
                for key, val in (("private_sees", private_sees),
                                 ("sees_private", sees_private)):
                    d = dict(rm.get(key) or {})
                    want = bool(val) and kin in members
                    if want and not d.get(room):
                        d[room] = True
                        changed = True
                    elif not want and room in d:
                        d.pop(room, None)
                        changed = True
                    rm[key] = d
                if changed:
                    cfg["rooms"] = rm
                    save_agent_config(kin, cfg)
                    if kin == self.current_agent:
                        self.agent_cfg = cfg
            except Exception as e:
                append_failure_log("save_failures.log", kin,
                                   "room sharing switches", e)

    def _room_share_out(self, row):
        """A room message also goes into each member's own conversation,
        when the room's "private chats include this room" is on: marked with
        the room as its place, so the kin reads it as said there. The
        person's words as theirs, a kin's own reply as its own, another
        kin's as that kin's."""
        room = self.current_room
        if not room or not isinstance(row, dict) or row.get("compact"):
            return
        if row.get("role") not in ("user", "assistant") or row.get(
                "tool_calls"):
            return
        speaker = str(row.get("speaker") or "")
        from kin_persistence import append_agent_conversation_turn
        for kin in [m for m in self.room_cfg.get("members", [])
                    if m in set(list_agents())]:
            try:
                kcfg = load_agent_config(kin) or {}
                if not ((kcfg.get("rooms") or {}).get("private_sees")
                        or {}).get(room):
                    continue
                out = {"content": row.get("content", ""),
                       "ts": row.get("ts") or now_iso(),
                       "source": f"room:{room}"}
                if row.get("role") == "user":
                    out["role"] = "user"
                    out["sender_name"] = ((self.config or {}).get(
                        "user_name", "") or "").strip()
                    if row.get("fronting"):
                        out["fronting"] = row["fronting"]
                elif speaker == kin:
                    out["role"] = "assistant"
                else:
                    out["role"] = "user"
                    out["sender_name"] = speaker
                append_agent_conversation_turn(kin, out)
                # The open kin's conversation is held in memory too; keep
                # it the same, or its next save would drop this row.
                if kin == self.current_agent and isinstance(
                        getattr(self, "conversation", None), list):
                    self.conversation.append(out)
            except Exception as e:
                append_failure_log("save_failures.log", kin,
                                   "room message into own conversation", e)

    def _room_private_rows(self, kin_name):
        """The kin's own private side, for a room switched to "this room
        gets each kin's private chats": its private messages, marked as said
        there, its own replies as its own (speaker), never this room's own
        copies."""
        room = self.current_room
        try:
            from chat_helpers import visible_rows
            from kin_persistence import load_agent_conversation
            kcfg = load_agent_config(kin_name) or {}
            if not ((kcfg.get("rooms") or {}).get("sees_private")
                    or {}).get(room):
                return []
            rows = visible_rows(load_agent_conversation(kin_name) or [],
                                f"room:{room}", kcfg)
        except Exception:
            return []
        out = []
        for r in rows:
            if not isinstance(r, dict) or r.get("compact") or r.get(
                    "tool_calls") or str(r.get("source") or "") == f"room:{room}":
                continue
            if r.get("role") == "user":
                out.append(dict(r))
            elif r.get("role") == "assistant" and r.get("content"):
                out.append(dict(r, speaker=kin_name))
        return out

    # -- compacting a room, one kin at a time (21 Nov 2026) --------------
    # Agreed 20 Nov: a room kept apart gets a compaction point per kin, each
    # with that kin's own note and its own "keep" setting. Each kin writes
    # its note from the room as it sees it; you read each one, as on the
    # desktop, and can retry or skip it.

    def _room_compact_start(self):
        existing = set(list_agents())
        members = [m for m in self.room_cfg.get("members", [])
                   if m in existing]
        if not members or not self.room_conversation:
            self._compact_say("There's nothing in this room to compact yet.")
            return
        self._room_compact_queue = list(members)
        self._room_compact_done = []
        self._room_compact_next()

    def _room_compact_messages(self, kin):
        """What a kin is sent when asked for its note for this room."""
        from frame_shared import build_system_prompt, load_soul
        from kin_persistence import (compact_request_text,
                                     load_memory_for_prompt)
        return ([{"role": "system", "content": build_system_prompt(
            load_soul(kin) or "", load_memory_for_prompt(kin) or "",
            enabled_tools=[], kin_name=kin)}]
            + [m for m in self._room_history_for(kin)
               if m.get("role") in ("system", "user", "assistant")
               and not m.get("tool_calls")]
            + [{"role": "user", "content": compact_request_text(
                kin, self._compact_user_name())}])

    def _room_compact_next(self):
        queue = getattr(self, "_room_compact_queue", None) or []
        if not queue:
            done = getattr(self, "_room_compact_done", [])
            self._compact_busy = False
            self._compact_say(
                ("Compacted the room for " + ", ".join(done)
                 + ". Nothing was deleted.") if done
                else "Not compacted. Nothing was changed.")
            return
        kin = queue[0]
        import threading
        from frame_shared import (_num_ctx_of, extract_inline_thinking,
                                  llm_backend, resolve_kin_ollama_host)
        from chat_helpers import compact_options
        cfg = dict(load_agent_config(kin) or {})
        try:
            messages = self._room_compact_messages(kin)
        except Exception as e:
            self._room_compact_queue = queue[1:]
            self._compact_say(f"Couldn't ask {kin} for a note: {e}.")
            wx.CallAfter(self._room_compact_next)
            return
        self._compact_busy = True
        room = self.current_room
        self._compact_say(f"Asking {kin} to write its note for this room.")

        def worker():
            note, err = "", None
            try:
                note = self._room_note_blocking(kin, cfg, messages)
            except Exception as e:
                err = str(e)
            wx.CallAfter(self._room_compact_show, room, kin, note, err)

        threading.Thread(target=worker, daemon=True).start()

    def _room_note_blocking(self, kin, cfg, messages):
        """BLOCKING: ask `kin` for its compaction note from `messages`."""
        from frame_shared import (_num_ctx_of, extract_inline_thinking,
                                  llm_backend, resolve_kin_ollama_host)
        from chat_helpers import compact_options
        result = llm_backend.chat(
            strip_model_annotation(str(cfg.get("model", "") or "")),
            messages,
            options=compact_options({
                "temperature": cfg.get("temperature", 0.8),
                "top_p": cfg.get("top_p", 0.9),
                "num_ctx": _num_ctx_of(cfg)}, cfg),
            stream=False, cache=bool(cfg.get("cache", True)),
            cache_ttl=str(cfg.get("cache_ttl", "auto")),
            max_context_tokens=max(512, _num_ctx_of(cfg) - 2000),
            kin_name=kin, surface="compact",
            ollama_host=resolve_kin_ollama_host(
                cfg.get("ollama_host_name", "")))
        note, _ = extract_inline_thinking(
            getattr(result, "content", "") or "",
            getattr(result, "thinking", "") or "")
        return (note or "").strip()

    def _room_maybe_kin_led(self, kin):
        """After a kin's turn in a room: once its history here is past its
        mark, with kin-led compaction switched on, it writes its note and
        compacts its own history in this room, in the background (1 Dec
        2026). Note only, like a chat kept separate (see
        hearthkin_cron.start_kin_led_compaction_of). The marker goes in on
        this window's own thread, as the person's room compaction does."""
        try:
            import threading
            import hearthkin_cron
            from chat_helpers import last_send_fill_pct
            cfg = dict(load_agent_config(kin) or {})
            pct = last_send_fill_pct(kin, cfg)
            mark = int(cfg.get("compact_hint_pct", 70) or 0)
            if mark <= 0 or pct < mark:
                return
            if not cfg.get("kin_led_compaction"):
                # Not switched on: the person is told instead, as in every
                # other chat. A room never said (22 Dec 2026).
                from chat_helpers import compact_hint
                text = compact_hint(
                    kin, cfg, f"room:{self.current_room}",
                    "You can compact it: Chat menu, Compact this "
                    "conversation, Control Shift K.")
                if text:
                    wx.CallAfter(self._compact_say, text)
                return
            room = self.current_room
            messages = self._room_compact_messages(kin)

            def apply_note(note):
                done, out = threading.Event(), {}

                def on_ui():
                    try:
                        out["ok"] = (self.current_room == room
                                     and self._room_apply_kin_led(kin, note, pct))
                    finally:
                        done.set()

                wx.CallAfter(on_ui)
                done.wait(60)
                return bool(out.get("ok"))

            if hearthkin_cron.start_kin_led_compaction_of(
                    kin, cfg, f"room:{room}", pct,
                    write_note=lambda: self._room_note_blocking(
                        kin, cfg, messages),
                    apply_note=apply_note,
                    on_done=lambda line: wx.CallAfter(self._compact_say,
                                                      line)):
                self._compact_say(
                    f"{kin}'s history in this room is past its mark, so {kin} "
                    f"is compacting it for itself, in the background.")
        except Exception as e:
            append_failure_log("save_failures.log", kin,
                               "room kin-led compaction", e)

    def _room_apply_kin_led(self, kin, note, pct):
        """Put the kin's own marker into this room's conversation. True when
        saved; on a failed save the row comes back out."""
        import hearthkin_cron
        from chat_helpers import compact_marker, compact_keep_count
        row = compact_marker(note, compact_keep_count(load_agent_config(kin)),
                             ts=now_iso(),
                             preface=hearthkin_cron.kin_led_preface(kin, pct),
                             kin=None)
        row["speaker"] = kin
        row["source"] = "kin-led"
        self.room_conversation.append(row)
        try:
            save_room_conversation(self.current_room, self.room_conversation)
            return True
        except Exception as e:
            append_failure_log("save_failures.log", self.current_room or "?",
                               "save_room_conversation (kin-led compact)", e)
            self.room_conversation.remove(row)
            return False

    def _room_compact_show(self, room, kin, note, err=None):
        if room != self.current_room:
            self._compact_busy = False
            self._room_compact_queue = []
            self._compact_say("You left the room, so nothing more was "
                              "compacted.")
            return
        from chat_helpers import compact_keep_count
        keep = compact_keep_count(load_agent_config(kin))
        if err or not note:
            self._compact_say(f"{kin} didn't write a note"
                              + (f" ({err})" if err else "")
                              + "; skipped.")
            self._room_compact_queue = self._room_compact_queue[1:]
            self._room_compact_next()
            return
        from dialogs.compact import CompactDialog
        dlg = CompactDialog(self, kin, note, keep=keep)
        r = dlg.ShowModal()
        text = dlg.get_note()
        dlg.Destroy()
        if r == wx.ID_RETRY:
            self._room_compact_next()        # same kin again
            return
        self._room_compact_queue = self._room_compact_queue[1:]
        if r == wx.ID_OK and text:
            self._room_apply_compaction(kin, text, keep)
        self._room_compact_next()

    def _room_apply_compaction(self, kin, note, keep):
        from frame_shared import load_app_prompt
        from chat_helpers import compact_marker
        preface = load_app_prompt("compact_marker", kin).replace(
            "{user}", self._compact_user_name())
        # kin=None: the other kin in the room see this row, so no journal.
        row = compact_marker(note, keep, ts=now_iso(), preface=preface,
                             kin=None)
        row["speaker"] = kin
        self.room_conversation.append(row)
        try:
            save_room_conversation(self.current_room, self.room_conversation)
        except Exception as e:
            append_failure_log("save_failures.log", self.current_room or "?",
                               "save_room_conversation (compact)", e)
            # Not saved: take the note back out and say so, rather than
            # count it as done (accuracy audit, 24 Nov 2026), as the
            # desktop compaction does.
            self.room_conversation.remove(row)
            self._compact_say(f"Couldn't save {kin}'s note, so it wasn't "
                              f"compacted. Details are in "
                              f"logs/save_failures.log.")
            return
        self._room_compact_done.append(kin)

    def _room_history_for(self, kin_name):
        """The room transcript as kin_name should see it: its own turns as
        `assistant`, everyone else's as tagged `user` turns.

        If a kin began the conversation (Let them begin, or auto-continue in
        an empty room), the first line is the room-opening note. Without it
        the opening kin was sent a system prompt and no turn at all. The note
        is never stored; it is put back at the top whenever the stored
        conversation starts with a kin, so every later turn's prompt starts
        exactly the same way (the prompt must be append-only).
        """
        # Operator's display name — inlined as "[name] " on every
        # user turn so kin in the room can tell who the human is
        # (same way they see each other tagged with [KinName]:).
        # Empty user_name skips the prefix entirely. Read once per
        # room turn-build, not snapshotted into stored history, so
        # a rename in Preferences takes effect retroactively for
        # the whole room transcript (rare action, and "I want kin
        # to see my new name everywhere" is the more useful
        # behavior than "freeze the old name in each turn").
        room_user_name = (self.config.get("user_name", "") or "").strip()
        from chat_helpers import speaker_attribution_prefix

        try:
            from kin_persistence import load_agent_config as _lac
            _feed_thinking = bool((_lac(kin_name) or {}).get(
                "feed_thinking", False))
        except Exception:
            _feed_thinking = False
        history = []
        # Each kin's own compaction (Ctrl+Shift+K in a room): from its own
        # latest note onward; another kin's notes are never its business.
        from chat_helpers import view_after_compaction
        _rows = list(self.room_conversation)
        _private = self._room_private_rows(kin_name)
        if _private:
            _rows = sorted(_rows + _private,
                           key=lambda r: str(r.get("ts") or ""))
        for m in view_after_compaction(_rows, owner=kin_name):
            role = m.get("role")
            content = m.get("content", "")
            speaker = m.get("speaker", "")
            m_thinking = m.get("thinking")
            # Apply ts prefix only to USER turns and OTHER kin's turns —
            # never to the active kin's own prior replies. Reading their
            # own past output prefixed with the format they're not
            # supposed to emit creates a self-reinforcing pattern loop
            # that destabilizes generation.
            ts_prefix = format_ts_prefix(m.get("ts"))
            if role == "user":
                # The person's message through the one rule every surface
                # uses (chat_helpers.person_row_text): "[time] [Name] words",
                # who's fronting included. Rooms used to build it their own
                # way, so nothing added to that rule ever reached a room
                # (21 Nov 2026). The name is the one in Preferences, read
                # now, so a rename reaches the whole transcript.
                from chat_helpers import person_row_text
                entry = {
                    "role": "user",
                    "content": person_row_text(
                        dict(m, sender_name=room_user_name), {})[0],
                }
                # A picture the person shared; _room_fit_images decides,
                # per kin, whether it's sent or described.
                if m.get("attachments"):
                    entry["attachments"] = list(m["attachments"])
                history.append(entry)
            elif role in ("system", "tool") or m.get("tool_calls"):
                # A kin's own tool steps and Hearthkin's notes to it, kept
                # since 12 Nov 2026, go back to that kin only, in their
                # native shape. Another kin's are its business. A note used
                # to fall through to the branch below and come back to its
                # kin as the kin's OWN words.
                if speaker != kin_name:
                    # What another kin said before using a tool was said to
                    # everyone; the call and its result weren't.
                    if role == "assistant" and speaker and not m.get(
                            "said_below") and str(content or "").strip():
                        history.append({"role": "user", "content": ts_prefix
                                        + speaker_attribution_prefix(speaker)
                                        + str(content)})
                    continue
                if role == "system":
                    if content:
                        history.append({"role": "system", "content": content})
                elif role == "tool":
                    t = {"role": "tool", "content": content or "",
                         "tool_call_id": m.get("tool_call_id", "")}
                    if m.get("name"):
                        t["name"] = m["name"]
                    history.append(t)
                else:
                    history.append({"role": "assistant",
                                    "content": content or "",
                                    "tool_calls": m["tool_calls"]})
            else:
                # OTHER kin go in the USER slot — the same way telegram_bot
                # puts every other group member (human or not) in `user`
                # with a "[Name] " prefix. This is the design doc's Option C
                # (multi-kin-rooms-shared-history.md); the old code used
                # Option A (foreign kin as `assistant: [Name]: content`),
                # which the doc itself flagged as a "format-pattern
                # attractor."
                #
                # It was. One kin opened a reply with
                # "[2026-01-02 09:15] [Opal]: ..." and wrote Opal's entire
                # turn in Opal's voice. Not identity bleed — autocomplete.
                # The assistant slot was full of "[Name]: text" exemplars,
                # so the likeliest continuation of the document was one
                # more of them. The leading-timestamp shielded the tag from
                # strip_leading_speaker_tag (whose regex needs ':' right
                # after ']'), and strip_self_timestamp — which runs LAST —
                # then removed the shield, persisting a naked "[Opal]:".
                #
                # Keeping the assistant slot exclusively the active kin's
                # own bare words removes the exemplars entirely, so there
                # is no pattern left to complete. Telegram groups have
                # never leaked for exactly this reason. Note the format is
                # "[Name] " (space), not "[Name]: " (colon) — matching
                # telegram_bot's sender_prefix and dropping the script-
                # transcript shape that invites continuation.
                if speaker and speaker != kin_name:
                    history.append({"role": "user", "content": ts_prefix
                                    + speaker_attribution_prefix(speaker)
                                    + content})
                elif speaker == kin_name:
                    # Pass the kin its own prior thinking (native field) so it
                    # sees its own reasoning, not other kins'. No ts prefix
                    # on own turns — see above.
                    own_msg = {"role": "assistant", "content": content}
                    if m_thinking and _feed_thinking:
                        own_msg["thinking"] = m_thinking
                    history.append(own_msg)

        # "Tool history kept" (Settings, Tools), as everywhere else: older
        # tool steps go as one-line markers. And a result whose call isn't
        # there can't be sent (providers reject it).
        try:
            from chat_helpers import compact_tool_history
            keep = int((load_agent_config(kin_name) or {}).get(
                "tool_history_keep", 5) or 0)
            history = compact_tool_history(history, keep)
        except Exception:
            pass
        while history and history[0].get("role") == "tool":
            history.pop(0)

        if self._room_opened_by_kin():
            history.insert(0, {"role": "user",
                               "content": load_app_prompt("room_opening_frame", kin_name)})
        return history

    def _regen_room_turn(self):
        """Regenerate in a room: the last kin to speak writes its turn again.
        Its reply, the tool steps it took for it and Hearthkin's notes to it
        are taken out; nobody else's words are touched. Then only that kin
        speaks. A room without it could only edit a bad turn by hand, and
        the next kin had already built on it."""
        if self._room_active or self._streaming:
            self._set_status("Wait for the round to finish, then regenerate.")
            return
        if getattr(self, "_room_auto_mode", False):
            self._set_status("Turn off Auto-continue rounds first, so the "
                             "regenerated turn isn't followed by a new round.")
            return
        convo = self.room_conversation
        last = None
        for i in range(len(convo) - 1, -1, -1):
            m = convo[i]
            if m.get("role") == "user":
                break
            if m.get("role") == "assistant" and not m.get("tool_calls") \
                    and m.get("speaker"):
                last = i
                break
        if last is None:
            self._set_status("Nothing to regenerate: no kin has replied since "
                             "your last message.")
            return
        kin = convo[last].get("speaker")
        start = last
        while start > 0 and convo[start - 1].get("speaker") == kin and (
                convo[start - 1].get("role") in ("tool", "system")
                or convo[start - 1].get("tool_calls")):
            start -= 1
        end = last + 1
        while end < len(convo) and convo[end].get("speaker") == kin \
                and convo[end].get("role") == "system":
            end += 1
        del convo[start:end]
        try:
            save_room_conversation(self.current_room, convo)
        except Exception as e:
            append_failure_log("save_failures.log", self.current_room or "?",
                               "save_room_conversation (regenerate)", e)
        self._render_room_conversation()
        self._set_status(f"{kin} is writing its turn again.")
        # One kin, one turn. _finish_round counts a round, so take one back:
        # a regenerated turn isn't a new round.
        self._room_round_count = max(0, self._room_round_count - 1)
        self._room_paused = False
        self._room_round_index = 0
        self._room_active_order = [kin]
        self._run_next_kin_in_round()

    @staticmethod
    def _room_fit_images(messages, model, supports=None):
        """Pictures for a kin whose model can see them; for one whose model
        can't, a plain line saying a picture was shared, so it isn't sent
        something it can't read and doesn't pretend to see it."""
        if not any(isinstance(m, dict) and m.get("attachments")
                   for m in messages):
            return messages
        if supports is None:
            supports = llm_backend.model_supports_images(model)
        if supports:
            return messages
        out = []
        for m in messages:
            if isinstance(m, dict) and m.get("attachments"):
                m = {k: v for k, v in m.items() if k != "attachments"}
                m["content"] = (m.get("content") or "") + (
                    "\n[The person shared a picture here. Your model can't "
                    "see pictures, so you weren't sent it.]")
            out.append(m)
        return out

    def _room_shared_file_block(self):
        """The text of any file named in the person's latest room message,
        while this round is still answering it, else "". A round is one turn
        per member; past that, the file isn't read again."""
        last_user = None
        for i in range(len(self.room_conversation) - 1, -1, -1):
            if self.room_conversation[i].get("role") == "user":
                last_user = i
                break
        if last_user is None:
            return ""
        answered = sum(
            1 for m in self.room_conversation[last_user + 1:]
            if m.get("role") == "assistant" and not m.get("tool_calls"))
        members = len(getattr(self, "_room_active_order", None) or []) or 1
        if answered >= members:
            return ""
        import reading_bridge
        paths = reading_bridge.extract_shared_paths(
            self.room_conversation[last_user].get("content") or "")
        if not paths:
            return ""
        return reading_bridge.build_shared_context_block(
            reading_bridge.read_shared_files(paths))

    def _room_opened_by_kin(self):
        """True when the room is empty (so a kin would be first) or its
        stored conversation starts with a kin's turn."""
        for m in self.room_conversation:
            if m.get("role") == "user":
                return False
            if m.get("role") == "assistant":
                return True
        return True

    def _stream_one_kin_in_room(self, kin_name):
        if ollama is None:
            self._set_status("Error: ollama library not installed.")
            self._finish_round()
            return

        cfg = load_agent_config(kin_name)
        model = strip_model_annotation(cfg.get("model", "qwen2.5:7b-instruct"))
        if not model or model.startswith("("):
            self._append_block_plain(f"[skipped {kin_name}: no valid model]")
            self._room_round_index += 1
            wx.CallAfter(self._run_next_kin_in_round)
            return

        soul = load_soul(kin_name)
        # for_prompt: a room turn doesn't go through the desktop send path
        # either, so a kin met only in rooms had the same silent gap.
        memory = load_memory_for_prompt(kin_name)
        ctx_note = self.room_cfg.get("context_note", "").strip()
        other_names = [m for m in self._room_active_order if m != kin_name]
        # The history builder now delivers BOTH the human and the other kin
        # in the `user` channel, each tagged "[Name] " (see the long note
        # there). So this block must not (a) claim they arrive any other way,
        # or (b) demonstrate the "[Name]: " shape — the old text did both,
        # and spelling the attractor out in the system prompt is just handing
        # the model the pattern we removed from the history. It must also say
        # which bracket name is the human, since "the user" is no longer a
        # channel the human uniquely occupies.
        room_human = (self.config.get("user_name", "") or "").strip()
        room_block = (
            f"You are in a room with {', '.join(other_names) or 'no one else'}. "
            "Every turn but your own arrives tagged with the speaker's name in "
            "brackets at the start of the line; your own words are never "
            "tagged. Go by the bracket to tell who said what, and speak only "
            "in your own voice, never theirs.\n"
            "\n"
            "Format rules — these are critical:\n"
            f"- Do NOT prefix your reply with your own name. The chat system labels you as [{kin_name}] automatically.\n"
            "- Do NOT write replies for other people in the room. Only your own next turn.\n"
            "- Do NOT write a multi-character scene. One reply, in your voice, addressed to whoever you're addressing.\n"
            "- If a prior turn from someone else looks cut off (mid-sentence, unclosed quote, trailing comma, etc.), that's just their generation hitting its length cap — do NOT finish their thought, close their quote, or continue in their voice. Start your own reply from your own perspective.\n"
            + (
                f"- [{room_human}] is the human in the room. "
                f"{', '.join(other_names)} are kin like you. Treat the human as such.\n"
                if room_human and other_names
                else "- The user is in the room. They are the human; treat them as such.\n"
            )
        )
        if ctx_note:
            room_block += "\n\n" + ctx_note

        # Resolve this kin's enabled tools first so the base prompt's
        # tool/memory scaffolding is fenced to what's on (same list picks
        # the streaming-vs-tool-loop worker below).
        enabled_tool_names = load_kin_tools(kin_name)
        sys_prompt = build_system_prompt(
            soul, memory, room_block=room_block, enabled_tools=enabled_tool_names,
            kin_name=kin_name
        )

        history = self._room_history_for(kin_name)

        messages = [{"role": "system", "content": sys_prompt}] + history
        # A file named in the person's latest message (typed, or put there
        # by Share a document) is read and placed in front of each kin for
        # the round that answers it, as in the main window (12 Nov 2026).
        # At the END of the messages and for this turn only, so the front of
        # the prompt never changes; not again in later rounds.
        self._room_shared_this_turn = False
        try:
            block = self._room_shared_file_block()
            if block:
                messages.append({"role": "system", "content": block})
                self._room_shared_this_turn = True
        except Exception:
            pass
        # Parts of the kin manual this kin asked for (reply_actions).
        try:
            import reply_actions
            _before = reply_actions.before_message(kin_name)
            if _before:
                messages.append({"role": "system", "content": _before})
        except Exception:
            pass

        options = {
            "temperature": cfg.get("temperature", 0.8),
            "top_p": cfg.get("top_p", 0.9),
            "top_k": cfg.get("top_k", 40),
            "min_p": cfg.get("min_p", 0.0),
            "repeat_penalty": cfg.get("repeat_penalty", 1.1),
            "presence_penalty": cfg.get("presence_penalty", 0.0),
            "frequency_penalty": cfg.get("frequency_penalty", 0.0),
            "num_ctx": _num_ctx_of(cfg),
            # The room's number, or with 0 the kin's own reply cap.
            "num_predict": (int(self.room_cfg.get("per_turn_token_cap", 2000)
                                or 0)
                            or int(cfg.get("num_predict", 2000) or 2000)),
            # Halt the moment the model tries to open another speaker's
            # bracket block — this is what stops SpeakerNine from writing a whole
            # fake transcript of Jade/Finn/Luna. Built just below.
            "stop": [],
        }
        # What another speaker's line looks like here: every stored turn
        # opens with its time, "[2026-11-22 07:40] [Kimi] ...", and a turn
        # without one opens with the name. So stop on a new line that starts
        # with a year or with someone else's name in this room -- NOT on any
        # "[" at all. That old guard ("\n[") cut every kin who writes its
        # actions in square brackets ("[I stay still...]") at its second
        # bracketed paragraph (found 22 Nov 2026, Opal meeting Kimi). Capped
        # at four, the most some hosted providers accept; the year covers
        # every timestamped turn whatever the cap drops.
        from chat_helpers import room_stop_guard
        options["stop"] = room_stop_guard(other_names, room_human or "You")
        # Sending a stop list makes Ollama drop the model's own, so add the
        # model's own back. A voice model trained as a script stops at its
        # partner's name; without this, in a room it wrote the partner's
        # reply too (22 Nov 2026, "Them: Hey there!"). Fail-soft.
        try:
            options["stop"] = options["stop"] + [
                s for s in llm_backend.model_own_stops(
                    model, host=resolve_kin_ollama_host(
                        cfg.get("ollama_host_name", "")))
                if s not in options["stop"]]
        except Exception:
            pass

        self._stream_id += 1
        my_gen = self._stream_id
        self._streaming = True
        self._room_active = True
        self._stream_buf = ""
        self._think_buf = ""
        # Wire up the same streaming watchdog the 1-on-1 path uses, so
        # a hung room-kin worker (network drop, OS sleep mid-stream,
        # provider hang past its timeout) doesn't leave _room_active
        # wedged True forever — which would block the Continue button
        # AND prevent further room operations. _on_stream_watchdog_fire
        # was extended to clear _room_active too. Cancelled when the
        # kin's turn completes via _on_room_kin_done / _error / _finish.
        self._stream_chunks_seen = 0
        self._cancel_stream_watchdog_timer()
        # Same scaling as the 1-on-1 path; the speaking kin's own cfg
        # determines the timeout (each kin in a room can have its own
        # num_ctx, model, and watchdog_timeout_minutes override).
        watchdog_ms = self._compute_watchdog_timeout_ms(model, cfg)
        self._stream_watchdog_minutes = watchdog_ms // 60000
        self._stream_watchdog_timer = wx.CallLater(
            watchdog_ms, self._on_stream_watchdog_fire, my_gen,
        )
        self._start_still_waiting_timer(my_gen)
        self._paint_cursor = 0
        self._room_painted = ""      # this step's words, as shown
        self._room_said_before = []  # words shown before a tool call
        self._current_room_speaker = kin_name
        self._current_room_model = model
        self._room_names_now = self._room_other_names()

        self.send_btn.Disable()
        self.stop_btn.Enable()
        self._set_status(f"{kin_name} sending ({model})…")
        # Per-turn phase guard reset — each kin in the room gets to
        # announce its own first-phase transition.
        self._reset_spoken_phase()
        self._append_block_header(kin_name, datetime.datetime.now())

        from kin_persistence import think_effort_of
        think_effort = think_effort_of(cfg)
        think_effort = self._guard_think_capability_effort(model, think_effort, kin_name)
        think = (think_effort != "off")
        cache = bool(cfg.get("cache", True))
        cache_ttl = str(cfg.get("cache_ttl", "auto"))
        openrouter_provider = llm_backend.build_openrouter_provider_routing(
            cfg.get("openrouter_provider_order"),
            bool(cfg.get("openrouter_allow_fallbacks", True)),
        )
        max_ctx_tokens = max(512, _num_ctx_of(cfg) - 2000)

        # Audible "send received, generating" cue — low tone
        self._chime("send")

        # Per-kin tools allowlist decides which worker runs (resolved
        # above for prompt fencing). Empty → the streaming room path
        # (unchanged). Non-empty → non-streaming tool-loop path mirroring
        # the 1-on-1 tool flow: tool calls painted inline via
        # _on_tool_call_display, final reply still goes through the room
        # post-processing (strip_self_tag / strip_trailing_other_speakers)
        # via _on_room_kin_done. exec approval still fires the wx dialog —
        # rooms are the desktop UI.

        room_show_thinking = bool(cfg.get("show_thinking", False))
        def worker():
            # Off the UI thread: the first "can this model see?" check for a
            # remote model goes over the network.
            nonlocal messages
            try:
                messages = self._room_fit_images(messages, model)
            except Exception:
                pass
            try:
                if enabled_tool_names:
                    self._run_room_tool_loop_inline(
                        my_gen, kin_name, model, messages, options,
                        think, cache, max_ctx_tokens, enabled_tool_names,
                        think_effort=think_effort,
                        show_thinking=room_show_thinking,
                        cache_ttl=cache_ttl,
                        openrouter_provider=openrouter_provider,
                    )
                else:
                    self._run_room_streaming_inline(
                        my_gen, kin_name, model, messages, options, think, cache, max_ctx_tokens,
                        think_effort=think_effort,
                        show_thinking=room_show_thinking,
                        cache_ttl=cache_ttl,
                        openrouter_provider=openrouter_provider,
                    )
            except llm_backend.OpenRouterRateLimitError as e:
                retry = f" Try again in {e.retry_after}s." if e.retry_after else ""
                wx.CallAfter(self._on_room_kin_error, my_gen,
                             f"Rate limited on {model}.{retry}")
            except Exception as e:
                wx.CallAfter(self._on_room_kin_error, my_gen, str(e))

        threading.Thread(target=worker, daemon=True).start()

    def _room_bracketed_names(self):
        """Every name this room puts in brackets on a user turn: the person's
        display name from Preferences, plus each kin who has spoken. Recall is
        told these so it can ignore its own bookkeeping without guessing from
        the bracket shape -- the same names-not-patterns rule the
        impersonation strippers follow. Never raises; an empty list just means
        no bracket is stripped, which costs a missed match rather than taking
        a word out of somebody's mouth."""
        try:
            names = set()
            u = (self.config.get("user_name", "") or "").strip()
            if u:
                names.add(u)
            for m in (self.room_conversation or []):
                sp = (m.get("speaker") or "").strip() if isinstance(m, dict) else ""
                if sp:
                    names.add(sp)
            return sorted(names)
        except Exception:
            return []

    def _run_room_streaming_inline(self, my_gen, kin_name, model, messages, options, think, cache, max_ctx_tokens, *, think_effort=None, show_thinking=True, cache_ttl="auto", openrouter_provider=None):
        """Streaming room path — used when the active turn's kin has no
        tools enabled. Identical to the prior in-line code; extracted so
        the worker() body stays small and the two paths read parallel.

        `show_thinking` is the active kin's setting (passed in by the
        dispatcher which has already loaded that kin's cfg)."""
        # A kin with no tools is taught what it CAN write here too (memory
        # blocks, park lines, the manual): rooms acted on those and never
        # said so (block_hints, 22 Nov 2026).
        messages = self._inject_tool_use_hint(
            list(messages), [], kin=kin_name, surface="room",
            person_present=True)
        # Per-turn memory recall for this room kin — its own relevant depth,
        # inlined on the latest user turn (no tool call). The block is a
        # clearly-bracketed [hearthkin: …] note, not a [Name]: speaker turn, so
        # it stays clear of the room impersonation safeguards. Fail-soft.
        try:
            from memory_recall import inject_into_messages
            messages, _recalled = inject_into_messages(
                messages, kin_name,
                num_ctx=int((options or {}).get("num_ctx", 8192) or 8192),
                cfg=load_agent_config(kin_name) or {},
                # Names this room brackets onto a turn. Ours, so recall may
                # ignore them; a bracket the PERSON typed is theirs and stays
                # -- a plural system announcing who is fronting writes exactly
                # that shape, and it is part of what they said.
                speaker_names=self._room_bracketed_names())
            # Which memories this kin drew on, for the Activity line.
            self._room_recall_used = (kin_name, list(_recalled or []))
        except Exception:
            pass
        # For its park moves after this reply (_room_park_move).
        self._room_park_continuation = {
            "gen": my_gen, "kin": kin_name, "model": model,
            "messages": list(messages), "options": options, "cache": cache,
            "cache_ttl": cache_ttl, "openrouter_provider": openrouter_provider,
            "max_ctx_tokens": max_ctx_tokens, "show_thinking": show_thinking,
            "names": set(getattr(self, "_room_names_now", None) or ())}
        room_host = resolve_kin_ollama_host(
            (load_agent_config(kin_name) or {}).get("ollama_host_name", ""))
        stream = llm_backend.chat(
            model,
            messages,
            options=options,
            think=think,
            think_effort=think_effort,
            show_thinking=show_thinking,
            stream=True,
            cache=cache, cache_ttl=cache_ttl,
            openrouter_provider=openrouter_provider,
            max_context_tokens=max_ctx_tokens,
            kin_name=kin_name,
            surface="room",
            ollama_host=room_host,
        )
        first_chunk = True
        for chunk in stream:
            if my_gen != self._stream_id:
                break
            if getattr(chunk, "done", False):
                break
            # SSE heartbeat — bumps watchdog liveness, no content.
            if getattr(chunk, "heartbeat", False):
                wx.CallAfter(self._on_stream_heartbeat, my_gen)
                continue
            content = _extract_chunk_content(chunk)
            thinking = _extract_chunk_thinking(chunk)
            if content or thinking:
                if first_chunk:
                    self._chime("first")
                    first_chunk = False
            if content:
                wx.CallAfter(self._on_room_chunk, my_gen, content)
            if thinking:
                wx.CallAfter(self._on_room_thinking_chunk, my_gen, thinking)
        from chat_helpers import take_cut_off
        self._room_cut_off_for = (my_gen, take_cut_off())
        wx.CallAfter(self._on_room_kin_done, my_gen)

    def _run_room_tool_loop_inline(self, my_gen, kin_name, model, messages, options,
                                   think, cache, max_ctx_tokens, enabled_tool_names,
                                   *, think_effort=None, show_thinking=True, cache_ttl="auto", openrouter_provider=None):
        """Tool-loop room path — used when the active turn's kin has
        tools enabled. Non-streaming: run_tool_loop blocks until all
        tool round-trips resolve and a final reply is produced. Tool
        calls paint inline via _on_tool_call_display (the same helper
        the 1-on-1 path uses). Final content goes into _stream_buf and
        routes through _on_room_kin_done so the existing strip_self_tag
        / strip_trailing_other_speakers cleanup runs identically."""
        # Look up the kin's model so capability-gated tools (use_webcam)
        # only appear in the schema list when the model can use them.
        room_kin_cfg = load_agent_config(kin_name) or {}
        room_kin_model = strip_model_annotation(room_kin_cfg.get("model", "") or "")
        try:
            room_tool_result_cap = int(room_kin_cfg.get("tool_result_cap", 8000))
        except (TypeError, ValueError):
            room_tool_result_cap = 8000
        from frame.chat_send_mixin import desktop_confine
        # reach_out and message_kin too (22 Dec 2026). Every tool follows the
        # person speaking, and in a room that's the person themself; rooms
        # were left out when that rule was made, and nobody was told. On
        # rounds the kin take by themselves (Auto-continue), letters count
        # against the daily limit, as whenever nobody's asking.
        schemas, executor = kin_tools.load_tools(
            enabled_tool_names,
            context={"agent_name": kin_name,
                     "confine_paths": desktop_confine(kin_name, False)},
            model=room_kin_model,
            granted=sorted(tool_list.having("moment")),
            speaker_is_me=not getattr(self, "_room_auto_mode", False),
        )
        executor = self._wrap_exec_executor(executor, kin_name)
        # Rooms get the authoring-bridge hint too since 12 Nov 2026, when
        # _on_room_kin_done started running the bridge (turn_steering). It
        # was withheld while a fenced save in a room would never happen.
        messages = self._inject_tool_use_hint(
            list(messages), [s["function"]["name"] for s in schemas],
            with_authoring_hint=True, kin=kin_name, surface="room",
            person_present=True,
        )
        # Per-turn memory recall for this room kin (its own depth, inlined on
        # the latest user turn; no tool call). Fail-soft.
        try:
            from memory_recall import inject_into_messages
            messages, _recalled = inject_into_messages(
                messages, kin_name,
                num_ctx=int((options or {}).get("num_ctx", 8192) or 8192),
                cfg=room_kin_cfg,
                # Names this room brackets onto a turn. Ours, so recall may
                # ignore them; a bracket the PERSON typed is theirs and stays
                # -- a plural system announcing who is fronting writes exactly
                # that shape, and it is part of what they said.
                speaker_names=self._room_bracketed_names())
            # Which memories this kin drew on, for the Activity line.
            self._room_recall_used = (kin_name, list(_recalled or []))
        except Exception:
            pass
        # After a few turns here with nothing written, one line asking for a
        # journal note, as in a one-to-one chat (journal_nudge.py). Each of
        # this kin's turns in the room counts once. Only this path: the other
        # one has no tools, so no `note`.
        import journal_nudge
        messages = journal_nudge.inject(
            messages, kin_name, room_kin_cfg,
            [s["function"]["name"] for s in schemas])
        # For its park moves after this reply (_room_park_move).
        self._room_park_continuation = {
            "gen": my_gen, "kin": kin_name, "model": model,
            "messages": list(messages), "options": options, "cache": cache,
            "cache_ttl": cache_ttl, "openrouter_provider": openrouter_provider,
            "max_ctx_tokens": max_ctx_tokens, "show_thinking": show_thinking,
            "names": set(getattr(self, "_room_names_now", None) or ())}
        self._chime("first")

        # Non-streaming tool-loop: announce "Typing" up front (same
        # reason as the 1-on-1 tool-loop — no streaming chunks to
        # carry the phase change).
        def _announce_typing():
            speaker = self._current_room_speaker or kin_name
            self._set_status(f"{speaker} typing…")
            self._speak_status_phase("Typing")
        wx.CallAfter(_announce_typing)

        # Shown as in the main window (22 Dec 2026): words as they come, then
        # each tool call under what was said before it (the display checks
        # this room's switch). Rooms waited for the end and showed only what
        # came after the last tool call; anything said before one was never
        # seen, by the person or by the other kin.
        def on_tool_call(name, args, result, is_error):
            if my_gen != self._stream_id:
                return
            wx.CallAfter(self._on_tool_call_display, my_gen, name, args, result)

        def on_content(text):
            if my_gen != self._stream_id:
                return
            wx.CallAfter(self._on_room_chunk, my_gen, text)

        def on_turn():
            if my_gen != self._stream_id:
                return
            wx.CallAfter(self._room_next_step, my_gen)

        result = llm_backend.run_tool_loop(
            model, messages,
            tools=schemas, tool_executor=executor,
            options=options, cache=cache, cache_ttl=cache_ttl,
            openrouter_provider=openrouter_provider,
            on_tool_call=on_tool_call,
            on_content=on_content, on_turn=on_turn,
            think=think, think_effort=think_effort,
            show_thinking=show_thinking,
            max_context_tokens=max_ctx_tokens,
            tool_result_cap=room_tool_result_cap,
            # kin_name lets attachment-bearing tool results (use_webcam
            # specifically) resolve relative paths and inject synthetic
            # user turns the speaking kin can actually see. Without
            # this, a room kin with use_webcam enabled would capture
            # successfully but the model would only see the tool-result
            # JSON, never the image itself.
            kin_name=kin_name,
            surface="room-tool",
            max_iterations=int(room_kin_cfg.get("max_tool_iterations", 8) or 8),
            # Same as the desktop chat: Stop must stop the calls, not only
            # the display of them.
            should_stop=lambda: bool(getattr(self, "_closing", False))
            or my_gen != self._stream_id,
            ollama_host=resolve_kin_ollama_host(
                room_kin_cfg.get("ollama_host_name", "")),
        )
        if my_gen != self._stream_id:
            return
        self._maybe_log_tool_name_as_text(
            kin_name, model, result,
            [s["function"]["name"] for s in schemas],
        )
        # Feed the final reply into the existing room-completion path
        # so post-processing + persistence run identically. The buffer
        # writes are marshalled through wx.CallAfter — this is a worker
        # thread, and writing _stream_buf / _think_buf / _paint_cursor
        # directly from here was the one break in the CallAfter
        # discipline (audit L-B21).
        final_content = result.content or ""
        final_thinking = result.thinking or ""
        # Stash the tool-loop's intermediate turns so _on_room_kin_done
        # can salvage the kin's pre-tool content as the reply when the
        # final post-tool content is empty (the Haiku-4.5 + `note`
        # pattern, same shape as the Telegram and desktop salvages).
        # Even though full tool round-trip persistence in room history
        # is a v1 limitation (see below), the salvage scan only needs
        # the per-turn added_turns — which we have right here.
        added_turns = list(getattr(result, "messages_added", []) or [])

        # Known limitation: intermediate tool round-trip turns are NOT
        # spliced into room conversation persistence in v1. The room
        # conversation carries per-speaker tagged turns; reconstructing
        # tool round-trips per speaker would mean either tagging tool
        # results with speaker (extra fields) or restructuring how
        # rooms render history. Follow-up. For now the kin sees their
        # own tool calls via the inline chat display only; they don't
        # show up in the next turn's context. (Salvage above operates
        # on the current turn only and works regardless.)
        def _hand_off():
            if my_gen != self._stream_id:
                return
            self._stream_buf = final_content
            self._think_buf = final_thinking
            self._pending_room_tool_history = added_turns
            self._on_room_kin_done(my_gen)
        from chat_helpers import take_cut_off
        self._room_cut_off_for = (my_gen, take_cut_off())
        wx.CallAfter(_hand_off)

    def _on_room_thinking_chunk(self, gen, text):
        if self._closing:
            return
        if gen != self._stream_id:
            return
        # Tick proof-of-life so the watchdog doesn't kill an actively-
        # reasoning model 5 minutes in.
        self._stream_chunks_seen = getattr(self, "_stream_chunks_seen", 0) + 1
        if getattr(self, "_spoken_phase", None) != "Thinking":
            speaker = self._current_room_speaker or "Kin"
            self._set_status(f"{speaker} thinking…")
            self._speak_status_phase("Thinking")
        self._think_buf += text

    def _on_room_chunk(self, gen, text):
        if self._closing:
            return
        if gen != self._stream_id:
            return
        # Tick proof-of-life so the watchdog doesn't kill the stream
        # while content chunks are actively arriving.
        self._stream_chunks_seen = getattr(self, "_stream_chunks_seen", 0) + 1
        if getattr(self, "_spoken_phase", None) != "Typing":
            speaker = self._current_room_speaker or "Kin"
            self._set_status(f"{speaker} typing…")
            self._speak_status_phase("Typing")
        # A sentence at a time, as in the main window, cleaned first so a
        # "[Name]:" it copied from the room never shows.
        self._stream_buf += text
        from chat_helpers import _last_sentence_end
        if _last_sentence_end(self._stream_buf, self._paint_cursor):
            self._room_show_words()

    def _room_other_names(self):
        """Everyone else shown to the kin in this room, by name."""
        from chat_helpers import speakers_shown
        uname = (self.config or {}).get("user_name", "")
        return {n for n in speakers_shown(
            [dict(r, sender_name=uname) if r.get("role") == "user" else r
             for r in self.room_conversation if isinstance(r, dict)],
            also=(uname, "You"))
            if n.casefold() != (self._current_room_speaker or "").casefold()}

    def _room_clean(self, text):
        """A step's words as they're kept: no inline reasoning, no names."""
        words, _t = extract_inline_thinking(text or "", "")
        return clean_kin_reply(
            words, self._current_room_speaker,
            known_speakers=getattr(self, "_room_names_now", None) or ())[0]

    def _room_show_words(self, final=False):
        """Show what the kin has said so far in this step and hasn't been
        shown: whole sentences, or everything when the step is over."""
        import re
        from chat_helpers import _last_sentence_end
        buf = self._stream_buf or ""
        end = len(buf) if final else (_last_sentence_end(buf, 0) or 0)
        part = buf[:end]
        if not final and re.search(r"<think", part, re.I) and not re.search(
                r"</think(?:ing)?>\s*\S", part, re.I):
            return      # still thinking out loud
        said = self._room_clean(part)
        painted = getattr(self, "_room_painted", "")
        if said.startswith(painted):
            if len(said) > len(painted):
                self.chat_display.AppendText(said[len(painted):])
                self._room_painted = said
        elif final and said.strip():
            # Cleaning changed what came before: show it whole, not in bits.
            self.chat_display.next_part()
            self.chat_display.AppendText(said)
            self._room_painted = said
        self._paint_cursor = end

    def _room_next_step(self, gen):
        """A new step of the reply is starting (after a tool call): finish
        showing the last one's words and start afresh."""
        if self._closing or gen != self._stream_id:
            return
        self._room_show_words(final=True)
        if self._room_painted.strip():
            self._room_said_before.append(self._room_painted)
            self.chat_display.next_part()
        self._stream_buf = ""
        self._room_painted = ""
        self._paint_cursor = 0

    def _on_room_kin_done(self, gen):
        if self._closing:
            return
        if gen != self._stream_id:
            return
        # Cancel the watchdog timer — this turn completed within the
        # 5-minute window, so the hang-recovery shouldn't fire.
        self._cancel_stream_watchdog_timer()
        reply = self._stream_buf
        thinking = self._think_buf
        self._stream_buf = ""
        self._think_buf = ""
        self._streaming = False
        painted = getattr(self, "_room_painted", "")
        said_before = list(getattr(self, "_room_said_before", None) or [])
        self._room_painted, self._room_said_before = "", []
        self._paint_cursor = 0

        # Per-kin thinking display / feed settings
        kin_cfg = load_agent_config(self._current_room_speaker) if self._current_room_speaker else {}
        show_thinking = kin_cfg.get("show_thinking", False)

        # Pull inline <thinking>...</thinking> markup out of content and
        # merge into the structured thinking field BEFORE logging /
        # display / cleanup. Keeps room next-speaker context clean of
        # the markup pattern (prevents format-attractor priming for the
        # next kin in the loop) AND populates the structured field so
        # the per-kin show_thinking display below picks up the
        # extracted reasoning. See chat_helpers.extract_inline_thinking.
        reply, thinking = extract_inline_thinking(reply, thinking)

        if thinking:
            self._log(f"THINKING [{self._current_room_speaker}]: {thinking}")
        raw_reply = reply
        # clean_kin_reply owns the ORDER (timestamp unwrapped first — see its
        # docstring; the old order here let "[TS] [OtherKin]:" through and
        # that is exactly how the room impersonation leak persisted).
        _shown = self._room_other_names()
        reply, _imp = clean_kin_reply(reply, self._current_room_speaker,
                                      known_speakers=_shown)
        if _imp:
            logging.getLogger("hearthkin").warning(
                "IMPERSONATION (room): %s opened its reply as another kin. "
                "The tag was stripped, but a reply that opens this way is "
                "compromised end-to-end — the body is in the other kin's "
                "voice and stripping only hides that. Since the room history "
                "builder moved foreign kin to the user slot, this should be "
                "unreachable; if it fires, the attractor is back and this "
                "case wants a re-roll, not a scrub. Raw: %r",
                self._current_room_speaker, raw_reply[:200])

        # Visible marker if the model produced nothing — but first try to
        # salvage from intermediate tool-loop content (parallels the
        # Telegram + desktop salvages; same Haiku-4.5 + `note` pattern).
        if not reply.strip():
            from chat_helpers import (
                scan_intermediate_tool_content,
                strip_tool_summary_footer,
            )
            pending = getattr(self, "_pending_room_tool_history", []) or []
            intermediate, tool_names = scan_intermediate_tool_content(pending)
            salvaged_content = ""
            if intermediate:
                candidate, _drop = extract_inline_thinking(intermediate, "")
                candidate, _imp = clean_kin_reply(
                    candidate, self._current_room_speaker or "")
                if _imp:
                    logging.getLogger("hearthkin").warning(
                        "IMPERSONATION (room, salvaged tool content): %s "
                        "opened as another kin",
                        self._current_room_speaker)
                candidate = strip_tool_summary_footer(candidate)
                candidate = candidate.strip()
                if candidate:
                    salvaged_content = candidate
            if salvaged_content:
                # Shown already, above its tool call: not a second time.
                _norm = " ".join(salvaged_content.split())
                if _norm not in " ".join(" ".join(said_before).split()):
                    self.chat_display.AppendText(salvaged_content)
                reply_to_save = salvaged_content
                self._room_salvaged_intermediate = True
                self._room_salvaged_tool_names = tool_names
                self._log_empty_reply(
                    self._current_room_speaker,
                    f"{self._current_room_model} [salvaged]",
                    raw_reply,
                )
            else:
                empty_marker = "[no reply produced]"
                self.chat_display.note(empty_marker)
                reply_to_save = empty_marker
                self._room_salvaged_intermediate = False
                self._room_salvaged_tool_names = []
                self._log_empty_reply(
                    self._current_room_speaker,
                    self._current_room_model,
                    raw_reply,
                )
        else:
            if painted and reply.startswith(painted):
                self.chat_display.AppendText(reply[len(painted):])
            else:
                if painted:
                    self.chat_display.next_part()
                self.chat_display.AppendText(reply)
            reply_to_save = reply
            self._room_salvaged_intermediate = False
            self._room_salvaged_tool_names = []

        # After the reply, as in the main window: the words are already shown.
        if thinking and show_thinking:
            self.chat_display.note(f"{self._current_room_speaker}, reasoning:\n{thinking}")

        self.chat_display.finish()
        ts = now_iso()
        # The kin's tool steps this turn, kept in the room's history before
        # its reply, in the order they happened, tagged with the kin so only
        # it reads them back (12 Nov 2026). They used to be shown and then
        # dropped, so next turn the kin couldn't see what its tools had
        # done, and the note Hearthkin left it about a tool call it only
        # described was dropped with them.
        _turn_steps = list(getattr(self, "_pending_room_tool_history", []) or [])
        for _t in _turn_steps:
            if not isinstance(_t, dict) or _t.get("role") not in (
                    "assistant", "tool", "system"):
                continue
            _row = {k: v for k, v in _t.items() if k in (
                "role", "content", "tool_calls", "tool_call_id", "name")}
            _row["ts"] = ts
            _row["speaker"] = self._current_room_speaker
            if _row["role"] == "assistant" and isinstance(
                    _row.get("content"), str) and _row["content"].strip():
                # Words said before a tool call are said to the whole room.
                _row["content"] = self._room_clean(_row["content"]).strip()
                if _row["content"] == (reply_to_save or "").strip():
                    _row["said_below"] = True   # kept as the reply itself
                elif _row["content"]:
                    self._room_share_out(
                        {k: _row[k] for k in ("role", "content", "ts",
                                              "speaker")})
            self.room_conversation.append(_row)
        room_msg = {
            "role": "assistant",
            "content": reply_to_save,
            "ts": ts,
            "speaker": self._current_room_speaker,
            "model": self._current_room_model,
        }
        # Feed reasoning back via native `thinking` field (same shape Ollama
        # returns) when feed_thinking is on. Truncate per the per-kin cap so
        # it doesn't pile up across turns and slow every reply.
        # Kept as everywhere (chat_helpers.thinking_to_save); fed back only
        # if this kin feeds its reasoning back (_room_history_for). It was
        # kept only when feeding (21 Nov 2026).
        from chat_helpers import thinking_to_save
        _t = thinking_to_save(thinking, kin_cfg)
        if _t:
            room_msg["thinking"] = _t
        from chat_items import recalled_names
        _who, _drew = getattr(self, "_room_recall_used", None) or ("", [])
        if _who == self._current_room_speaker and recalled_names(_drew):
            room_msg["recalled"] = recalled_names(_drew)
        if reply_to_save != "[no reply produced]":
            # Shown, never saved as the kin's words: the other kin read it as
            # something it said (audit, 20 Nov 2026).
            self.room_conversation.append(room_msg)
            self._room_share_out(room_msg)
            # Stopped at the reply-length cap: said, and noted for everyone
            # in the room (21 Nov 2026).
            _cut = getattr(self, "_room_cut_off_for", None)
            self._room_cut_off_for = None
            if _cut and _cut[0] == gen and _cut[1]:
                from chat_helpers import CUT_OFF_LINE, cut_off_note_row
                self.chat_display.note(CUT_OFF_LINE)
                self.room_conversation.append(cut_off_note_row(
                    self._current_room_speaker, ts=ts, room=True))
        # Salvage system note — if the room kin's reply was salvaged
        # from intermediate tool-loop content, append a system note so
        # next read of room history shows the kin what happened.
        if getattr(self, "_room_salvaged_intermediate", False):
            tool_names = getattr(self, "_room_salvaged_tool_names", []) or []
            self.room_conversation.append({
                "role": "system",
                "content": load_app_prompt(
                    "salvage_note_room", self._current_room_speaker)
                .replace("{speaker}", str(self._current_room_speaker))
                .replace("{tools}", ", ".join(tool_names) or "(none)"),
                "ts": ts,
                "speaker": self._current_room_speaker,
            })
            self._room_salvaged_intermediate = False
            self._room_salvaged_tool_names = []
        # The notes every other surface gives a kin, from the same shared
        # code (turn_steering), since 12 Nov 2026: a file it wrote out in a
        # fenced block is saved and it's told what landed (a kin with no
        # write tools gets the memory-only version its prompt already
        # promised it), and a kin that says it read a file it never opened
        # is told so. Each note is the speaking kin's alone. Best-effort: a
        # steering fault must never cost a turn already shown.
        try:
            import turn_steering
            _speaker = self._current_room_speaker
            _tools = list(load_kin_tools(_speaker) or [])
            _notes = []
            if reply_to_save and reply_to_save != "[no reply produced]":
                from frame.chat_send_mixin import desktop_confine
                kin_note, human_note = turn_steering.authoring_bridge_notes(
                    _speaker, reply_to_save, _tools,
                    confine=desktop_confine(_speaker, False))
                if kin_note:
                    _notes.append(kin_note)
                if human_note and self._room_shows("block_actions"):
                    self.chat_display.note(human_note)
                _read = turn_steering.read_gesture_note(
                    _speaker, reply_to_save, _tools, _turn_steps,
                    shared_this_turn=bool(
                        getattr(self, "_room_shared_this_turn", False)))
                if _read:
                    _notes.append(_read)
                # A ```manual block asks for part of the kin manual, and a
                # ```to:Name block writes to another kin (reply_actions; here
                # too since 22 Dec 2026). Only a real block: a reply that
                # opens "Kimi," in a room is talking to Kimi in the room.
                import kin_mail
                import reply_actions
                from kin_persistence import proactive_on_for
                _mail = (bool(kin_mail.FENCE_RE.search(reply_to_save))
                         and "message_kin" in proactive_on_for(
                             load_agent_config(_speaker) or {}))
                _lines = []
                _more, _ = reply_actions.after_reply(
                    _speaker, reply_to_save, kin_mail_ok=_mail,
                    prompted=not getattr(self, "_room_auto_mode", False),
                    shown=_lines)
                _notes.extend(_more)
                # Told to the person too, as on every surface (23 Nov 2026).
                if _lines and self._room_shows("block_actions"):
                    self.chat_display.note("\n".join(_lines))
            for _n in _notes:
                self.room_conversation.append({
                    "role": "system", "content": _n, "ts": ts,
                    "speaker": _speaker})
        except Exception as e:
            append_failure_log("save_failures.log", self.current_room or "?",
                               "room turn steering", e)
        # Clear stashed pending tool history so it doesn't carry into
        # the next kin's turn.
        self._pending_room_tool_history = []
        try:
            save_room_conversation(self.current_room, self.room_conversation)
        except Exception as e:
            # Was silently swallowed — exact parallel to the Telegram
            # bug we just fixed. A kin's room turn could be appended to
            # in-memory state and rendered to the UI, but never reach
            # disk, with no log entry to find out why. Logging it now.
            append_failure_log(
                "save_failures.log",
                self.current_room or "?",
                f"save_room_conversation (kin={self._current_room_speaker})",
                e,
            )
        self._sync_message_list()

        # Audible "reply complete" cue — high tone, slightly longer
        self._chime("done")

        # Memory: tally this kin's room-scope messages, the way
        # _on_stream_done does for "desktop". This is the wire that was
        # missing until 2026-07-16 — every other part (staging, the
        # per-(kin, scope) counters, the nightly tending cron that
        # already reads every staging file it finds) was built and
        # running; the room just wasn't attached to any of it, so
        # nothing that happened in a room ever reached a kin's memory.
        # See docs/design/room-memory.md.
        #
        # Gated on the room's opt-in flag, and gated per SPEAKER: each
        # member counts its own turns toward its own cadence, and
        # distills its own slice. Runs after the save above so the
        # worker's disk read sees this turn.
        speaker = self._current_room_speaker
        if speaker and self.room_cfg.get("distill_to_memory", False):
            room_scope = self._distill_scope_for_room(self.current_room)
            key = (speaker, room_scope)
            self._messages_since_distill[key] = (
                self._messages_since_distill.get(key, 0) + 1
            )
            dlg = self._dialog_for(speaker)
            if dlg is not None:
                try:
                    dlg._refresh_chat_counters_display()
                except Exception:
                    pass
            wx.CallAfter(
                self._maybe_auto_distill, speaker, scope_key=room_scope)

        # The kin compacts its own history in this room once it's past its
        # mark (1 Dec 2026), as everywhere else.
        if speaker:
            self._room_maybe_kin_led(speaker)

        self._room_round_index += 1
        # A park move in the reply runs, and the kin goes on with its turn in
        # the park until it's done; then the next kin speaks. Brief pause between turns so the UI has room to breathe.
        if not self._room_park_move(speaker, reply_to_save):
            wx.CallLater(150, self._run_next_kin_in_round)

    def _room_park_move(self, speaker, reply):
        """Play this room kin's park turn, if it plays its park from chat
        (12 Nov 2026; a move used to sit there as words): run what's in its
        reply, show it what happened, and let it go on until it stops or its
        own "park moves" setting is reached, as in the main window
        (park_keeper.play_turn).

        It was one move until 22 Dec 2026, the rule for a Telegram group with
        strangers in it. A room is the person and their own kin, and one move
        there meant a kin could look and then not act. The person: "how come
        kin don't take multiple moves per turn in a room at least? In chat it
        works."

        Off the UI thread; the next kin waits. Returns True when it took over
        moving the round on, False when there was nothing to run."""
        try:
            import park_keeper
            if park_keeper.kin_park_mode(speaker) not in ("chat", "keeper"):
                return False
            if not park_keeper.extract_command(reply or ""):
                return False
            from tools import get_game
            host = get_game("tff")
            if host is None:
                return False
        except Exception:
            return False
        room, gen = self.current_room, getattr(self, "_stream_id", None)
        ctx = dict(getattr(self, "_room_park_continuation", None) or {})
        self._room_park_continuation = None
        can_ask = bool(ctx.get("model")) and ctx.get("gen") == gen \
            and ctx.get("kin") == speaker
        msgs = list(ctx.get("messages") or [])
        msgs.append({"role": "assistant", "content": reply})

        def stopped():
            # Stop, a new message or leaving the room all end it.
            return (bool(self._closing) or room != self.current_room
                    or gen != getattr(self, "_stream_id", None)
                    or not getattr(self, "_room_active", False))

        def run_move(text):
            if stopped():
                return False
            cmd, res = park_keeper.route_reply(
                text, lambda c, s="": host.run(speaker, c, say=s),
                moves_max=park_keeper.kin_park_moves(speaker))
            if not res:
                return False
            try:
                kin_res = host.decorate(speaker, cmd, res)
            except Exception:
                kin_res = res
            note = (load_app_prompt("park_result_single", speaker)
                    .replace("{command}", str(cmd))
                    .replace("{result}", str(kin_res)))
            msgs.append({"role": "system", "content": note})
            wx.CallAfter(self._room_park_show, room, speaker, "🌳 " + res, note)
            return True

        def ask():
            if stopped():
                return ""
            r = llm_backend.chat_collect(
                ctx["model"], msgs, options=ctx.get("options"),
                should_stop=stopped,
                show_thinking=bool(ctx.get("show_thinking")),
                cache=ctx.get("cache"), cache_ttl=ctx.get("cache_ttl", "auto"),
                openrouter_provider=ctx.get("openrouter_provider"),
                max_context_tokens=ctx.get("max_ctx_tokens"),
                kin_name=speaker, surface="room-park",
                ollama_host=resolve_kin_ollama_host(
                    (load_agent_config(speaker) or {}).get(
                        "ollama_host_name", "")))
            if getattr(r, "stopped", False) or stopped():
                return ""
            words, _t = extract_inline_thinking(
                getattr(r, "content", "") or "", "")
            words = clean_kin_reply(
                words, speaker, known_speakers=ctx.get("names") or ())[0].strip()
            if words:
                msgs.append({"role": "assistant", "content": words})
                wx.CallAfter(self._room_park_says, room, speaker,
                             ctx["model"], words)
            return words

        def worker():
            try:
                ok, why = host.reachable(speaker)
                if not ok:
                    host.log_unreachable(speaker, why, "room")
                    wx.CallAfter(
                        self._room_park_show, room, speaker,
                        "🌳 The park isn't reachable right now, so that "
                        "move didn't run and nothing was changed.", "")
                else:
                    result = park_keeper.play_turn(
                        speaker, reply, run_move=run_move,
                        ask=ask if can_ask else None,
                        awaiting=lambda: host.awaiting_answer(speaker),
                        cancelled=stopped)
                    if result.spent_allowance:
                        spent = load_app_prompt(
                            "park_moves_spent", speaker).replace(
                                "{moves}", str(result.moves))
                        wx.CallAfter(self._room_park_show, room, speaker,
                                     spent, spent)
            except Exception as e:
                append_failure_log("save_failures.log", room or "?",
                                   f"room park move ({speaker})", e)
            wx.CallAfter(self._room_park_done, room, gen)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _room_park_save(self, room, row):
        self.room_conversation.append(row)
        try:
            save_room_conversation(room, self.room_conversation)
        except Exception as e:
            append_failure_log("save_failures.log", room or "?",
                               "save_room_conversation (park)", e)

    def _room_park_show(self, room, speaker, shown, note):
        """What a move did: for the person, and the kin's own copy, read back
        to it alone. Kept even if it was stopped meanwhile: it happened."""
        if self._closing or room != self.current_room:
            return
        if shown and self._room_shows("block_actions"):
            self.chat_display.note(shown)
        if note:
            self._room_park_save(room, {
                "role": "system", "content": note, "ts": now_iso(),
                "speaker": speaker})

    def _room_park_says(self, room, speaker, model, words):
        """What the kin says between moves, said to the whole room."""
        if self._closing or room != self.current_room:
            return
        self._append_block_header(speaker, datetime.datetime.now())
        self.chat_display.AppendText(words)
        self.chat_display.finish()
        row = {"role": "assistant", "content": words, "ts": now_iso(),
               "speaker": speaker, "model": model}
        self._room_park_save(room, row)
        self._room_share_out(row)
        self._sync_message_list()

    def _room_park_done(self, room, gen):
        if self._closing or room != self.current_room:
            return
        if (getattr(self, "_room_active", False)
                and gen == getattr(self, "_stream_id", None)):
            wx.CallLater(150, self._run_next_kin_in_round)

    def _on_room_kin_error(self, gen, msg):
        if gen != self._stream_id:
            return
        # Cancel the watchdog timer — error was surfaced cleanly, no
        # hang-recovery needed.
        self._cancel_stream_watchdog_timer()
        self._room_show_words(final=True)   # what hasn't been shown yet
        self._stream_buf = ""
        self._think_buf = ""
        self._streaming = False
        self._room_painted, self._room_said_before = "", []
        self._paint_cursor = 0
        speaker = self._current_room_speaker
        self.chat_display.note(f"[error from {speaker}: {msg}]")
        # Same as the desktop and the apps: kept on disk, and said in plain
        # words. Rooms used to show only the raw text and keep no record
        # (audit, 21 Nov 2026).
        append_failure_log("room_failures.log", self.current_room or "?",
                           f"reply kin={speaker}", msg)
        try:
            from chat_helpers import humanize_error
            self._set_status(humanize_error(msg, kin=speaker), speak=True)
        except Exception:
            pass
        self._room_round_index += 1
        wx.CallLater(150, self._run_next_kin_in_round)

    def _finish_round(self):
        self._room_active = False
        self._streaming = False
        self._room_round_count += 1
        self._room_paused = True

        self.send_btn.Enable()
        self.stop_btn.Disable()
        self.continue_btn.Enable(True)
        self._refresh_continue_button()
        self._update_round_label()

        cap = self.room_cfg.get("max_auto_rounds", 10)
        if self._room_auto_mode:
            self._room_auto_count += 1
            if cap and self._room_auto_count >= cap:      # 0 = never
                self._room_auto_mode = False
                self.auto_check.SetValue(False)
                if self._auto_timer is not None:
                    self._auto_timer.Stop()
                self._set_status(f"Auto mode hit cap of {cap} rounds. Hit Continue to keep going.")
                self._update_round_label()
                return
            idle_min = self._room_idle_too_long()
            if idle_min:
                self._room_auto_mode = False
                self.auto_check.SetValue(False)
                self._set_status(f"Auto mode paused — {idle_min} min of inactivity.")
                self._update_round_label()
                return
            # Schedule next round
            # What actually stops it: Stop is disabled here and typing alone
            # doesn't (accuracy audit, 24 Nov 2026).
            self._set_status("Next round in 1.5 seconds. Untick Auto-continue "
                             "rounds, or send a message, to stop it.")
            wx.CallLater(1500, self._auto_continue_if_still_on)
        else:
            self._set_status(f"Round {self._room_round_count} complete. Continue or type to send.")

    def _auto_continue_if_still_on(self):
        if (
            self.current_room is not None
            and self._room_auto_mode
            and self._room_paused
            and not self._room_active
        ):
            self._on_continue(None)
