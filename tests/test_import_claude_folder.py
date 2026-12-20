# SPDX-License-Identifier: CC0-1.0
"""Pointing the import at Claude Code's own folder finds every conversation.

WHY. The person wanted one source: Claude Code's `.claude` folder, pointed
at every time, rather than copies to manage. The import window only took
files, and a folder only ever meant OpenClaw.

WHAT IT CHECKS, on a made-up .claude folder laid out like the real one:
  * `.claude`, `.claude\\projects`, and one project folder all work;
  * every conversation sitting in a project folder is found;
  * the per-session subfolders (helper agents' own transcripts) are left out;
  * a .jsonl that isn't a session is left out, so an OpenClaw folder is
    never mistaken for Claude Code;
  * a folder with no sessions gives nothing, and the OpenClaw route stays.

No pytest. Plain checks, a summary line, exit 1 on any failure.
Run:  python tests/test_import_claude_folder.py
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from importers import claude_code   # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label
          + ((" — " + detail) if detail and not cond else ""))
    if not cond:
        _fails.append(label)


def session_text(word):
    rows = [{"type": "user", "sessionId": "s", "parentUuid": None,
             "isSidechain": False, "isMeta": False, "origin": {"kind": "human"},
             "timestamp": "2026-12-01T10:00:00Z",
             "message": {"role": "user", "content": word}}]
    return "\n".join(json.dumps(r) for r in rows)


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


root = os.path.join(tempfile.mkdtemp(prefix="hearthkin-claude-folder-"), ".claude")
proj = os.path.join(root, "projects")
put(os.path.join(proj, "C--life", "aaa.jsonl"), session_text("one"))
put(os.path.join(proj, "C--life", "bbb.jsonl"), session_text("two"))
put(os.path.join(proj, "C--code", "ccc.jsonl"), session_text("three"))
# A helper agent's transcript, in the per-session subfolder: not the talk.
put(os.path.join(proj, "C--life", "aaa", "subagents", "agent-1.jsonl"),
    session_text("helper"))
# A .jsonl that isn't a session, and Claude Code's own memory notes.
put(os.path.join(proj, "C--code", "other.jsonl"), '{"role": "user", "content": "x"}')
put(os.path.join(proj, "C--life", "memory", "MEMORY.md"), "# notes")
put(os.path.join(root, "settings.json"), "{}")

names = lambda paths: sorted(os.path.basename(p) for p in paths)   # noqa: E731
want = ["aaa.jsonl", "bbb.jsonl", "ccc.jsonl"]

check(".claude itself finds every conversation",
      names(claude_code.sessions_in(root)) == want,
      str(names(claude_code.sessions_in(root))))
check("its projects folder does too",
      names(claude_code.sessions_in(proj)) == want)
check("one project folder finds just its own",
      names(claude_code.sessions_in(os.path.join(proj, "C--life")))
      == ["aaa.jsonl", "bbb.jsonl"])
check("helper agents' transcripts are left out",
      not any("agent-1" in p for p in claude_code.sessions_in(root)))
check("a .jsonl that isn't a session is left out",
      not any("other.jsonl" in p for p in claude_code.sessions_in(root)))

openclaw_like = tempfile.mkdtemp(prefix="hearthkin-not-claude-")
put(os.path.join(openclaw_like, "s.jsonl"), '{"type": "message", "role": "user"}')
check("a folder with no Claude Code sessions gives nothing",
      claude_code.sessions_in(openclaw_like) == [])
check("a path that isn't a folder gives nothing",
      claude_code.sessions_in(os.path.join(root, "settings.json")) == [])

if _fails:
    print(f"\ntest_import_claude_folder: {len(_fails)} FAILED")
    sys.exit(1)
print("\ntest_import_claude_folder: all checks passed")
