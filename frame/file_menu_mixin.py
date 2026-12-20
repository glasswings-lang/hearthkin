"""FileMenuMixin — extracted from hearthkin.pyw (2026-07 modularisation).

One cohesive slice of the Hearthkin frame's behavior. Mixed into the
Hearthkin(wx.Frame) class in hearthkin.pyw; every method here runs with
the frame as `self`. Moved verbatim — no logic changed.
"""
from frame_shared import (
    CONVOS_DIR, Path, _clean_chat_message, agent_dir, append_failure_log,
    atomic_write_text, datetime, json, load_agent_config, now_iso, nvda_speak,
    save_agent_conversation, save_room_conversation, strip_model_annotation, wx,
)


COMPACT_KEEP_MESSAGES = 6


class FileMenuMixin:

    # --- Compacting a conversation (12 Nov 2026) --- #
    #
    # Chat -> Compact this conversation (Ctrl+Shift+K). The kin is asked, in
    # an ordinary message with no tools (so every kin can answer), to write
    # itself a note; the person reads it, can edit it or have it written
    # again; then a marker holding the note goes into the conversation and
    # from then on the kin is sent the note, the last few messages and what
    # follows (chat_helpers.view_after_compaction). Nothing is deleted, and
    # the summarizer carries on over the whole history, which is why this is
    # a marker and not a wipe.

    def _on_compact(self, event):
        if self.current_room is not None:
            # A room compacts one kin at a time, each its own note
            # (rooms_mixin._room_compact_start, 21 Nov 2026).
            if self._streaming or getattr(self, "_compact_busy", False):
                self._compact_say("Wait for the reply to finish, then "
                                  "compact.")
                return
            self._room_compact_start()
            return
        if not self.current_agent or not self.conversation:
            self._compact_say("There's no conversation to compact yet.")
            return
        if self._streaming or getattr(self, "_compact_busy", False):
            self._compact_say("Wait for the reply to finish, then compact.")
            return
        self._compact_ask()

    def _compact_say(self, text):
        self._set_status(text)
        try:
            nvda_speak(text)
        except Exception:
            pass

    def _compact_user_name(self):
        return ((self.config.get("user_name", "") or "").strip()
                or "the person you talk with")

    def _compact_messages(self, kin):
        """What the kin is sent when asked for its note: its soul and memory,
        the conversation as it is now sent, and the request. No tools."""
        from frame_shared import (build_system_prompt, load_app_prompt,
                                  load_memory, load_soul)
        from chat_helpers import view_after_compaction
        sys_content = build_system_prompt(
            load_soul(kin) or "", load_memory(kin) or "",
            enabled_tools=[], kin_name=kin)
        keep_window = int((self.agent_cfg or {}).get("tool_history_keep", 5)
                          or 0)
        history = []
        for m in self._compact_tool_history(
                view_after_compaction(self._private_view(self.conversation)),
                keep_window):
            e = self._history_entry_for_model(m)
            if e is not None:
                history.append(e)
        from kin_persistence import compact_request_text
        ask = compact_request_text(kin, self._compact_user_name())
        return ([{"role": "system", "content": sys_content}] + history
                + [{"role": "user", "content": ask}])

    def _compact_ask(self):
        import threading
        from frame_shared import (_num_ctx_of, extract_inline_thinking,
                                  llm_backend, resolve_kin_ollama_host)
        kin = self.current_agent
        cfg = dict(self.agent_cfg or load_agent_config(kin) or {})
        try:
            messages = self._compact_messages(kin)
        except Exception as e:
            self._compact_say(f"Couldn't ask {kin} for a note: {e}. "
                              "Nothing was changed.")
            return
        self._compact_busy = True
        self._compact_say(f"Asking {kin} to write its note. This can take a "
                          "moment.")

        from chat_helpers import compact_options

        def worker():
            note, err = "", None
            try:
                result = llm_backend.chat(
                    strip_model_annotation(str(cfg.get("model", "") or "")),
                    messages,
                    options=compact_options({
                        "temperature": cfg.get("temperature", 0.8),
                        "top_p": cfg.get("top_p", 0.9),
                        "num_ctx": _num_ctx_of(cfg),
                    }, cfg),
                    stream=False, cache=bool(cfg.get("cache", True)),
                    cache_ttl=str(cfg.get("cache_ttl", "auto")),
                    max_context_tokens=max(512, _num_ctx_of(cfg) - 2000),
                    kin_name=kin, surface="compact",
                    ollama_host=resolve_kin_ollama_host(
                        cfg.get("ollama_host_name", "")))
                note, _ = extract_inline_thinking(
                    getattr(result, "content", "") or "",
                    getattr(result, "thinking", "") or "")
                note = (note or "").strip()
            except Exception as e:
                err = str(e)
            wx.CallAfter(self._compact_show, kin, note, err)

        threading.Thread(target=worker, daemon=True).start()

    def _compact_show(self, kin, note, err=None):
        self._compact_busy = False
        if kin != self.current_agent:
            self._compact_say(f"You moved away from {kin}, so nothing was "
                              "compacted.")
            return
        if err or not note:
            self._compact_say(
                f"{kin} didn't write a note"
                + (f" ({err})" if err else "")
                + ". Nothing was changed; you can try again.")
            return
        from dialogs.compact import CompactDialog
        dlg = CompactDialog(self, kin, note, keep=self._compact_keep())
        r = dlg.ShowModal()
        text = dlg.get_note()
        dlg.Destroy()
        if r == wx.ID_RETRY:
            self._compact_ask()
            return
        if r != wx.ID_OK or not text:
            self._compact_say("Not compacted. Nothing was changed.")
            return
        self._apply_compaction(kin, text)

    def _compact_keep(self):
        from chat_helpers import compact_keep_count
        return compact_keep_count(self.agent_cfg)

    def _apply_compaction(self, kin, note):
        from frame_shared import load_app_prompt
        from chat_helpers import compact_marker, compact_sent_words
        keep = self._compact_keep()
        preface = load_app_prompt("compact_marker", kin).replace(
            "{user}", self._compact_user_name())
        before, before_file = list(self.conversation), getattr(self, "current_convo_file", None)
        self.conversation.append(
            compact_marker(note, keep, ts=now_iso(),
                           preface=preface, kin=kin))
        self._persist_current_conversation()
        from frame.chat_stream_mixin import put_back_if_unsaved
        if put_back_if_unsaved(self, before, before_file, "compact"):
            return
        from kin_persistence import save_compaction_note
        save_compaction_note(kin, note)
        try:
            self._render_conversation()
        except Exception:
            pass
        self._update_token_display()
        self._compact_say(
            f"Compacted. From now on {kin} is sent {compact_sent_words(keep)}. "
            "Nothing was deleted.")

    def _maybe_hint_compact(self):
        """After a reply in the main window: once the conversation is as full
        as the kin's 'Tell me when the conversation is this % full' setting
        says, say so, once, with how to compact. Never compacts by itself."""
        try:
            kin = self.current_agent
            if not kin or self.current_room is not None:
                return
            cfg = self.agent_cfg or {}
            try:
                at = int(cfg.get("compact_hint_pct", 70) or 0)
            except (TypeError, ValueError):
                at = 0
            if at <= 0:
                return
            # Kin-led compaction switched on: the kin keeps what matters and
            # compacts for itself, in the background, instead of the person
            # being told to (1 Dec 2026). See
            # hearthkin_cron.start_live_kin_led_compaction.
            import hearthkin_cron
            if hearthkin_cron.start_live_kin_led_compaction(
                    kin, cfg,
                    on_done=lambda line: wx.CallAfter(self._compact_say,
                                                      line)):
                self._compact_say(
                    f"{kin}'s conversation is past {at} percent full, so "
                    f"{kin} is keeping what matters and compacting, in the "
                    f"background. You'll be told when it's done.")
                return
            from chat_helpers import compact_hint
            text = compact_hint(
                kin, cfg, "desktop",
                "You can compact it: Chat menu, Compact this conversation, "
                "Control Shift K.")
            if text:
                self._compact_say(text)
        except Exception:
            pass

    # --- File ops --- #

    def _on_new(self, event):
        if self.current_room is not None:
            self._set_status("Rooms persist their own history. Use 'Clear chat' to wipe a room.")
            return
        kin = self.current_agent or "this kin"
        if self.conversation:
            dlg = wx.MessageDialog(
                self,
                f"Start fresh with {kin}? A copy of the current conversation "
                f"is kept first, in {kin}'s backups, in the cleared folder "
                f"(File, Restore a kin's history brings it back), then it's "
                f"cleared. {kin}'s memory and soul are untouched.",
                "New conversation",
                wx.YES_NO | wx.CANCEL | wx.NO_DEFAULT | wx.ICON_WARNING,
            )
            r = dlg.ShowModal()
            dlg.Destroy()
            if r != wx.ID_YES:
                return
        # One copy, the standard one (24 Nov 2026): emptying the conversation
        # keeps it in the kin's backups/cleared, one message per line, and
        # refuses if it can't (keep_copy_before_big_rewrite). This used to
        # write its own differently shaped copy into the shared conversations
        # folder as well, and the message named the wrong folder.
        import kin_persistence as _kp
        _kp.LAST_COPY.pop(self.current_agent, None)
        had = bool(self.conversation)
        before, before_file = list(self.conversation), getattr(self, "current_convo_file", None)
        self.conversation.clear()
        self.chat_display.Clear()
        self.current_convo_file = None
        self._persist_current_conversation()
        from frame.chat_stream_mixin import put_back_if_unsaved
        if put_back_if_unsaved(self, before, before_file,
                               "start a new conversation"):
            return
        self._update_token_display()
        copy = _kp.LAST_COPY.get(self.current_agent)
        if had:
            self._set_status(
                "New conversation started. The old one is kept"
                + (f" as {copy.name}" if copy else "")
                + f", in {kin}'s backups, in the cleared folder (to bring it "
                f"back: File, Restore a kin's history). Memory and soul "
                f"untouched.")
        else:
            self._set_status("New conversation started.")

    def _on_open(self, event):
        if self.current_room is not None:
            self._set_status("Open is for single-kin conversations. Switch to a kin first.")
            return
        dlg = wx.FileDialog(self, "Open conversation", str(CONVOS_DIR),
                            wildcard="JSON files (*.json)|*.json|All files (*.*)|*.*",
                            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        if dlg.ShowModal() == wx.ID_OK:
            path = Path(dlg.GetPath())
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                raw = data.get("messages", [])
                cleaned = []
                for m in raw:
                    entry = _clean_chat_message(m)
                    if entry is not None:
                        cleaned.append(entry)
                # Loading a snapshot REPLACES the kin's current
                # conversation on disk. Confirm so a casual "let me peek
                # at March" doesn't wipe a long live conversation.
                confirm = wx.MessageDialog(
                    self,
                    f"Loading this snapshot will REPLACE "
                    f"{self.current_agent}'s current conversation with "
                    f"its contents ({len(cleaned)} message"
                    f"{'s' if len(cleaned) != 1 else ''}). "
                    f"A copy of the current conversation is kept first, "
                    f"in the kin's backups, in the cleared folder."
                    f"\n\nContinue?",
                    "Replace conversation?",
                    wx.YES_NO | wx.CANCEL | wx.NO_DEFAULT | wx.ICON_WARNING,
                )
                r = confirm.ShowModal()
                confirm.Destroy()
                if r != wx.ID_YES:
                    self._set_status("Open cancelled.")
                    dlg.Destroy()
                    return
                # Force-rewrite kin's main conversation.jsonl to match
                # the snapshot FIRST; only adopt the snapshot as live
                # state once the write succeeded. Without this the next
                # auto-persist call uses the stale _persisted_msg_count
                # from the prior load — appending the snapshot tail on
                # top of the old conversation, or fragment-shrinking it.
                # Either way produces a corrupt hybrid file (audit H1);
                # assigning state before the write recreated the same
                # hybrid on a write failure (audit L-B20).
                # The copy the box above promised, always: the save's own
                # copy only fires when a lot is dropped, so opening a
                # snapshot close to the current one made none (accuracy
                # audit, 24 Nov 2026). No copy, nothing replaced.
                from kin_persistence import (keep_cleared_copy,
                                             load_agent_conversation)
                _now = list(load_agent_conversation(self.current_agent) or [])
                if _now:
                    try:
                        keep_cleared_copy(self.current_agent,
                                          "before-open", _now)
                    except Exception:
                        self._set_status(
                            "Open cancelled: a copy of the current "
                            "conversation couldn't be kept first, so "
                            "nothing was replaced.")
                        dlg.Destroy()
                        return
                save_agent_conversation(self.current_agent, cleaned)
                self.conversation = cleaned
                self.current_convo_file = path
                self._persisted_msg_count = len(self.conversation)
                self._conversation_mtime_seen = (
                    self._stat_conversation_mtime(self.current_agent)
                )
                # Recompute render window so a longer snapshot doesn't
                # paint only the prior window slice (audit H2).
                window_cfg = int(
                    self.config.get("chat_history_window", 200) or 0
                )
                if window_cfg <= 0:
                    self._render_window = len(self.conversation)
                else:
                    self._render_window = min(
                        window_cfg, len(self.conversation),
                    )
                self._render_conversation()
                try:
                    self._refresh_load_older_button()
                except Exception:
                    pass
                self._update_token_display()
                self._set_status(f"Loaded {path.name} (now the active conversation)")
            except Exception as e:
                wx.MessageBox(f"Failed to load: {e}", "Error", wx.OK | wx.ICON_ERROR)
        dlg.Destroy()

    def _on_save(self, event):
        if self.current_room is not None:
            try:
                save_room_conversation(self.current_room, self.room_conversation)
            except Exception as e:
                append_failure_log(
                    "save_failures.log",
                    self.current_room or "?",
                    "save_room_conversation (manual save)",
                    e,
                )
            self._set_status("Room conversation auto-saves; export to markdown via File menu.")
            return
        self._save_conversation_interactive()

    def _save_conversation_interactive(self):
        """Ctrl+S / File→Save handler. Default for a kin is "already
        auto-saved" — every reply has already been written to the kin's
        auto-persist file. We surface that fact instead of silently
        opening a file dialog and giving the false impression that
        nothing has been saved.

        The user can still create a separate named snapshot by answering
        Yes in the dialog — that path keeps the old behavior (file
        picker, _write_convo, current_convo_file linkage so subsequent
        auto-saves also write to the snapshot)."""
        if not self.conversation:
            wx.MessageBox("Nothing to save yet.", "Save", wx.OK)
            return False
        # If the user already created or opened a snapshot file, the
        # auto-persist + snapshot are kept in sync by
        # _persist_current_conversation — no need to bother them on Ctrl+S.
        if self.current_convo_file:
            self._set_status(
                f"Already auto-saved to {self.current_convo_file.name} "
                f"and the kin's auto-persist file."
            )
            return True
        # No snapshot exists. Tell the user where their data actually is,
        # and offer to make a separate named snapshot if they want one.
        auto_path = agent_dir(self.current_agent) / "conversation.jsonl" \
            if self.current_agent else None
        msg = (
            "This conversation is auto-saved after every reply.\n\n"
            f"Auto-save location:\n{auto_path}\n\n"
            "When you reopen this kin, hearthkin loads from that file — "
            "you don't need to save manually. It's already done.\n\n"
            "Want to also save a separate snapshot to a named file? Useful "
            "for keeping a frozen copy of this conversation, or moving it "
            "outside the kin's directory."
        )
        dlg = wx.MessageDialog(
            self, msg,
            "Already auto-saved",
            wx.YES_NO | wx.CANCEL | wx.NO_DEFAULT | wx.ICON_INFORMATION,
        )
        r = dlg.ShowModal()
        dlg.Destroy()
        if r != wx.ID_YES:
            self._set_status("Conversation is auto-saved — nothing to do.")
            return True
        # User wants a separate snapshot. Open the file picker.
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        agent_slug = self.current_agent or "unknown"
        file_dlg = wx.FileDialog(
            self, "Save snapshot to a named file", str(CONVOS_DIR),
            defaultFile=f"convo_{agent_slug}_{stamp}.json",
            wildcard="JSON files (*.json)|*.json",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        )
        ok = False
        if file_dlg.ShowModal() == wx.ID_OK:
            path = Path(file_dlg.GetPath())
            self._write_convo(path)
            self.current_convo_file = path
            ok = True
        file_dlg.Destroy()
        return ok

    def _write_convo(self, path):
        data = {
            "agent": self.current_agent,
            "model": self._current_chat_model_clean(),
            "saved_at": now_iso(),
            "messages": self.conversation,
        }
        try:
            atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False))
        except Exception as e:
            append_failure_log(
                "save_failures.log", self.current_agent, f"manual:{path.name}", e,
            )
            wx.MessageBox(
                f"Could not save to {path}:\n\n{e}\n\n"
                f"See logs/save_failures.log for the full record.",
                "Save failed", wx.OK | wx.ICON_ERROR,
            )
            return
        self._set_status(f"Saved: {path.name}")

    def _on_export_md(self, event):
        if self.current_room is not None:
            self._export_room_md()
            return
        if not self.conversation:
            wx.MessageBox("Nothing to export yet.", "Export", wx.OK)
            return
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        agent_slug = self.current_agent or "unknown"
        dlg = wx.FileDialog(self, "Export as markdown", str(CONVOS_DIR),
                            defaultFile=f"convo_{agent_slug}_{stamp}.md",
                            wildcard="Markdown (*.md)|*.md",
                            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT)
        if dlg.ShowModal() == wx.ID_OK:
            path = Path(dlg.GetPath())
            lines = [f"# Conversation with {agent_slug}", ""]
            lines.append(f"_Model:_ `{self._current_chat_model_clean()}`")
            lines.append(f"_Saved:_ {now_iso()}")
            lines.append("")
            for m in self.conversation:
                role_raw = m.get("role")
                # Tool round-trip turns aren't human-conversational. Skip
                # them in the markdown export so the doc reads as a clean
                # back-and-forth. Tool actions are still recoverable from
                # conversation.json if anyone needs forensics.
                if role_raw == "tool":
                    continue
                content = m.get("content")
                if role_raw == "assistant" and not isinstance(content, str):
                    continue
                role = "You" if role_raw == "user" else (self.current_agent or "Model")
                ts = m.get("ts", "")
                ts_obj = None
                try:
                    ts_obj = datetime.datetime.fromisoformat(ts) if ts else None
                except ValueError:
                    ts_obj = None
                tstr = f" · {ts_obj.strftime('%Y-%m-%d %H:%M')}" if ts_obj else ""
                lines.append(f"## {role}{tstr}")
                lines.append("")
                lines.append(content or "")
                lines.append("")
            atomic_write_text(path, "\n".join(lines))
            self._set_status(f"Exported: {path.name}")
        dlg.Destroy()

    def _export_room_md(self):
        if not self.room_conversation:
            wx.MessageBox("Nothing in this room yet.", "Export", wx.OK)
            return
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        room = self.current_room or "room"
        dlg = wx.FileDialog(self, "Export room as markdown", str(CONVOS_DIR),
                            defaultFile=f"room_{room}_{stamp}.md",
                            wildcard="Markdown (*.md)|*.md",
                            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT)
        if dlg.ShowModal() == wx.ID_OK:
            path = Path(dlg.GetPath())
            members = self.room_cfg.get("members", [])
            member_models = []
            for m in members:
                cfg = load_agent_config(m)
                member_models.append(f"- **{m}** — `{strip_model_annotation(cfg.get('model', '?'))}`")
            lines = [f"# Room: {room}", ""]
            lines.append(f"_Saved:_ {now_iso()}")
            lines.append("")
            lines.append("## Members")
            lines.append("")
            lines.extend(member_models)
            lines.append("")
            lines.append("---")
            lines.append("")
            for msg in self.room_conversation:
                speaker = msg.get("speaker") or ("You" if msg.get("role") == "user" else "Model")
                model = msg.get("model", "")
                ts = msg.get("ts", "")
                ts_obj = None
                try:
                    ts_obj = datetime.datetime.fromisoformat(ts) if ts else None
                except ValueError:
                    ts_obj = None
                tstr = f" · {ts_obj.strftime('%Y-%m-%d %H:%M')}" if ts_obj else ""
                model_str = f" · `{model}`" if model else ""
                lines.append(f"## {speaker}{tstr}{model_str}")
                lines.append("")
                lines.append(msg.get("content", ""))
                lines.append("")
            atomic_write_text(path, "\n".join(lines))
            self._set_status(f"Exported room: {path.name}")
        dlg.Destroy()

    def _on_restore_history(self, event):
        """File → Restore a kin's history… — bring a kin's OWN archived
        conversation.jsonl back (archived kin folder, rescued backup, a
        conversation cleaned up outside the app).

        Separate from Import on purpose: import writes markers and stamps
        `source: import:<label>`, which would relabel a kin's own past as
        carried-in seed history and lose where each turn came from. See
        dialogs/restore_history.py."""
        from dialogs.restore_history import RestoreHistoryDialog
        from importers import restore_from_files

        dlg = RestoreHistoryDialog(self)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            picked = dlg.result
        finally:
            dlg.Destroy()
        if not picked:
            return

        # One call with every file rather than a loop: restore_rows builds
        # its seen-set once and extends it as it walks the incoming rows,
        # so a single pass dedupes ACROSS the chosen files as well as
        # against the kin. A loop would let two archives that overlap EACH
        # OTHER both land — and overlapping archives is the normal case,
        # since that is what having several backups means.
        unreadable = []
        try:
            result = restore_from_files(
                picked.get("paths") or [picked["path"]], picked["kin"],
                mode=picked["mode"], report=unreadable,
            )
        except Exception as e:  # noqa: BLE001
            wx.MessageBox(f"Couldn't restore that history:\n\n{e}",
                          "Restore failed", wx.OK | wx.ICON_ERROR, self)
            return

        kin = result["kin"]

        # A restore rewrites conversation.jsonl underneath whatever the app
        # is holding. If this is the loaded kin, our in-memory list is now
        # stale and short — and chat_stream_mixin persists by writing
        # `self.conversation` back in full, so the very next turn would
        # save the pre-restore list straight over the restored file.
        # `_persisted_msg_count` and the mtime watermark are wrong too.
        # The background poller would notice eventually; a turn taken
        # before it ticks would not survive that wait. Reload now, so
        # there's no window at all.
        if getattr(self, "current_agent", None) == kin:
            try:
                self._load_agent(kin)
            except Exception:
                # Reload is belt-and-braces over the poller, not the only
                # safeguard — don't fail a completed restore over it.
                pass

        skipped = result.get("skipped_duplicates") or 0
        first = (result.get("first_ts") or "")[:10]
        last = (result.get("last_ts") or "")[:10]
        date_part = f" ({first} to {last})" if first and last else ""
        skip_part = f", {skipped} already there" if skipped else ""
        # Say what didn't make it. A file silently dropped from a
        # twenty-file restore is how an archive arrives incomplete with no
        # record of what is missing.
        miss_part = (f", {len(unreadable)} file"
                     f"{'s' if len(unreadable) != 1 else ''} skipped"
                     if unreadable else "")
        msg = (f"Restored {result['written']} turns to {kin}"
               f"{date_part}{skip_part}{miss_part}.")
        self._set_status(msg)
        try:
            nvda_speak(msg)
        except Exception:
            pass

    def _on_import_history(self, event):
        """File → Import history… — bring foreign chat history (Telegram
        archives, hand-authored seed history, more formats to come)
        into a kin's conversation.jsonl. See docs/design/history-import.md."""
        from dialogs.import_history import ImportHistoryDialog
        dlg = ImportHistoryDialog(self)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            result = dlg.result
        finally:
            dlg.Destroy()
        if not result:
            return

        kin = result["kin"]
        written = result["written"]
        dropped = result["dropped"]
        # If a new kin was created, refresh the agents listing so the
        # kin/room selector picks it up immediately.
        if result.get("created_kin"):
            try:
                self._populate_agents_list()
            except AttributeError:
                # Older selector populates on next interaction anyway;
                # don't fail the import over a refresh quirk.
                pass

        first = (result.get("first_ts") or "")[:10]
        last = (result.get("last_ts") or "")[:10]
        date_part = f" ({first} to {last})" if first and last else ""
        drop_part = f", {dropped} dropped" if dropped else ""
        skipped = result.get("skipped_duplicates") or 0
        skip_part = (f", {skipped} already there and skipped"
                     if skipped else "")
        msg = (
            f"Imported {written} turns into {kin}{date_part}{drop_part}"
            f"{skip_part}."
        )
        self._set_status(msg)
        try:
            nvda_speak(msg)
        except Exception:
            pass
