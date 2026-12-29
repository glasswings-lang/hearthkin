"""Every size and time limit is a setting, and changing it changes what
happens (22 Dec 2026). They were numbers in the code nobody could reach.

Run: python tests/test_limits_are_settings.py
"""
import asyncio
import io
import os
import re
import sys
import tempfile
import types
from pathlib import Path

os.environ.setdefault("HEARTHKIN_HOME", tempfile.mkdtemp(prefix="hk-limits-"))
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app_limits as al  # noqa: E402
import kin_persistence as kp  # noqa: E402

FAILED = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        print("     ", str(detail)[:500])
        FAILED.append(name)


def put(**kw):
    cfg = kp.load_json(kp.CONFIG_FILE, kp.DEFAULT_CONFIG)
    for k in al.DEFAULTS:
        cfg.pop(k, None)
    cfg.update(kw)
    kp.CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    kp.atomic_write_json(kp.CONFIG_FILE, cfg)


KIN = "Birch"
kp.agent_dir(KIN).mkdir(parents=True, exist_ok=True)
ROWS = [r for _t, rows in al.GROUPS for r in rows]

# ── the settings themselves ────────────────────────────────────────
put()
check("with nothing set, each is its normal number",
      all(al.limit(k) == v for k, v in al.DEFAULTS.items()))
put(limit_picture_mb="junk", limit_exec_secs=-4, limit_web_mb=10 ** 9)
check("a broken number falls back or is brought into range",
      (al.limit("limit_picture_mb"), al.limit("limit_exec_secs"),
       al.limit("limit_web_mb")) == (8, 0, 100))
check("each is among the app's settings",
      all(k in kp.DEFAULT_CONFIG for k in al.DEFAULTS))
letters = [m.group(1).lower() for r in ROWS
           for m in [re.search(r"&(\w)", r[4])] if m] + ["c"]
check("each has its own Alt letter, none the Close button's",
      len(letters) == len(ROWS) + 1 == len(set(letters)), letters)
code = "".join(p.read_text(encoding="utf-8") for d in ("", "tools", "frame")
               for p in (ROOT / d).glob("*.py") if p.name != "app_limits.py")
check("each is used somewhere", all(f'"{k}"' in code or f"'{k}'" in code
                                    for k in al.DEFAULTS),
      [k for k in al.DEFAULTS if k not in code])

# ── each one does what it says ─────────────────────────────────────
PNG = b"\x89PNG\r\n\x1a\n"


def save(n):
    try:
        kp.save_attachment_bytes(KIN, PNG + os.urandom(16) + b"\0" * n,
                                 mime_type="image/png")
        return ""
    except ValueError as e:
        return str(e)


put(limit_picture_mb=1)
why = save(2 * 1024 * 1024)
check("a picture over the limit is refused, saying where to change it",
      "1 MB" in why and "Preferences" in why, why)
put(limit_picture_mb=0)
check("0 takes any picture", save(9 * 1024 * 1024) == "")

import reading_bridge as rb  # noqa: E402
text = b"One plain line here.\n" * 500
put(limit_attach_words_kb=1)
b1 = rb.build_attachment_context_block([("a.txt", text)], KIN)
put(limit_attach_words_kb=0)
b2 = rb.build_attachment_context_block([("a.txt", text)], KIN)
check("how much of a sent file is shown follows the setting",
      "beginning" in b1 and "beginning" not in b2, (b1[-300:], b2[-100:]))
put(limit_document_mb=1)
check("so does the biggest file",
      not rb.decode_attachment(b"x" * (2 * 1024 * 1024), "a.txt")[0]
      and rb.telegram_byte_cap() == 1024 * 1024)
put(limit_document_mb=500)
check("Telegram's own limit still holds", rb.telegram_byte_cap() == 20 << 20)

import tools._io as tio  # noqa: E402
note = kp.agent_dir(KIN) / "note.md"


