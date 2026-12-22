# SPDX-License-Identifier: CC0-1.0
"""An online call waits as long as the kin's own setting says (22 Dec 2026).

In a room, the first kin answered and then compacted, sending about 215,000
tokens again; the second kin's turn, just as big, ran beside it. The provider
was slow, and Hearthkin dropped the second kin at a fixed 60 seconds and said
it "couldn't reach" the provider. The kin's "Watchdog timeout" was never
looked at for online models.

Pinned, against a slow provider on this computer:
  * the limit for an online model is the kin's own setting, else 5 minutes,
    the same as the window's; a kin on Ollama keeps its own rule;
  * chat() hands that limit to the call, streamed or not;
  * a kept connection takes the new call's limit, not the last one's, both
    longer and shorter;
  * two calls at once both finish when the provider is slow;
  * a real timeout is described as slow to answer, not as unreachable.

Run: python tests/test_hosted_timeout_follows_kin.py
"""

import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="hostedtimeout-")
os.environ["SLOWTEST_API_KEY"] = "test-key"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import kin_persistence as kp  # noqa: E402
import llm_backend as lb  # noqa: E402
from chat_helpers import humanize_error  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail))
        _fails.append(label)


delay = {"secs": 0.0}


class Slow(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        want = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if delay.get("heartbeats"):
            # Alive, but no words yet: comments only, then the reply.
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                for _ in range(12):
                    self.wfile.write(b": still here\n\n")
                    self.wfile.flush()
                    time.sleep(0.1)
                self.wfile.write(b'data: {"choices":[{"delta":{"content":'
                                 b'"here"}}]}\n\ndata: [DONE]\n\n')
            except OSError:
                pass
            self.close_connection = True
            return
        time.sleep(delay["secs"])
        try:
            if want.get("stream"):
                body = (b'data: {"choices":[{"delta":{"content":"here"}}]}\n\n'
                        b"data: [DONE]\n\n")
                kind = "text/event-stream"
            else:
                body = json.dumps({"choices": [{"message": {
                    "content": "here"}}], "usage": {}}).encode()
                kind = "application/json"
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass        # the caller gave up, which some checks here want

    def log_message(self, *a):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
threading.Thread(target=server.serve_forever, daemon=True).start()
kp.API_PROVIDERS_FILE.parent.mkdir(parents=True, exist_ok=True)
kp.API_PROVIDERS_FILE.write_text(
    f"- slowtest = http://127.0.0.1:{server.server_port}/v1\n",
    encoding="utf-8")
MODEL = "slowtest/some-model"
check("the test provider is seen as an online one", lb.is_hosted_model(MODEL))

for name, minutes in (("Ash", 0), ("Birch", 12)):
    kin_dir(name).mkdir(parents=True, exist_ok=True)
    kp.save_agent_config(name, {"model": MODEL, "num_ctx": 262144,
                                "watchdog_timeout_minutes": minutes})

R = lb._resolve_watchdog_timeout_secs
check("no setting: an online model gets 5 minutes, whatever its context size",
      R("Ash", MODEL, "room-tool") == 300, R("Ash", MODEL, "room-tool"))
check("the kin's own setting wins", R("Birch", MODEL, "room-tool") == 720)
_src = (Path(lb.__file__)).read_text(encoding="utf-8")
check("no online call has a time limit of its own written into it",
      "timeout=60" not in _src and "120 if stream else 60" not in _src
      and "_SSE_STALL_DEADLINE_SECS" not in _src)
check("a kin on Ollama keeps its size-based limit",
      R("Ash", "gemma3:12b", "room-tool") == 1800)
check("note-taking, with nobody waiting, still gets half an hour",
      R("Ash", MODEL, "distill") == 1800)

MSGS = [{"role": "user", "content": "hello"}]
real_resolve = R


def ask(secs, stream=False):
    """chat() with the kin's limit standing at `secs`."""
    lb._resolve_watchdog_timeout_secs = lambda *a, **k: secs
    try:
        out = lb.chat(MODEL, MSGS, stream=stream, kin_name="Ash",
                      surface="room-tool")
        if stream:
            return "".join(c.content or "" for c in out)
        return out.content
    finally:
        lb._resolve_watchdog_timeout_secs = real_resolve


def fails(secs, stream=False):
    try:
        ask(secs, stream)
        return None
    except Exception as e:
        return e


delay["secs"] = 1.2
for stream in (False, True):
    how = "streamed" if stream else "whole"
    lb._OR_BLOCKING_CONN_CACHE._connections.clear()
    check(f"a slow {how} reply arrives when the limit allows it",
          ask(5, stream) == "here")
    lb._OR_BLOCKING_CONN_CACHE._connections.clear()
    e = fails(0.4, stream)
    check(f"...and a {how} call stops at the kin's limit",
          e is not None and "timed out" in str(e), repr(e))

# A provider that says it's alive but sends no words follows it too.
delay["heartbeats"] = True
check("a provider that's alive but slow to start is waited for",
      ask(5, True) == "here")
e = fails(0.4, True)
check("...up to the kin's limit, not a fixed one",
      e is not None and "stalled" in str(e), repr(e))
delay["heartbeats"] = False

# A kept connection, longer then shorter.
lb._OR_BLOCKING_CONN_CACHE._connections.clear()
delay["secs"] = 0.0
ask(0.4)
check("the connection is kept for the next call",
      len(lb._OR_BLOCKING_CONN_CACHE._connections) == 1)
delay["secs"] = 1.2
check("a kept connection takes the next call's longer limit",
      ask(5) == "here")
check("...and its shorter one", fails(0.4) is not None)

# The room: a compaction and the next kin's turn, side by side.
got = []
ts = [threading.Thread(target=lambda: got.append(lb.chat(
    MODEL, MSGS, stream=False, kin_name=k, surface=s).content))
    for k, s in (("Ash", "compact"), ("Birch", "room-tool"))]
[t.start() for t in ts]
[t.join() for t in ts]
check("two calls at once both finish", got == ["here", "here"], got)

said = humanize_error("The read operation timed out", kin="Birch",
                      runs="online")
check("a timeout is said as slow to answer, not as unreachable",
      "didn't start replying in time" in said and "reach" not in said, said)

server.shutdown()
if _fails:
    print(f"\n{len(_fails)} check(s) failed")
    sys.exit(1)
print("\ntest_hosted_timeout_follows_kin: all checks passed")
