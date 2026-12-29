# SPDX-License-Identifier: CC0-1.0
"""A kin sets its own wake-ups (tools/_own_wakeups.py, 29 Dec 2026), and ones for a
single day.

Windows' own task list is stood in for: nothing here is ever scheduled.

Run: python tests/test_my_wakeups.py
"""

import datetime as dt
import os
import sys
import tempfile

os.environ["HEARTHKIN_HOME"] = tempfile.mkdtemp(prefix="mywake-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cron_helpers as ch  # noqa: E402

told_windows = []
ch.schtasks_supported = lambda: True
ch.schtasks_sync_kin = lambda kin, e: (told_windows.append((kin, len(e))), (True, []))[1]
ch._list_cron_task_names = lambda kin: [f"Hearthkin-{kin}-Cron-{n}" for n in ("1", "1-0", "11")]
deleted = []
ch._schtasks_delete_by_name = lambda n: (deleted.append(n), (True, ""))[1]

import app_limits  # noqa: E402
import hearthkin_cron as hc  # noqa: E402
import kin_persistence as kp  # noqa: E402
import logbook  # noqa: E402
import person_news  # noqa: E402
from tools.my_wakeups import my_wakeups  # noqa: E402
from tools.set_wakeup import set_wakeup  # noqa: E402
from tools.stop_wakeup import stop_wakeup  # noqa: E402

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        print("     " + repr(detail))
        _fails.append(label)


KIN = "Sorrel"
kp.create_agent(KIN)
cfg = kp.load_agent_config(KIN)
cfg["cron_entries"] = [{"times": ["22:00"], "prompt": "Write the day down.",
                        "enabled": True, "shared": "abc"}]
kp.save_agent_config(KIN, cfg)


def do(action, **k):
    return {"list": my_wakeups, "stop": stop_wakeup, "set": set_wakeup}[action](
        agent_name=KIN, **k)


wakes = lambda: kp.load_agent_config(KIN)["cron_entries"]  # noqa: E731
TODAY = dt.date.today()

# ---- days, as people write them
wed = dt.date(2026, 12, 30)
for said, want in (("tomorrow", (2026, 12, 31)), ("today", (2026, 12, 30)),
                   ("Friday", (2027, 1, 1)), ("wednesday", (2026, 12, 30)),
                   ("3 January", (2027, 1, 3)), ("January 3rd", (2027, 1, 3)),
                   ("on the 3rd of may", None), ("2027-02-01", (2027, 2, 1)),
                   ("1 dec", (2027, 12, 1)), ("2026-01-01", None),
                   ("31 February", None), ("soon", None), ("", None)):
    got = ch.read_day(said, wed)
    check(f"the day {said!r}", got == (dt.date(*want) if want else None), got)
for said, want in (("Sunday", [6]), ("Mon and Thursday", [0, 3]), ("daily", []),
                   ("weekdays", [0, 1, 2, 3, 4]), ("Sundays", [6]), ("nope", None)):
    check(f"the days {said!r}", ch.read_days(said) == want, ch.read_days(said))

# ---- the tool
r = do("set", words="Read back over my week.", times="4 pm", days="Sunday")
e = wakes()[-1]
check("a kin can make one", e["prompt"] == "Read back over my week."
      and e["times"] == ["16:00"] and e["days"] == [6] and e["enabled"]
      and e["made_by"] == KIN and "2. on, Sundays at 16:00, yours" in r, (e, r))
check("Windows is told straight away", told_windows[-1:] == [(KIN, 2)])
news = person_news.take()
check("its person hears about it after, in one line", news == [
    "Sorrel set itself a wake-up: on, Sundays at 16:00, yours: "
    "Read back over my week."], news)
check("...and it's in the logbook", any("set itself a wake-up" in line
                                        for line in logbook.all_lines()))
heard = []
person_news.listeners.append(heard.append)
do("set", number=2, times="5pm")
check("a change changes only what's said", wakes()[1]["times"] == ["17:00"]
      and wakes()[1]["days"] == [6])
check("with Hearthkin open it's said at once, and once", len(heard) == 1
      and person_news.take() == [], heard)
do("stop", number=1)
check("stopping one its person set up switches it off, and leaves it there",
      not wakes()[0]["enabled"] and len(wakes()) == 2)
before = wakes()
for bad in (dict(action="set", words="x"), dict(action="set", times="9 am"),
            dict(action="set", words="x", times="teatime"),
            dict(action="set", words="x", times="9 am", days="someday"),
            dict(action="set", words="x", times="9 am", once="yesterday"),
            dict(action="set", words="x", times="9 am, 5 pm", once="tomorrow"),
            dict(action="set", words="x", times="00:00", once="today"),
            dict(action="set", number=2), dict(action="set", number=9),
            dict(action="stop", number=0)):
    r = do(**bad)
    check(f"{bad}: says why, and nothing changes",
          "Nothing changed" in r and wakes() == before, r)
app_limits.limit = lambda name: 3
r = do("set", words="Too often.", times="1 am, 2 am, 3 am")
check("the person's limit holds, and says what it is",
      "3 is the most" in r and wakes() == before, r)
check("...and ones its person set up don't count",
      "Done" in do("set", number=1) and wakes()[0]["enabled"])
do("stop", number=2)
check("stopping one it made takes it out", len(wakes()) == 1)

# ---- just once
do("set", words="Ask how the appointment went.", times="9 am", once="tomorrow")
one = wakes()[1]
tomorrow = TODAY + dt.timedelta(days=1)
check("one for a single day", one["once"] == tomorrow.isoformat()
      and "once, on " + ch.say_day(tomorrow) in do("list"), one)
check("it waits for its day", hc.not_its_day(one)
      and not hc.not_its_day(one, tomorrow))
check("a day late is better than never",
      not hc.not_its_day(one, tomorrow + dt.timedelta(days=1)))
check("the kin is told they're its own words, and when it's late",
      ch.own_words(KIN, one, "Ask.", tomorrow)
      == f"(You set this wake-up for yourself on {ch.say_day(TODAY)}.)\n\nAsk."
      and "the computer was off" in ch.own_words(
          KIN, one, "Ask.", tomorrow + dt.timedelta(days=1)))
check("its person's words are left as they are",
      ch.own_words(KIN, wakes()[0], "Write.") == "Write.")
ch.finish_once(KIN, 1, one)
check("once it's come, it's over: off, and its own task gone and no other",
      wakes()[1]["done"] and not wakes()[1]["enabled"]
      and deleted == ["Hearthkin-Sorrel-Cron-1", "Hearthkin-Sorrel-Cron-1-0"],
      (wakes()[1], deleted))
check("...and it isn't in the kin's list any more", "appointment" not in do("list"))
do("stop", number=1)
check("...and it's cleared away when the list is next written", len(wakes()) == 1)

print()
print(f"{len(_fails)} FAILED" if _fails else "ALL PASS")
sys.exit(1 if _fails else 0)
