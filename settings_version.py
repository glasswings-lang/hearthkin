# SPDX-License-Identifier: CC0-1.0
"""Which Hearthkin last wrote your settings, so an older one can say so.

Decided 9 December 2026, with the person-only settings (person_only.py).
That morning two kin's wake-ups ran a newer, unreleased Hearthkin and then
an older one against the same settings, and the older one quietly ran a kin
without its tools. Nothing told anyone. This is the plain warning the field
uses for the same problem (Firefox's "you've launched an older version"):

  * SETTINGS_VERSION goes up by one whenever a release changes where or how
    settings are kept, so that an older Hearthkin would read them wrongly.
    1 is everything before the person-only folder; 2 is the person-only
    folder with the old copies still written (expand, then contract). The
    release that stops writing the old copies makes it 3.
  * Every start of the app and every wake-up stamps the number in
    person-only/settings-version.json, with the Hearthkin version that wrote
    it, unless the stamp is already higher.
  * A Hearthkin that finds a higher number than its own says so once, at
    start, in plain words, and writes it in the logbook. It doesn't stop
    and it doesn't change anything; installing the newer one again is the
    fix, and the person decides.

The stamp lives in the person-only folder, where no kin's file tools reach,
so a kin can't lower it to hide a newer version from its person.

Hearthkin 0.13.19 and earlier never read it. The protection starts with the
release that brings it in.
"""

import json

from hearthkin_paths import config_dir

SETTINGS_VERSION = 2


def _path():
    return config_dir() / "person-only" / "settings-version.json"


def _app_version():
    try:
        from app_version import __version__
        return str(__version__)
    except Exception:
        return "unknown"


def read():
    """(version, hearthkin) as stamped, or (None, None)."""
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        v = data.get("version")
        if isinstance(v, int) and not isinstance(v, bool):
            return v, str(data.get("hearthkin") or "")
    except Exception:
        pass
    return None, None


def stamp():
    """Stamp this Hearthkin's number, never lowering one already there.
    Returns the warning for the person when the stamp is higher, else ""."""
    v, who = read()
    if v is not None and v > SETTINGS_VERSION:
        return warning(who)
    mine = _app_version()
    if v == SETTINGS_VERSION and who == mine:
        return ""
    try:
        from kin_persistence import atomic_write_json
        p = _path()
        p.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(p, {"version": SETTINGS_VERSION, "hearthkin": mine})
    except Exception:
        pass
    return ""


def warning(newer):
    newer = f"Hearthkin {newer}" if newer and newer != "unknown" else "a newer Hearthkin"
    return (f"Your settings were last saved by {newer}, which is newer than "
            f"this copy of Hearthkin ({_app_version()}). The newer one keeps "
            f"some settings in a different way, so this copy may not read all "
            f"of them as you set them: a kin's tools, who can reach it, or "
            f"where it may post. Nothing has been changed. To be safe, "
            f"install the newer Hearthkin again and open that one.")
