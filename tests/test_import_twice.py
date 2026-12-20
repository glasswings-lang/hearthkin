# SPDX-License-Identifier: CC0-1.0
"""Importing the same history again adds only what's new.

WHY. Before 19 Dec 2026 an import added every line it was given. Restore
already skipped lines a kin had, so it read as though import did too, and
it didn't: a Claude Code session imported part-way through, then again
once finished, would have doubled the part already in. The whole point of
importing from one folder is being able to point at it again later.

WHAT IT CHECKS, in a throwaway Hearthkin home:
  * the same file twice: the second import says there's nothing new, and
    the conversation is unchanged;
  * a session that grew: only the new lines arrive, once each;
  * the same holds for "add at the end" as well as "merge by date";
  * "replace" still replaces (it starts from nothing);
  * a line with no time is never treated as already there, so nothing is
    lost to a wrong match;
  * the count of skipped lines is reported.

No pytest. Plain checks, a summary line, exit 1 on any failure.
Run:  python tests/test_import_twice.py
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="hearthkin-twice-")

from importers import claude_code                          # noqa: E402
from importers._canonical import write_imported_history    # noqa: E402
from importers._canonical import ImportError as ImportFail  # noqa: E402
from kin_persistence import load_agent_conversation        # noqa: E402

_fails = []
_tmp = tempfile.mkdtemp(prefix="hearthkin-twice-src-")


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label
          + ((" — " + detail) if detail and not cond else ""))
    if not cond:
        _fails.append(label)


def session(n_exchanges, name="s.jsonl"):
    """A Claude Code session with n exchanges, each line at its own time."""
    rows = []
    for i in range(n_exchanges):
        rows.append({"type": "user", "sessionId": "s", "parentUuid": None,
                     "isSidechain": False, "isMeta": False,
                     "origin": {"kind": "human"},
                     "timestamp": f"2026-12-01T10:{i:02d}:00Z",
                     "message": {"role": "user", "content": f"Question {i}."}})
        rows.append({"type": "assistant", "sessionId": "s", "parentUuid": "p",
                     "isSidechain": False,
                     "timestamp": f"2026-12-01T10:{i:02d}:30Z",
                     "message": {"role": "assistant", "content": [
                         {"type": "text", "text": f"Answer {i}."}]}})
    path = os.path.join(_tmp, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(json.dumps(r) for r in rows))
    return claude_code.parse(path, "Kin")[0]


def said(kin):
    return [r for r in load_agent_conversation(kin)
            if r.get("role") in ("user", "assistant")]


def imp(kin, msgs, mode):
    return write_imported_history(kin, msgs, source_label="claude_code",
                                  source_description="a test", mode=mode)


for mode in ("merge", "append"):
    kin = f"Twice{mode.title()}"
    imp(kin, session(3), mode)
    check(f"{mode}: first import lands all 6 lines", len(said(kin)) == 6)

    before = load_agent_conversation(kin)
    try:
        imp(kin, session(3), mode)
        check(f"{mode}: the same file again says there's nothing new", False)
    except ImportFail as e:
        check(f"{mode}: the same file again says there's nothing new",
              "Nothing new" in str(e), str(e))
    check(f"{mode}: and the conversation is unchanged",
          load_agent_conversation(kin) == before)

    result = imp(kin, session(5), mode)
    lines = said(kin)
    check(f"{mode}: a session that grew adds only its 4 new lines",
          result["written"] == 4 and len(lines) == 10,
          f"written {result['written']}, now {len(lines)}")
    check(f"{mode}: the 6 already there are reported as skipped",
          result.get("skipped_duplicates") == 6,
          str(result.get("skipped_duplicates")))
    words = [r["content"] for r in lines]
    check(f"{mode}: every line is there exactly once",
          len(words) == len(set(words)) == 10, str(sorted(words)))

# Replace starts from nothing, so nothing is skipped.
imp("TwiceReplace", session(3), "append")
result = imp("TwiceReplace", session(3), "replace")
check("replace: the same lines go in again, replacing what was there",
      result["written"] == 6 and len(said("TwiceReplace")) == 6
      and not result.get("skipped_duplicates"))

# A line with no time is never treated as already there.
untimed = [{"role": "user", "content": "No time on me."}]
imp("TwiceUntimed", untimed, "append")
imp("TwiceUntimed", untimed, "append")
check("a line with no time is never skipped (a repeat beats a silent loss)",
      len(said("TwiceUntimed")) == 2)


if _fails:
    print(f"\ntest_import_twice: {len(_fails)} FAILED")
    sys.exit(1)
print("\ntest_import_twice: all checks passed")