def copies(n):
    for p in (kp.agent_dir(KIN) / "backups" / "files").glob("note.md*"):
        p.unlink()
    for i in range(n):
        note.write_text(f"v{i}", encoding="utf-8")
        tio.backup_file_before_change(note, KIN)
    return len(list((kp.agent_dir(KIN) / "backups" / "files").glob("note.md*")))


for n, want in ((2, 2), (0, 8)):
    put(limit_file_backups=n)
    got = copies(8)
    check(f"earlier copies kept, set to {n}: {want} of 8", got == want, got)

kp.save_voice_anchor(KIN, "word " * 4000)
put(limit_anchor_chars=500)
short = len(kp.load_voice_anchor(KIN))
put(limit_anchor_chars=0)
check("the voice anchor follows its setting, and 0 is all of it",
      short <= 500 and len(kp.load_voice_anchor(KIN)) > 19000)

import senses  # noqa: E402
put(limit_listen_secs=30, limit_listen_clips=6, limit_listen_clip_secs=10)
clips = senses.plan_clips(600)
check("listening uses the number and length of clips set",
      len(clips) == 6 and all(n == 10 for _s, n in clips), clips)
check("and the longest stretch", senses.plan_clips(600, 0, 400) == [(0.0, 30.0)])
put(limit_listen_secs=30, limit_listen_clips=60, limit_listen_clip_secs=60)
clips = senses.plan_clips(600)
check("clips that would overlap join, so nothing's sent twice",
      all(a[0] + a[1] < b[0] for a, b in zip(clips, clips[1:]))
      and clips[-1][0] + clips[-1][1] <= 600.01, clips)

import hearthkin_cron as hc  # noqa: E402
put(limit_compaction_wait_secs=7)
a = hc.live_compaction_wait_secs()
put(limit_compaction_wait_secs=0)
check("the wait for a compaction follows its setting",
      a == 7 and hc.live_compaction_wait_secs() == float("inf"))

from tools._read_ledger import ReadLedger  # noqa: E402
import tools.exec  # noqa: E402,F401
ex = sys.modules["tools.exec"]
seen = {}


def fake_run(argv, **kw):
    seen.update(kw)
    return types.SimpleNamespace(returncode=0, stdout="o" * 100_000, stderr="")


real_run, ex.subprocess.run = ex.subprocess.run, fake_run
led = ReadLedger()
put(limit_exec_secs=1200)
ex.exec("echo hi", timeout=5000, agent_name=KIN)
long_wait = seen["timeout"]
put(limit_exec_secs=0)
ex.exec("echo hi", timeout=5000, agent_name=KIN)
check("a command may run as long as the setting allows",
      long_wait == 1200 and seen["timeout"] == 5000)
led.result_cap = 0
all_of_it = ex.exec("echo hi", agent_name=KIN, read_ledger=led)
led.result_cap = 8000
cut = ex.exec("echo hi", agent_name=KIN, read_ledger=led)
check("a kin with no cap on tool results sees all a command printed",
      len(all_of_it) > 100_000 and "[truncated" in cut)
ex.subprocess.run = real_run

# ── a long web page can be read to its end ─────────────────────────
import tools.fetch_url  # noqa: E402,F401
fu = sys.modules["tools.fetch_url"]
page = "\n\n".join(f"Paragraph {i} about the tide and the shore." for i in range(900))


class Resp(io.BytesIO):
    headers = {"Content-Type": "text/plain"}


fu._is_disallowed_host = lambda h: False
fu._extract_trafilatura = lambda t, u: t
fu._OPENER = types.SimpleNamespace(open=lambda *a, **k: Resp(page.encode()))
put()
led = ReadLedger()
led.result_cap = 4000
at, seen_text, turns, biggest = 0, "", 0, 0
while turns < 50:
    out = fu.fetch_url("https://example.org/tide", start_char=at, read_ledger=led)
    biggest = max(biggest, len(out))
    seen_text += out
    turns += 1
    m = re.search(r"start_char=(\d+)", out)
    if not m:
        break
    at = int(m.group(1))
