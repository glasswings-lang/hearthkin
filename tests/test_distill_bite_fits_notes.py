# SPDX-License-Identifier: CC0-1.0
"""A distillation pass is never handed more than its notes can cover.

WHY. A pass was sized by how much the model can READ (its context window,
less a reserve) and never by how much it may WRITE. On 19 Dec 2026 a kin
with a 262,144-token window was handed about 250,000 tokens of history per
pass, to bookmark in 6,000 tokens of notes. 58 of its 82 passes came back
at exactly 6,000: cut off part-way, everything after the cut unbookmarked.
Kin on smaller windows (passes near 40,000 tokens) never had the problem.

WHAT IT CHECKS (the sizing's other dependencies pinned, as in
test_distill_walk_pacing):
  * a huge window gets passes no bigger than the kin's pass size setting;
  * a small window is sized exactly as before (the cap only ever lowers);
  * the cap stays tied to the notes' room, so the two can't drift apart;
  * a long history still gets covered, in more passes, nothing skipped.

Run: python tests/test_distill_bite_fits_notes.py
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("HEARTHKIN_HOME",
                      tempfile.mkdtemp(prefix="hearthkin-bitefit-"))

import frame_shared  # noqa: E402
import frame.memory_mixin as _mm  # noqa: E402
from frame.memory_mixin import MemoryMixin  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label
          + ((" — " + str(detail)) if detail and not cond else ""))
    if not cond:
        _fails.append(label)


PER_MESSAGE = 1000          # every message "costs" 1,000 tokens
WINDOW = {"n": 262144}

_mm._num_ctx_of = lambda cfg, default=8192: WINDOW["n"]
_mm._model_context_length = lambda model: None
_mm.estimate_tokens = lambda text: 0
_mm.load_soul = lambda agent_name: ""
_mm.load_memory = lambda agent_name: ""
_mm.estimate_message_tokens = lambda msg, model=None: PER_MESSAGE


class _FakeLLMBackend:
    @staticmethod
    def token_calibration_ratio(agent_name):
        return 1.0


_mm.llm_backend = _FakeLLMBackend()


class Bite:
    _distill_bite = MemoryMixin._distill_bite
    _fit_oversized_messages = MemoryMixin._fit_oversized_messages
    _log = lambda self, msg: None
    _walk_boundary_ts = MemoryMixin._walk_boundary_ts
    _WALK_PACING_DAY = MemoryMixin._WALK_PACING_DAY
    _WALK_PACING_HOUR = MemoryMixin._WALK_PACING_HOUR


def msgs(n):
    return [{"role": "user", "content": f"m{i}",
             "ts": f"2026-06-01T10:{i % 60:02d}:00"} for i in range(n)]


b = Bite()
from kin_persistence import DEFAULT_AGENT_CONFIG  # noqa: E402
from dialogs._shared import CONTEXT_PRESETS  # noqa: E402
cap = frame_shared.distill_pass_tokens({})

check("the default pass size comes from the kin's settings defaults",
      cap == DEFAULT_AGENT_CONFIG["distill_pass_tokens"], cap)
check("...and the default note room too",
      frame_shared.distill_note_tokens({})
      == DEFAULT_AGENT_CONFIG["distill_note_tokens"])
check("both defaults are sizes the context picker offers, so its list "
      "and its text agree",
      cap in CONTEXT_PRESETS
      and DEFAULT_AGENT_CONFIG["distill_note_tokens"] in CONTEXT_PRESETS)
check("a kin's own note room is followed",
      frame_shared.distill_note_tokens({"distill_note_tokens": 20000}) == 20000)

import re  # noqa: E402
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for rel in ("frame_shared.py", os.path.join("frame", "memory_mixin.py")):
    src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
    code = "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))
    check(f"{rel}: no note room fixed in the code",
          not re.search(r'"num_predict"\s*[:,]\s*6000', code), rel)
check("a note-taking pass asks for the kin's own note room",
      'distill_note_tokens(cfg)' in open(
          os.path.join(ROOT, "frame", "memory_mixin.py"), encoding="utf-8").read())

# The kin's own choice (Memory tab) is what sizes its passes.
WINDOW["n"] = 262144
for size in (8192, 16384, 32768, 65536):
    s, _t, _c, _h = b._distill_bite(msgs(500), {"distill_pass_tokens": size},
                                    "desktop", "Kin")
    check(f"a pass size of {size:,} is followed",
          size - PER_MESSAGE <= len(s) * PER_MESSAGE <= size, len(s))

# Notes cut off by their room: the unfinished last bookmark is dropped and
# the pass counts only as far as the complete ones reached.
cut = ("## #1-#40 · the first part\nIt happened, and it mattered.\n\n"
       "## #41-#90 · the second part\nIt went on.\n\n"
       "## #91-#130 · the third part\nIt was getting to the hard bit and th")
kept, covered = frame_shared.trim_cut_off_notes(cut, 6000, 6000, 200)
check("cut-off notes: the unfinished last bookmark is dropped",
      "third part" not in kept and "second part" in kept, kept)
check("...and the pass counts only to where complete notes reached",
      covered == 90, covered)
kept2, covered2 = frame_shared.trim_cut_off_notes(cut, 6000, 4100, 200)
check("notes that finished inside their room are left alone",
      kept2 == cut and covered2 is None)
_k, c3 = frame_shared.trim_cut_off_notes("## #1-#9 · one\nOnly one.", 6000, 6000, 50)
check("one bookmark alone isn't trimmed to nothing", c3 is None)

# A huge window: the pass stops at the cap, not near the window.
WINDOW["n"] = 262144
convo = msgs(500)
slice_, through, _ctx, _hit = b._distill_bite(convo, {}, "desktop", "Kin")
check("a 262,144 window gets passes no bigger than the cap",
      len(slice_) * PER_MESSAGE <= cap, len(slice_) * PER_MESSAGE)
check("...and not trivially small either",
      len(slice_) * PER_MESSAGE >= cap - PER_MESSAGE, len(slice_))

# A small window: exactly as before (window minus reserve), under the cap.
WINDOW["n"] = 16384
slice_small, _t, _c, _h = b._distill_bite(convo, {}, "desktop", "Kin")
expected = (16384 - frame_shared.distill_note_tokens({})) // PER_MESSAGE
check("a small window is sized exactly as before",
      len(slice_small) == expected, (len(slice_small), expected))

# A long history is still covered end to end, in more passes.
WINDOW["n"] = 262144
cfg = {"distill_offsets": {"desktop": 0}}
covered, passes = 0, 0
while covered < len(convo) and passes < 100:
    cfg["distill_offsets"]["desktop"] = covered
    _s, through, _c, _h = b._distill_bite(convo, cfg, "desktop", "Kin")
    check_advance = through > covered
    if not check_advance:
        break
    covered, passes = through, passes + 1
check("a long history is covered to the end, nothing skipped",
      covered == len(convo), (covered, len(convo)))
check("...in several passes rather than one huge one", passes >= 10, passes)

if _fails:
    print(f"\ntest_distill_bite_fits_notes: {len(_fails)} FAILED")
    sys.exit(1)
print("\ntest_distill_bite_fits_notes: all checks passed")
