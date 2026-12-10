# SPDX-License-Identifier: CC0-1.0
"""Step 2 of moving keys: copy each into Windows' password store (10 Dec 2026).

secret_store.py. The person has no other copy of its API keys, so this step
only ADDS a copy and checks it. Pinned:

  * a secret is copied, read back identical, and said in the logbook by
    name, never by value;
  * copying again changes nothing and says nothing;
  * a changed value is updated, and said;
  * nothing Hearthkin reads from today is touched: settings, key files;
  * the secrets gathered are the ones Hearthkin uses: each living kin's
    bot tokens and park password, and the API keys;
  * a test's throwaway folder never reaches the real store (one store per
    account): copy_all() with nothing given does nothing here;
  * every test entry is removed afterwards.

Windows only; skipped elsewhere. Uses its own prefix in the store.

Run: python tests/test_secret_store.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="secretstore-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail)[:400])
        _fails.append(label)


if sys.platform != "win32":
    print("SKIP Windows' password store is Windows only")
    sys.exit(0)

import secret_store as ss  # noqa: E402
import logbook  # noqa: E402
import kin_persistence as kp  # noqa: E402
from hearthkin_paths import kin_dir  # noqa: E402

P = "HearthkinSuiteTest"
TOKEN = "123456789:" + "A" * 35
made = []


def lines():
    return logbook.all_lines()


try:
    check("a test's throwaway folder never reaches the real store",
          ss.copy_all() == [])

    # A kin with a bot and a park password, the way Hearthkin keeps them.
    kin_dir("Sorrel").mkdir(parents=True, exist_ok=True)
    cfg = dict(kp.DEFAULT_AGENT_CONFIG)
    cfg["telegram"] = {**kp.DEFAULT_TELEGRAM_CONFIG, "bot_token": TOKEN}
    cfg["park_password"] = "moss-and-stone"
    kp.save_agent_config("Sorrel", cfg)
    os.environ["SUITEFAKEPROV_API_KEY"] = "sk-suite-fake-key-value"
    ss._provider_names = lambda: ["suitefakeprov"]
    got = ss.gather()
    check("the secrets gathered are the ones Hearthkin uses",
          ("telegram-bot", "Sorrel", TOKEN) in got
          and ("park-password", "Sorrel", "moss-and-stone") in got
          and ("api-key", "suitefakeprov", "sk-suite-fake-key-value") in got,
          [(k, n) for k, n, _ in got])
    made += [(k, n) for k, n, _ in got]
    before = (kin_dir("Sorrel") / "config.json").read_text(encoding="utf-8")

    res = ss.copy_all(got, prefix=P)
    check("each is copied and read back identical",
          all(o == "copied" for _, _, o in res) and len(res) == 3, res)
    check("...and is really in the store",
          ss.get("telegram-bot", "Sorrel", P) == TOKEN
          and ss.get("api-key", "suitefakeprov", P) == "sk-suite-fake-key-value")
    last = lines()[-1]
    check("the logbook names what was copied",
          "Sorrel's Telegram bot token" in last and "Sorrel's park password" in last
          and "the suitefakeprov API key" in last and "Nothing was removed" in last, last)
    check("...and never a value",
          TOKEN not in "\n".join(lines()) and "moss-and-stone" not in "\n".join(lines())
          and "sk-suite-fake" not in "\n".join(lines()))
    check("nothing Hearthkin reads from today was touched",
          (kin_dir("Sorrel") / "config.json").read_text(encoding="utf-8") == before
          and kp.load_agent_config("Sorrel")["telegram"]["bot_token"] == TOKEN)

    n = len(lines())
    res = ss.copy_all(got, prefix=P)
    check("copying again changes nothing", all(o == "same" for _, _, o in res), res)
    check("...and says nothing", len(lines()) == n)

    newer = [("telegram-bot", "Sorrel", "987654321:" + "B" * 35)]
    res = ss.copy_all(newer, prefix=P)
    check("a changed value is updated", res == [("telegram-bot", "Sorrel", "changed")]
          and ss.get("telegram-bot", "Sorrel", P) == newer[0][2], res)
    check("...and said", "held an older value" in lines()[-1]
          and "Sorrel's Telegram bot token" in lines()[-1], lines()[-1])
    check("the fingerprint matches copies without showing them",
          ss.fingerprint(TOKEN) == ss.fingerprint(TOKEN + " ")
          and len(ss.fingerprint(TOKEN)) == 8 and ss.fingerprint(TOKEN) not in TOKEN)
finally:
    for k, n in made:
        ss.delete(k, n, P)
    left = [(k, n) for k, n in made if ss.get(k, n, P) is not None]
    check("every test entry is removed afterwards", not left, left)

if _fails:
    print(f"\ntest_secret_store: {len(_fails)} FAILED")
    for f in _fails:
        print("  - " + f)
    sys.exit(1)
print("\ntest_secret_store: all checks passed")
