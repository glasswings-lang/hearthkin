# SPDX-License-Identifier: CC0-1.0

"""dialogs._shared — widgets and helpers used across multiple dialogs.

Currently:
  - `_IntField`: NVDA-friendly integer input widget that replaces
    wx.SpinCtrl across the dialogs package.
  - `rebuild_listbox`: rebuilds a wx.ListBox / wx.CheckListBox /
    wx.Choice in place, preserving the previous selection by stable
    key (preferred) or by previous index (fallback). Without this,
    every list refresh sends NVDA's focus back to the top — painful
    when adding or removing items in a long list of Telegram users,
    cron entries, etc.

  - `_SliderValueAccessible`: makes NVDA read a generation-parameter
    slider's value as its formatted decimal ("0.45") instead of the raw
    integer position ("45"). Used by any dialog with scaled float
    sliders (the per-kin sampling settings).

  - `TickList`: a list with a tick box beside each item that NVDA
    actually reads. Use it instead of wx.CheckListBox, always.

Kept in a leaf module so every dialog can `from ._shared import ...`
without circular pain.
"""

import wx


class TickList(wx.ListCtrl):
    """A list of names with a tick box beside each, that NVDA reads.

    wx.CheckListBox draws its own ticks, so a screen reader hears the names
    but never whether they're ticked — the "inconsistent announce" every
    workaround in this app was built around. It was never inconsistent: it
    was never there. This is the ordinary Windows list with checkboxes
    switched on, which says "checked" / "not checked" on every item and
    when Space flips one. Proven through MSAA and by ear, 23 October 2026.

    It takes the CheckListBox calls the dialogs already use, and sends the
    same EVT_CHECKLISTBOX (index in GetInt / GetSelection) when a PERSON
    ticks or unticks. Ticks the program makes send nothing, matching
    CheckListBox, so a dialog setting its initial ticks can't trip its own
    handlers."""

    def __init__(self, parent, title, choices=()):
        super().__init__(parent, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_NO_HEADER)
        self.InsertColumn(0, title)
        self.EnableCheckBoxes(True)
        self._quiet = False
        self.Bind(wx.EVT_LIST_ITEM_CHECKED, self._on_tick)
        self.Bind(wx.EVT_LIST_ITEM_UNCHECKED, self._on_tick)
        self.Bind(wx.EVT_SIZE, self._on_size)
        self.Set(list(choices))

    def _on_size(self, event):
        self.SetColumnWidth(0, max(self.GetClientSize().width - 4, 50))
        event.Skip()

    def _on_tick(self, event):
        if self._quiet:
            return
        out = wx.CommandEvent(wx.wxEVT_CHECKLISTBOX, self.GetId())
        out.SetEventObject(self)
        out.SetInt(event.GetIndex())
        self.GetEventHandler().ProcessEvent(out)

    def Set(self, names):
        """Replace every item. Ticks are cleared, as with CheckListBox."""
        self.Freeze()
        try:
            self.DeleteAllItems()
            for i, name in enumerate(names):
                self.InsertItem(i, str(name))
        finally:
            self.Thaw()
        # Something focused, so tabbing in says where you are.
        if names:
            self.SetSelection(0)

    SetItems = Set

    def GetItems(self):
        return [self.GetItemText(i) for i in range(self.GetItemCount())]

    def Clear(self):
        self.DeleteAllItems()

    def GetCount(self):
        return self.GetItemCount()

    def GetString(self, i):
        return self.GetItemText(i)

    def GetSelection(self):
        return self.GetFirstSelected()

    def SetSelection(self, i):
        self.Select(i)
        self.Focus(i)

    def IsChecked(self, i):
        return self.IsItemChecked(i)

    def Check(self, i, ticked=True):
        if self.IsItemChecked(i) == ticked:
            return
        self._quiet = True
        try:
            self.CheckItem(i, ticked)
        finally:
            self._quiet = False


