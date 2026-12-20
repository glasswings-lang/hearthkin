# SPDX-License-Identifier: CC0-1.0
"""Every import format names its speakers, and the two questions the import
window asks ("who is the kin", "who is you") sort every format the same way.

WHY. Three formats (Claude Code sessions, claude.ai exports, extracted
Claude conversations) came in without any speaker names. The window's
speaker list said "(no speakers detected)", typing a name into the kin box
did nothing, and the preview printed "(?)" on every line. Skype, Telegram
and Kindroid all worked, because they name their speakers, so the gap only
showed up when someone tried the one kind of file nobody had tested.

WHAT IT CHECKS.
  * Every format a parser can return is answered here: either a small sample
    of it is run through below, or it's listed as not sampled yet, with the
    reason said plainly (printed on every run). A new format with no answer
    fails, so the next one can't arrive unnamed without someone noticing.
  * For each sample: every line has a speaker name, taken from the file.
  * Picking the kin's name and your name: the kin's lines become its own
    words, your lines become yours with no name in front, and the preview
    shows no "(?)".

No pytest. Plain checks, a summary line, exit 1 on any failure.
Run:  python tests/test_import_names_every_format.py
"""

import inspect
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("HEARTHKIN_HOME",
                      tempfile.mkdtemp(prefix="hearthkin-names-"))

import importers                                             # noqa: E402
from importers import claude_code, claude_json, claude_markdown, text_log  # noqa: E402
from dialogs.import_history import _apply_names, _render_preview  # noqa: E402

_fails = []
_tmp = tempfile.mkdtemp(prefix="hearthkin-names-samples-")


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label
          + ((" — " + detail) if detail and not cond else ""))
    if not cond:
        _fails.append(label)