check("a long page is read to its end, part by part",
      turns > 5 and all(f"Paragraph {i} about" in seen_text for i in range(900)),
      turns)
check("and each part fits what the kin can take", biggest <= 4000, biggest)
led.result_cap = 0
check("a kin with no cap gets it all at once",
      "start_char" not in fu.fetch_url("https://example.org/tide", read_ledger=led))

# ── Discord says what it left out ──────────────────────────────────
import discord_bot as db  # noqa: E402
import llm_backend as lb  # noqa: E402
lb.model_supports_images = lambda m: True


class Att:
    content_type = "image/png"

    def __init__(self, i):
        self.filename, self.size = f"p{i}.png", 80
        self.data = PNG + os.urandom(64)

    async def read(self):
        return self.data


d = db.DiscordBot.__new__(db.DiscordBot)
d.agent_name = KIN
d.get_config = lambda: {"model": "m"}
msg = types.SimpleNamespace(attachments=[Att(i) for i in range(6)])
for n, taken in ((4, 4), (0, 6)):
    put(limit_files_each=n)
    left = []
    got = asyncio.run(d._download_images(msg, left))
    check(f"pictures from one message, set to {n}: {taken} taken, the rest named",
          len(got) == taken and len(left) == 6 - taken, left)

src = (ROOT / "discord_bot.py").read_text(encoding="utf-8")
check("and the person is told", "I couldn't take everything you sent" in src)

# ── a Telegram picture, taken and refused ──────────────────────────
import telegram_bot as tb  # noqa: E402
t = tb.TelegramBot.__new__(tb.TelegramBot)
t.agent_name, t.token = KIN, "x"
t.get_config = lambda: {"bot_token": "x"}
asked = []


def fetch(token, file_id, timeout=30, max_bytes=0):
    asked.append(max_bytes)
    size = 3 * 1024 * 1024
    return ((None, "file is 3 MB, over the limit") if size > max_bytes
            else (PNG + b"\1" * size, None))


tb._download_telegram_file = fetch
photo = {"photo": [{"file_id": "a", "file_size": 3 << 20, "width": 9}]}
put(limit_picture_mb=5)
t._picture_problem = ""
ok_ref = t._extract_image_attachment(photo)
put(limit_picture_mb=1)
no_ref = t._extract_image_attachment(photo)
check("a Telegram picture under the limit is taken, one over it isn't",
      bool(ok_ref) and no_ref is None and asked == [5 << 20, 1 << 20], asked)
check("and the reason is kept, to tell the person", "3 MB" in t._picture_problem)

# ── a room's own rounds: 0 is never ────────────────────────────────
import time as _time  # noqa: E402
from frame.rooms_mixin import RoomsMixin  # noqa: E402


class Room:
    _room_idle_too_long = RoomsMixin._room_idle_too_long
    _room_last_user_input = _time.monotonic() - 3600 * 9

    def __init__(self, idle):
        self.room_cfg = {"auto_inactivity_min": idle}


check("nine quiet hours pause a room set to 15 minutes, never one set to 0",
      Room(15)._room_idle_too_long() == 15
      and Room(0)._room_idle_too_long() == 0
      and Room(600)._room_idle_too_long() == 0)
check("0 rounds is no limit on rounds", "if cap and self._room_auto_count" in (
    ROOT / "frame" / "rooms_mixin.py").read_text(encoding="utf-8"))

# ── the usage window counts every call ─────────────────────────────
import inspect  # noqa: E402
check("the usage totals read the whole log",
      inspect.signature(kp.parse_usage_log).parameters["max_lines"].default == 0)