class KinTicks:
    """Which kin something is for: a tick list, a button that ticks them all,
    and a note saying what ticking does. For wake-ups, heartbeats and parks
    (shared_kin). Made at the point in a window where Tab should reach it, then
    given to the sizer with add_to(). Nothing shows with fewer than `at_least`
    kin to tick.

    `rows` is [(kin, words after its name, ticked)]. The labels are given by each
    window, so its Alt letters can be read, and checked, in one place."""

    def __init__(self, parent, rows, label, all_label, hint, hint_name,
                 at_least=2):
        self.kin = [k for k, _w, _t in rows]
        self.label = wx.StaticText(parent, label=label)
        self.list = TickList(parent, "Kin this is for",
                             [k + (f" ({w})" if w else "") for k, w, _t in rows])
        for i, (_k, _w, ticked) in enumerate(rows):
            self.list.Check(i, ticked)
        self.list.SetMinSize((-1, 120))
        self.all_btn = wx.Button(parent, label=all_label)
        self.all_btn.Bind(wx.EVT_BUTTON, self._on_all)
        self.hint = wx.TextCtrl(
            parent, value=hint,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP
            | wx.TE_NO_VSCROLL)
        self.hint.SetName(hint_name)
        self.hint.SetMinSize((-1, 88))
        for w in (self.label, self.list, self.all_btn, self.hint):
            w.Show(len(rows) >= at_least)

    def _on_all(self, _event):
        for i in range(len(self.kin)):
            self.list.Check(i, True)
        self.list.SetFocus()

    def add_to(self, sizer):
        sizer.Add(self.label, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=8)
        sizer.Add(self.list,
                  flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)
        sizer.Add(self.all_btn, flag=wx.LEFT | wx.BOTTOM, border=8)
        sizer.Add(self.hint,
                  flag=wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, border=8)

    def ticked(self):
        return [k for i, k in enumerate(self.kin) if self.list.IsChecked(i)]


class _SliderValueAccessible(wx.Accessible):
    """Make NVDA read a generation-parameter slider's value as its
    formatted decimal ("0.45") instead of the raw integer position
    ("45"). wxMSW exposes a slider's value to NVDA as the underlying
    int, which doesn't match the value the user is setting — the old
    workaround was an extra nvda_speak of the decimal, but that produced
    a DOUBLED announcement (NVDA's native "45" plus the spoken "0.45").

    Overriding only accValue lets the native announcement carry the right
    text, so the redundant speech is dropped and the user hears exactly
    one thing per step. Every other property returns NOT_IMPLEMENTED, so
    role / name / state still come from the real control — we change only
    what the value reads as. Reads the slider live each time, so it's
    always current. If wx.Accessible isn't honored on a given setup, the
    worst case is NVDA falling back to the raw int ("45") — still a single
    reading, just less friendly — never silence."""

    def __init__(self, slider):
        super().__init__(slider)
        self._slider = slider

    def GetValue(self, childId):
        s = self._slider
        try:
            scale = getattr(s, "_scale", 1)
            fmt = getattr(s, "_fmt", ".2f")
            raw = s.GetValue()
            val = raw / scale if scale > 1 else raw
            txt = f"{val:{fmt}}" if scale > 1 else str(val)
            return (wx.ACC_OK, txt)
        except Exception:
            return (wx.ACC_NOT_IMPLEMENTED, "")


def rebuild_listbox(listbox, labels, *, keys=None, saved_key=None, saved_index=None):
    """Repaint a wx.ListBox-like control and re-select the previously
    selected entry by key when possible.

    Args:
        listbox: a control with a .Set(items) method that takes a list
            of strings (wx.ListBox, wx.CheckListBox, wx.Choice).
        labels: the new display strings to show.
        keys: parallel to `labels` — stable identifiers used to match
            `saved_key`. Optional; when None, key-based restoration is
            skipped and the helper falls back to `saved_index`.
        saved_key: the identifier that was selected before the rebuild.
            The caller is responsible for capturing this BEFORE this
            function is called (because the caller usually has to
            reset its own parallel key list during the rebuild
            anyway).
        saved_index: the previously selected index, used as a fallback
            when `saved_key` isn't found in the new `keys`. Clamped to
            the new length so a deletion at the end still lands you on
            the last item rather than nothing.

    Behavior:
        - Empty `labels`: just clears, no selection.
        - `saved_key` in `keys`: select that index.
        - Otherwise, clamp `saved_index` to the new range.
        - Otherwise (e.g. fresh dialog open with -1 selection), default
          to index 0 so something is highlighted for screen readers.

    For wx.CheckListBox the helper preserves the SELECTION cursor but
    NOT the per-item checked state — caller is responsible for
    re-checking entries from their source-of-truth membership list
    after this call returns.
    """
    listbox.Set(labels)
    if not labels:
        return

    new_idx = -1
    if saved_key is not None and keys is not None:
        try:
            new_idx = keys.index(saved_key)
        except ValueError:
            pass

    if new_idx < 0 and saved_index is not None and saved_index >= 0:
        new_idx = min(saved_index, len(labels) - 1)

    if new_idx < 0:
        new_idx = 0

    listbox.SetSelection(new_idx)


