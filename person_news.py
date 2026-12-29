# SPDX-License-Identifier: CC0-1.0
"""One line for the person about something a kin did by itself, said once.

With Hearthkin open, it's said straight away (the status line, and NVDA). A kin on
a wake-up runs in a program of its own, and Hearthkin may be closed: then the line
waits in a file, and is said when the window next looks (the same half-minute look
that picks up wake-ups) or next opens. Either way it's in the logbook."""

import json
import threading

from hearthkin_paths import config_dir

listeners = []
_LOCK = threading.Lock()


def _file():
    return config_dir() / "person_news.jsonl"


def tell(sentence):
    """Never raises: news must not undo what it's about."""
    try:
        import logbook
        logbook.record(sentence)
    except Exception:
        pass
    for fn in list(listeners):
        try:
            fn(sentence)
            return
        except Exception:
            pass
    try:
        with _LOCK, open(_file(), "a", encoding="utf-8") as f:
            f.write(json.dumps(sentence, ensure_ascii=False) + "\n")
    except Exception:
        pass


def take():
    """What's waiting, and it's not waiting any more."""
    p = _file()
    if not p.exists():
        return []
    try:
        aside = p.with_suffix(".reading")
        p.replace(aside)
        out = [json.loads(line) for line in
               aside.read_text(encoding="utf-8").splitlines() if line.strip()]
        aside.unlink()
        return [s for s in out if isinstance(s, str)]
    except Exception:
        return []