# ── the window ─────────────────────────────────────────────────────
if os.environ.get("HEARTHKIN_GUI_TESTS", "").strip() in ("1", "true", "yes"):
    import wx
    from dialogs import (BalancesDialog, DictationSettingsDialog,
                         LimitsDialog, RecallSettingsDialog)
    app = wx.App(False)
    fr = wx.Frame(None)
    cfg, saved = {"limit_exec_secs": 90}, []
    dlg = LimitsDialog(fr, cfg, lambda: saved.append(dict(cfg)))
    check("the window has a box for each limit",
          set(dlg.fields) == set(al.DEFAULTS))
    check("showing the number in force",
          dlg.fields["limit_exec_secs"].GetValue() == "90"
          and dlg.fields["limit_picture_mb"].GetValue() == "8")
    dlg.fields["limit_picture_mb"].SetValue("20")
    dlg.fields["limit_picture_mb"]._commit(None)
    check("changing one saves it",
          saved and saved[-1]["limit_picture_mb"] == 20, saved)
    named = []
    for f in dlg.fields.values():
        kids = list(f.GetParent().GetChildren())
        before = kids[kids.index(f) - 1]
        named.append(isinstance(before, wx.StaticText) and "&" in before.GetLabel())
    check("each box comes right after its own label", all(named))
    dlg.Destroy()

    c2 = {"dictation": {"beam_size": 7, "vad": False, "timeout_secs": 60}}
    dd = DictationSettingsDialog(fr, c2, lambda: None)
    check("dictation shows its three hidden settings",
          (dd.beam_field.GetValue(), dd.vad_check.GetValue(),
           dd.timeout_field.GetValue()) == ("7", False, "60"))
    dd.beam_field.SetValue("9")
    check("and keeps a change", dd._collect()["beam_size"] == 9)
    dd.Destroy()

    kept = []
    rd = RecallSettingsDialog(fr, {"recall_hint_items": 2},
                              lambda k, v: kept.append((k, v)))
    rd.recall_hint_field.SetValue("5")
    rd.recall_hint_field._commit(None)
    check("recall has a box for pointers", ("recall_hint_items", 5) in kept)

    def squeezed(w):
        out = []
        for c in w.GetChildren():
            if isinstance(c, wx.TextCtrl) and c.GetSize().height < 15:
                out.append(c.GetName())
            out += squeezed(c)
        return out
    rd.Layout()
    check("and nothing in that window is squeezed away", not squeezed(rd),
          squeezed(rd))
    rd.Destroy()

    try:
        bd = BalancesDialog(fr, config={"balance_check_mins": 45},
                            on_save=lambda c: None)
        bd.every_field.SetValue("10")
        check("balances are checked as often as you say",
              bd.watch_settings()[0] == 10)
        bd.watch_box.SetValue(False)
        check("or not at all", bd.watch_settings()[0] == 0)
        bd.Destroy()
    except TypeError as e:
        check("the balances window opens", False, e)
    from dialogs.room_edit import RoomEditDialog
    import audio
    said = []
    real_say, audio.nvda_speak = audio.nvda_speak, said.append
    rm = RoomEditDialog(fr, title="Room", available_kin=["Birch"])
    for box in (rm.cap_spin, rm.idle_spin):
        box.SetValue("0")
        box._commit(None)
    got = rm.get_result()
    check("the room window keeps a 0 for both", (got["max_auto_rounds"],
          got["auto_inactivity_min"]) == (0, 0), got)
    from dialogs._shared import _IntField
    box = _IntField(fr, value=5, min_val=1, max_val=9)
    box.SetValue("0")
    box._commit(None)
    app.ProcessPendingEvents()
    check("a box that changes your number says so",
          said and "0 became 1" in said[-1], said)
    audio.nvda_speak = real_say
    rm.Destroy()
    fr.Destroy()
else:
    print("(window checks skipped: set HEARTHKIN_GUI_TESTS=1)")

print()
if FAILED:
    print(f"FAILED {len(FAILED)}: " + "; ".join(FAILED))
    sys.exit(1)
print("test_limits_are_settings: all checks passed")