CONTEXT_PRESETS = (4096, 8192, 16384, 32768, 65536, 131072, 262144,
                   524288, 1048576)


def context_label(n):
    """'128K (131,072)' for a preset size; a plain number otherwise."""
    n = int(n)
    if n in CONTEXT_PRESETS:
        short = f"{n // 1048576}M" if n >= 1048576 else f"{n // 1024}K"
        return f"{short} ({n:,})"
    return str(n)


def parse_context_value(text):
    """A context size from what the person typed or picked: "131072",
    "131,072", "128K", "128k", "1M", or a preset's label "128K (131,072)".
    None when it isn't a size."""
    s = (text or "").strip()
    if "(" in s and s.endswith(")"):
        s = s[s.index("(") + 1:-1]
    s = s.replace(",", "").replace(" ", "").lower()
    if not s:
        return None
    mult = 1
    if s.endswith("k"):
        mult, s = 1024, s[:-1]
    elif s.endswith("m"):
        mult, s = 1048576, s[:-1]
    try:
        v = float(s) * mult
    except ValueError:
        return None
    return int(v) if v > 0 else None


class _ContextField(wx.ComboBox):
    """The context window: an editable combo box (27 Nov 2026). Arrow
    through the doublings, 4K to 1M, each with its real number, or type any
    size, in tokens or with K or M ("128K"). Only sizes the model can hold
    are offered. Same calls as _IntField (GetIntValue, SetIntValue,
    SetMaxValue, on_commit), so the window treats it the same. The person:
    "the amount of times that I've had to fucking calculate a context
    thing to stick in there."""

    def __init__(self, parent, *, value, min_val, max_val,
                 on_commit=None, size=wx.DefaultSize, name=""):
        self._min = int(min_val)
        self._max = int(max_val)
        clamped = max(self._min, min(self._max, int(value)))
        self._last_committed = clamped
        super().__init__(parent, value=self._label(clamped),
                         choices=self._choices(), size=size,
                         style=wx.CB_DROPDOWN | wx.TE_PROCESS_ENTER)
        if name:
            self.SetName(name)
        self._last_committed = clamped
        self._on_commit = on_commit
        # Each arrow press saves the size it lands on, the way Windows
        # dropdowns and Hearthkin's kin box work: what you hear is what's
        # set. The person chose this over an Enter gate (6 Dec 2026), on one
        # condition -- every box in Hearthkin the same: "it can't be one in
        # one place, one in the other."
        self.Bind(wx.EVT_COMBOBOX, self._commit)
        self.Bind(wx.EVT_TEXT_ENTER, self._commit)
        self.Bind(wx.EVT_KILL_FOCUS, self._on_kill_focus)
        self._sync_selection()

    def _label(self, n):
        return context_label(n)

    def _parse(self, text):
        return parse_context_value(text)

    def _choices(self):
        return [context_label(n) for n in CONTEXT_PRESETS
                if self._min <= n <= self._max]

    def _sync_selection(self):
        """Point the list at the size shown. A Windows combo box has no
        current item until the program sets one (Microsoft's "About Combo
        Boxes"), and this one never did: the text said 64K while the list
        pointed at nothing, NVDA landed on 32K, and the first arrow press
        went nowhere. Done every time the size changes, so the text and the
        list can't disagree."""
        try:
            idx = self.FindString(self._label(self._last_committed))
            if idx != wx.NOT_FOUND:
                self.SetSelection(idx)
        except Exception:
            pass

    def _on_kill_focus(self, event):
        self._commit(None)
        event.Skip()

    def _commit(self, _event):
        raw = self.GetValue()
        val = self._parse(raw)
        if val is None:
            val = self._last_committed
        val = max(self._min, min(self._max, val))
        shown = self._label(val)
        if shown != raw:
            self.ChangeValue(shown)
        if val != self._last_committed:
            self._last_committed = val
            if self._on_commit is not None:
                try:
                    self._on_commit(val)
                except Exception:
                    pass
        self._sync_selection()

    def GetIntValue(self):
        return self._last_committed

    def SetIntValue(self, val):
        val = max(self._min, min(self._max, int(val)))
        self._last_committed = val
        self.ChangeValue(self._label(val))
        self._sync_selection()

    def SetMaxValue(self, new_max):
        """New upper bound (the model's maximum). Rebuilds the list so only
        sizes the model holds are offered. If the value was above it, clamps
        it, saves that, and returns the new value; otherwise None."""
        self._max = int(new_max)
        current = self.GetValue()
        self.Set(self._choices())
        self.ChangeValue(current)
        self._sync_selection()
        if self._last_committed > self._max:
            self._last_committed = self._max
            self.ChangeValue(self._label(self._max))
            self._sync_selection()
            if self._on_commit is not None:
                try:
                    self._on_commit(self._max)
                except Exception:
                    pass
            return self._max
        return None

    def GetMaxValue(self):
        return self._max