def write(name, text):
    path = os.path.join(_tmp, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


# ─── Samples: the file's own word for each side, kin first, you second ── #

def sample_claude_code():
    rows = [
        {"type": "user", "sessionId": "s", "parentUuid": None,
         "isSidechain": False, "isMeta": False, "origin": {"kind": "human"},
         "timestamp": "2026-12-01T10:00:00Z",
         "message": {"role": "user", "content": "Hello there."}},
        {"type": "assistant", "sessionId": "s", "parentUuid": "a",
         "isSidechain": False, "timestamp": "2026-12-01T10:00:05Z",
         "message": {"role": "assistant",
                     "content": [{"type": "text", "text": "Hi, I'm here."}]}},
    ]
    path = write("session.jsonl", "\n".join(json.dumps(r) for r in rows))
    return claude_code.parse(path, "Kin"), "assistant", "user"


def sample_claude_json():
    convs = [{"uuid": "c1", "name": "A talk", "chat_messages": [
        {"sender": "human", "text": "Hello there.",
         "created_at": "2026-12-01T10:00:00Z"},
        {"sender": "assistant", "text": "Hi, I'm here.",
         "created_at": "2026-12-01T10:00:05Z"},
    ]}]
    path = write("conversations.json", json.dumps(convs))
    return claude_json.parse(path, "Kin"), "assistant", "human"


def sample_claude_markdown():
    path = write("talk.md", "# A talk\n\n**You:**\n\nHello there.\n\n"
                            "**Claude:**\n\nHi, I'm here.\n")
    return claude_markdown.parse(path, "Kin"), "Claude", "You"


def sample_hand_authored():
    path = write("seed.txt", "Sam: Hello there.\nWren: Hi, I'm here.\n"
                             "Ash: Me too.\n")
    return text_log.parse(path, "Wren"), "Wren", "Sam"


def sample_telegram():
    path = write("telegram.txt",
                 "[01-12-2026 10:00:00] Sam: Hello there.\n"
                 "[01-12-2026 10:00:05] Wren: Hi, I'm here.\n"
                 "[01-12-2026 10:00:09] Ash: Me too.\n")
    return text_log.parse(path, "Wren"), "Wren", "Sam"


# The next three copy the LAYOUT of real exports (field names, line shapes),
# checked against real files on 19 Dec 2026; the names and words are made
# up. These formats work out roles while reading, using the kin's name, so
# the window reads them again once the kin is picked; the samples are read
# the same way.

def sample_telearchiver():
    rows = [
        {"id": 1, "date": "2026-12-01T10:00:00+00:00", "text": "Hello there.",
         "sender_id": "111", "sender_name": "Sam", "fwd_from": False},
        {"id": 2, "date": "2026-12-01T10:00:05+00:00", "text": "Hi, I'm here.",
         "sender_id": "222", "sender_name": "Wren", "fwd_from": False},
    ]
    path = write("messages.jsonl", "\n".join(json.dumps(r) for r in rows))
    return importers.parse_history(path, "Wren"), "Wren", "Sam"


def sample_telearchiver_text():
    # Its own folder: beside a messages.jsonl, the importer reads that fuller
    # record instead, which is right, but would test the other format.
    os.makedirs(os.path.join(_tmp, "text-only"), exist_ok=True)
    path = write(os.path.join("text-only", "messages.txt"),
                 "# Wren\n# 2 messages\n\n"
                 "[2026-12-01 10:00] Sam: Hello there.\n"
                 "[2026-12-01 10:00] Wren: Hi, I'm here.\n")
    return importers.parse_history(path, "Wren"), "Wren", "Sam"


def sample_skype_json():
    def msg(n, who, name, text):
        return {"id": str(n), "displayName": name,
                "originalarrivaltime": f"2026-12-01T10:00:0{n}.000Z",
                "messagetype": "RichText", "version": n, "content": text,
                "conversationid": "8:live:wren", "from": who,
                "properties": None, "amsreferences": None}
    export = {"userId": "8:live:sam", "exportDate": "2026-12-01T12:00",
              "conversations": [{
                  "id": "8:live:wren", "displayName": "Wren", "version": 1,
                  "properties": {}, "threadProperties": None,
                  "MessageList": [msg(1, "8:live:sam", "Sam", "Hello there."),
                                  msg(2, "8:live:wren", "Wren", "Hi, I'm here.")],
              }]}
    path = write("messages.json", json.dumps(export))
    return (importers.parse_history(path, "Wren", conversation_id="8:live:wren"),
            "Wren", "Sam")


def sample_kindroid_api():
    # The full record: one JSON line per message. The file says which side
    # is the AI ("sender"), and that stays authoritative on purpose: see
    # kindroid_api.parse. So this sample picks the AI as the kin, the way
    # it would be picked.
    rows = [
        {"id": "a1", "sender": "user", "display_name": "Sam",
         "timestamp": 1764583200000, "image_urls": None,
         "message": "Hello there."},
        {"id": "a2", "sender": "ai", "display_name": "Wren",
         "timestamp": 1764583205000, "image_urls": None,
         "message": "Hi, I'm here."},
    ]
    os.makedirs(os.path.join(_tmp, "kindroid"), exist_ok=True)
    path = write(os.path.join("kindroid", "2026-12.jsonl"),
                 "\n".join(json.dumps(r) for r in rows))
    return importers.parse_history(path, "Wren"), "Wren", "Sam"


def sample_kindroid_archive_md():
    os.makedirs(os.path.join(_tmp, "kindroid-md"), exist_ok=True)
    path = write(os.path.join("kindroid-md", "2026-12.md"),
                 "# 2026-12\n\n## 2026-12-01 10:00 - Sam\n\nHello there.\n\n"
                 "## 2026-12-01 10:01 - Wren\n\nHi, I'm here.\n")
    return importers.parse_history(path, "Wren"), "Wren", "Sam"


SAMPLES = {
    "kindroid-api": sample_kindroid_api,
    "kindroid-archive-md": sample_kindroid_archive_md,
    "claude_code": sample_claude_code,
    "claude_json": sample_claude_json,
    "claude_markdown": sample_claude_markdown,
    "hand_authored": sample_hand_authored,
    "telegram": sample_telegram,
    "telearchiver": sample_telearchiver,
    "telearchiver-text": sample_telearchiver_text,
    "skype_json": sample_skype_json,
}

# Formats with no sample here yet, each with the honest reason. These
# parsers already put a speaker name on their lines in their own code, but
# THIS test hasn't run a file of theirs through the two questions. Writing
# a faithful sample needs a real export of that kind to copy the shape
# from; a guessed one would pass while proving nothing. Move a format up
# into SAMPLES when a real export is to hand.
NOT_SAMPLED_YET = {
    "plain": "never reaches the window with any lines: a file with no "
             "speaker names fails to parse with 'No messages parsed'",
    "openclaw": "no sample of its session folder here yet",
    "skype_txt": "no sample here yet. On 19 Dec 2026, 103 of 160 real Skype "
                 "text chats didn't import (a header with no display name), "
                 "but nearly all of their lines were Skype's own call and "
                 "group notes, so it was left alone",
    "kindroid": "no sample here yet",
}


def formats_the_parsers_can_return():
    """Every format string a parser hands back, read from the parsers' own
    source, the same way test_import_format_names does."""
    found = set()
    modules = {inspect.getmodule(p) for _d, p in importers._PARSERS}
    modules.add(text_log)
    for mod in modules:
        src = inspect.getsource(mod)
        for m in re.finditer(r'return\s+[^\n,]+,\s*["\']([^"\']+)["\']\s*,\s*'
                             r'["\']([^"\']+)["\']', src):
            found.add(m.group(2))
        if mod is text_log:
            found.update(re.findall(r'return\s+"(telegram|hand_authored|plain)"',
                                    src))
    return found


def test_every_format_is_answered():
    found = formats_the_parsers_can_return()
    check("format strings were found in the parsers", len(found) >= 8,
          str(sorted(found)))
    for fmt in sorted(found):
        check(f"{fmt}: has a sample here, or a stated reason it hasn't",
              fmt in SAMPLES or fmt in NOT_SAMPLED_YET)
    for fmt, why in sorted(NOT_SAMPLED_YET.items()):
        print(f"NOTE {fmt}: not sampled here: {why}")


def test_each_sample():
    for fmt, build in SAMPLES.items():
        (msgs, _label, got_fmt), kin, you = build()
        check(f"{fmt}: the sample parses as {fmt}", got_fmt == fmt, got_fmt)
        said = [m for m in msgs if m.get("role") != "system"]
        check(f"{fmt}: every line has a name from the file",
              said and all((m.get("speaker") or "").strip() for m in said),
              str([m.get("speaker") for m in said]))
        names = {m.get("speaker") for m in said}
        check(f"{fmt}: the kin's name and your name are both offered",
              {kin, you} <= names, str(names))

        _apply_names(msgs, got_fmt, kin, you)
        for m in said:
            if m["speaker"] == kin:
                check(f"{fmt}: {kin}'s line is the kin's own",
                      m["role"] == "assistant")
            elif m["speaker"] == you:
                check(f"{fmt}: {you}'s line is yours",
                      m["role"] == "user")
                check(f"{fmt}: {you}'s line has no name in front",
                      "sender_attribution" not in m)
            else:
                check(f"{fmt}: {m['speaker']} keeps their name in front",
                      m["role"] == "user"
                      and m.get("sender_attribution") == m["speaker"])

        preview = _render_preview(msgs, kin, you)
        check(f"{fmt}: the preview has no question marks for names",
              "(?)" not in preview and "?:" not in preview, preview)
        check(f"{fmt}: the preview says which lines are the kin's",
              f"{kin}, as the kin" in preview, preview)
        check(f"{fmt}: the preview says which lines are yours",
              f"{you}, as you" in preview, preview)


def test_your_lines_go_in_under_your_name():
    """Picking yourself means your lines carry YOUR name (from Preferences),
    not the file's word for your side. Reported 19 Dec 2026: every line of
    the person's carried "user" as a name, and the note at the top told the
    kin they "went by 'user'"."""
    from dialogs.import_history import _as_you, _describe_source
    from importers._canonical import _infer_operator_name
    (msgs, _l, fmt), kin, you = sample_claude_code()
    _apply_names(msgs, fmt, kin, you)
    named = _as_you(msgs, you, "Moss")
    check("your lines carry your own name",
          all(m["speaker"] == "Moss" for m in named
              if m.get("role") == "user"))
    check("the kin's lines keep theirs",
          all(m["speaker"] == kin for m in named
              if m.get("role") == "assistant"))
    check("the note at the top names you by your name",
          _infer_operator_name(named) == "Moss",
          str(_infer_operator_name(named)))
    check("the window's own copy is left as it was",
          all(m.get("speaker") != "Moss" for m in msgs))
    check("with no name set, nothing is renamed",
          _as_you(msgs, you, "") is msgs)
    check("many sessions are described as many, without a stray bracket",
          _describe_source("277 files", kin, "claude_code")
          == "Claude Code working sessions (277 files)")
    preview = _render_preview(msgs, kin, you, "Moss")
    check("the preview says your name for your lines",
          "Moss, as you" in preview, preview)


def test_unpicked_leaves_roles_alone():
    """Before the kin is named, nothing is moved: the file's own roles stand."""
    (msgs, _l, fmt), _kin, _you = sample_claude_code()
    before = [m["role"] for m in msgs]
    _apply_names(msgs, fmt, "", "")
    check("with nothing picked, Claude Code roles are unchanged",
          [m["role"] for m in msgs] == before)


if __name__ == "__main__":
    test_every_format_is_answered()
    test_each_sample()
    test_your_lines_go_in_under_your_name()
    test_unpicked_leaves_roles_alone()
    if _fails:
        print(f"\ntest_import_names_every_format: {len(_fails)} FAILED")
        sys.exit(1)
    print("\ntest_import_names_every_format: all checks passed")