HISTORY_PRESETS = (1024, 2048, 4096, 8192, 16384, 32768, 65536, 131072)
ALL_THAT_FITS = "All that fits"


def history_label(n):
    """'All that fits' for 0, '2K (2,048)' for a listed size, otherwise
    the plain number: the context box's labels."""
    n = int(n)
    if n == 0:
        return ALL_THAT_FITS
    if n in HISTORY_PRESETS:
        return f"{n // 1024}K ({n:,})"
    return context_label(n)


def parse_history_value(text):
    """A conversation size: 0 for "All that fits" (or "all", or 0), else
    whatever the context box takes. None when it isn't one."""
    s = (text or "").strip().casefold()
    if s in ("0", "all", ALL_THAT_FITS.casefold()):
        return 0
    return parse_context_value(text)


class _HistoryField(_ContextField):
    """How much recent conversation a heartbeat or wake-up brings, as the
    same combo box as the context window (7 Dec 2026): arrow through All
    that fits and the doublings from 1K, or type any size. A size typed
    earlier that isn't one of them (2500, the heartbeat's old default) is
    in the list too, in its place, so the list always has the size shown.
    It was a plain typing box in both windows. The person: "like the combo
    box, like every fucking where else"."""

    def __init__(self, parent, *, value, on_commit=None,
                 size=wx.DefaultSize, name=""):
        self._own = max(0, int(value or 0))
        super().__init__(parent, value=self._own, min_val=0,
                         max_val=CONTEXT_PRESETS[-1], on_commit=on_commit,
                         size=size, name=name)

    def _label(self, n):
        return history_label(n)

    def _parse(self, text):
        return parse_history_value(text)

    def _choices(self):
        sizes = set(HISTORY_PRESETS)
        if self._own:
            sizes.add(self._own)
        return [ALL_THAT_FITS] + [history_label(n) for n in sorted(sizes)]

    def _commit(self, _event):
        before = self.GetValue()
        val = self._parse(before)
        if val is not None and val not in HISTORY_PRESETS and val != self._own:
            self._own = max(0, min(self._max, val))
            self.Set(self._choices())
            self.ChangeValue(before)
        super()._commit(_event)


class _IntField(wx.TextCtrl):
    """A plain wx.TextCtrl that accepts integer input — with optional
    commas and whitespace — and validates / clamps to a range on blur
    or Enter. Replaces wx.SpinCtrl across this module for two reasons:

    1. SpinCtrl on Windows uses the native EDIT control's ES_NUMBER
       style, which blocks paste of any string containing non-digits
       at the OS level. Users naturally copy numbers from the human-
       readable displays elsewhere in the app ("Model max: 131,072
       tokens") and the comma in the pasted string is rejected before
       wx even sees the event. Plain TextCtrl strips the formatting
       and parses cleanly.

    2. SpinCtrl's rapid arrow-key hold floods NVDA's announce queue
       (a project-wide rule documented in CLAUDE.md). The remaining
       SpinCtrls in this file predate that rule — converting them
       here is housekeeping that was already due.

    Behavior:
      - Initial value is rendered as a plain integer (no formatting).
        Display formatting (commas) belongs in read-only labels, not
        in an editable field where it would re-format mid-type.
      - On Enter or focus-loss, the field's text is read, has commas
        and whitespace stripped, parsed as int, clamped to [min,
        max], and rendered back canonically. If parsing fails, the
        last known good value is restored — so mistyping doesn't
        destroy the previous setting.
      - `on_commit(int)` fires once per validated value change.
        Compatible with the auto-save callback shape the old
        SpinCtrl EVT_SPINCTRL handlers used.
      - `GetIntValue()` / `SetIntValue(int)` provide the equivalent
        of SpinCtrl.GetValue() / SetValue() for callers that need
        programmatic access.
    """

    def __init__(self, parent, *, value, min_val, max_val,
                 on_commit=None, size=wx.DefaultSize, name=""):
        clamped = max(int(min_val), min(int(max_val), int(value)))
        super().__init__(
            parent,
            value=str(clamped),
            style=wx.TE_PROCESS_ENTER,
            size=size,
        )
        if name:
            self.SetName(name)
        self._min = int(min_val)
        self._max = int(max_val)
        self._last_committed = clamped
        self._on_commit = on_commit
        self.Bind(wx.EVT_TEXT_ENTER, self._commit)
        self.Bind(wx.EVT_KILL_FOCUS, self._on_kill_focus)

    def _on_kill_focus(self, event):
        self._commit(None)
        event.Skip()

    def _commit(self, _event):
        raw = self.GetValue()
        cleaned = raw.replace(",", "").replace(" ", "").strip()
        try:
            val = int(cleaned)
        except (TypeError, ValueError):
            val = self._last_committed
        asked, val = val, max(self._min, min(self._max, val))
        if asked != val:
            self._say_changed(asked, val)
        # Always rewrite the field to the canonical form so a sloppy
        # entry ("131,072 ") doesn't sit in the visible text.
        if str(val) != raw:
            self.ChangeValue(str(val))
        if val != self._last_committed:
            self._last_committed = val
            if self._on_commit is not None:
                try:
                    self._on_commit(val)
                except Exception:
                    pass

    def _say_changed(self, asked, got):
        """A number the box can't take is changed, and said: a typed 0 used
        to become 1 without a word (22 Dec 2026). After the focus has moved
        on, so the next control's name doesn't talk over it."""
        try:
            from audio import nvda_speak
            wx.CallAfter(nvda_speak, f"This box takes {self._min:,} to "
                                     f"{self._max:,}, so {asked:,} became "
                                     f"{got:,}.")
        except Exception:
            pass

    def GetIntValue(self):
        """Return the last validated int value. Prefer this over
        GetValue() in callers — GetValue() returns the raw textbox
        contents, which may be mid-edit and not yet validated."""
        return self._last_committed

    def SetIntValue(self, val):
        """Programmatically set the value. Clamped to range. Does
        NOT fire on_commit — that callback is for user-initiated
        changes only."""
        val = max(self._min, min(self._max, int(val)))
        self._last_committed = val
        self.ChangeValue(str(val))

    def SetMaxValue(self, new_max):
        """Update the upper bound. If the current value exceeds the
        new bound, clamp it down and fire on_commit (this IS a real
        change to persist — e.g. num_ctx ceiling dropping when the
        operator swaps to a smaller-context model). Returns the
        clamped value, or None if no clamping happened.

        Used by the per-kin num_ctx field to track the active
        model's declared max context — the global 1M ceiling exists
        to support models with that range, but setting num_ctx
        above the active model's declared cap either fails outright
        or bills extended-context premium pricing."""
        self._max = int(new_max)
        if self._last_committed > self._max:
            self._last_committed = self._max
            self.ChangeValue(str(self._max))
            if self._on_commit is not None:
                try:
                    self._on_commit(self._max)
                except Exception:
                    pass
            return self._max
        return None

    def GetMaxValue(self):
        """The current upper bound (may shift via SetMaxValue)."""
        return self._max
