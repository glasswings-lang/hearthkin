# SPDX-License-Identifier: CC0-1.0
"""Keys and passwords in Windows' own password store (10 Dec 2026).

docs/design/person-only-settings.md, section 3, and the person's four steps
(docs/private/person-only-decisions-2026-12-09.md, 10 Dec):

  1. list every key and every copy, changing nothing (done by hand: the
     secrets map in docs/private);
  2. copy each into the Windows password store (Credential Manager), the
     old copies untouched;   <- this module, and copy_all() below
  3. prove each works from the store;
  4. blank the old copies only when the person says so.

The person has no other copy of its five API keys, so nothing here ever
removes or changes an old copy. Hearthkin goes on READING every key exactly
where it did; this only puts a second copy in the store and reads it back
to check it's identical. Switching the reads over to the store is a later
step, after step 3.

What the store is for: a secret there isn't a file. No file tool shows it,
no backup or copy of a folder carries it, no kin reads it by opening the
wrong file. What it isn't: a wall against a kin running commands at full
trust, which runs as the person and can ask the store as Hearthkin does
(the design doc's section 6, "honest limits").

Names, one generic credential each, "Hearthkin/<kind>/<name>":
  Hearthkin/telegram-bot/<kin>, Hearthkin/discord-bot/<kin>,
  Hearthkin/park-password/<kin>, Hearthkin/api-key/<provider>.

Only the person's real ~/.hearthkin copies anything (the same reason as the
event log: the store is one per account, and a test's throwaway folder must
never put made-up keys in it). Tests use their own prefix and clean up.

Windows only (ctypes on advapi32's Cred* functions). Never raises; never
logs or prints a secret.
"""

import ctypes
import hashlib
import sys
from ctypes import wintypes

PREFIX = "Hearthkin"
_CRED_TYPE_GENERIC = 1
_CRED_PERSIST_LOCAL_MACHINE = 2
_ERROR_NOT_FOUND = 1168


class _CREDENTIAL(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


def _api():
    a = ctypes.WinDLL("advapi32", use_last_error=True)
    a.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIAL), wintypes.DWORD]
    a.CredWriteW.restype = wintypes.BOOL
    a.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                            ctypes.POINTER(ctypes.POINTER(_CREDENTIAL))]
    a.CredReadW.restype = wintypes.BOOL
    a.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    a.CredDeleteW.restype = wintypes.BOOL
    a.CredFree.argtypes = [ctypes.c_void_p]
    return a


def target(kind, name, prefix=None):
    return f"{prefix or PREFIX}/{kind}/{name}"


def fingerprint(value):
    """Eight characters that match copies of a secret without showing it."""
    return hashlib.sha256(str(value).strip().encode("utf-8")).hexdigest()[:8]


def put(kind, name, value, prefix=None):
    """Store `value`. True if Windows took it."""
    if sys.platform != "win32" or not value:
        return False
    try:
        a = _api()
        blob = str(value).encode("utf-16-le")
        buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        c = _CREDENTIAL()
        c.Type = _CRED_TYPE_GENERIC
        c.TargetName = target(kind, name, prefix)
        c.Comment = "Kept by Hearthkin. Its copy in Hearthkin's files is kept too, until you say."
        c.CredentialBlobSize = len(blob)
        c.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
        c.Persist = _CRED_PERSIST_LOCAL_MACHINE
        c.UserName = "Hearthkin"
        return bool(a.CredWriteW(ctypes.byref(c), 0))
    except Exception:
        return False


def get(kind, name, prefix=None):
    """The stored value, or None."""
    if sys.platform != "win32":
        return None
    try:
        a = _api()
        p = ctypes.POINTER(_CREDENTIAL)()
        if not a.CredReadW(target(kind, name, prefix), _CRED_TYPE_GENERIC, 0,
                           ctypes.byref(p)):
            return None
        try:
            c = p.contents
            raw = ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize)
            return raw.decode("utf-16-le")
        finally:
            a.CredFree(p)
    except Exception:
        return None


def delete(kind, name, prefix=None):
    """Remove one. Used by tests on their own prefix; Hearthkin itself never
    removes a key in this step."""
    if sys.platform != "win32":
        return False
    try:
        return bool(_api().CredDeleteW(target(kind, name, prefix),
                                       _CRED_TYPE_GENERIC, 0))
    except Exception:
        return False


def copy_in(kind, name, value, prefix=None):
    """Copy one secret into the store and read it back. Returns "same"
    (already there, identical), "copied" (written and read back identical),
    "changed" (the store held a different value; now replaced with the one
    Hearthkin uses, and read back identical), or "failed"."""
    if not value:
        return "failed"
    have = get(kind, name, prefix)
    if have == value:
        return "same"
    if not put(kind, name, value, prefix):
        return "failed"
    if get(kind, name, prefix) != value:
        return "failed"
    return "changed" if have is not None else "copied"


# ── Step 2: copy every key Hearthkin uses into the store ─────────────────

_PLAIN = {
    "telegram-bot": "{name}'s Telegram bot token",
    "discord-bot": "{name}'s Discord bot token",
    "park-password": "{name}'s park password",
    "api-key": "the {name} API key",
}


def _is_real_home():
    try:
        from pathlib import Path
        from hearthkin_paths import config_dir
        return config_dir().resolve() == (Path.home() / ".hearthkin").resolve()
    except Exception:
        return False


def _provider_names():
    import os
    from pathlib import Path
    names = {"openrouter"}
    for k in os.environ:
        if k.upper().endswith("_API_KEY") and len(k) > 8:
            names.add(k[:-8].lower().replace("_", "-"))
    try:
        for p in (Path.home() / ".ai_programs").glob("*_key.json"):
            names.add(p.name[:-len("_key.json")])
    except OSError:
        pass
    try:
        from kin_persistence import load_api_providers
        names.update(n for n, _url in load_api_providers())
    except Exception:
        pass
    return sorted(names)


def gather():
    """[(kind, name, value)] for every secret Hearthkin uses today, read
    from where Hearthkin reads it (each living kin's settings, the API key
    files and environment variables)."""
    out = []
    try:
        from kin_persistence import list_agents, load_agent_config
        for kin in list_agents():
            try:
                cfg = load_agent_config(kin)
            except Exception:
                continue
            for kind, section in (("telegram-bot", "telegram"),
                                  ("discord-bot", "discord")):
                sec = cfg.get(section) if isinstance(cfg.get(section), dict) else {}
                tok = str(sec.get("bot_token") or "").strip()
                if tok:
                    out.append((kind, kin, tok))
            pw = str(cfg.get("park_password") or "").strip()
            if pw:
                out.append(("park-password", kin, pw))
    except Exception:
        pass
    try:
        from llm_backend import resolve_provider_key
        for name in _provider_names():
            key = (resolve_provider_key(name) or "").strip()
            if key:
                out.append(("api-key", name, key))
    except Exception:
        pass
    return out


def copy_all(secrets=None, prefix=None, record=True):
    """Step 2. Copy each secret into the store and read it back; change
    nothing else. Writes one logbook line saying what was copied (never a
    value). Returns [(kind, name, outcome)]. Only for the person's real
    folder unless `secrets` and a test `prefix` are given."""
    if secrets is None:
        if not _is_real_home():
            return []
        secrets = gather()
    results = [(k, n, copy_in(k, n, v, prefix)) for k, n, v in secrets]
    if record:
        try:
            import logbook
            said = lambda o: [_PLAIN[k].format(name=n)          # noqa: E731
                              for k, n, out in results if out == o]
            bits = []
            if said("copied"):
                bits.append("Hearthkin copied these into Windows' password "
                            "store, and read each back to check it matches: "
                            + ", ".join(said("copied")) + ".")
            if said("changed"):
                bits.append("Windows' password store held an older value "
                            "for these, now updated to the one Hearthkin "
                            "uses: " + ", ".join(said("changed")) + ".")
            if said("failed"):
                bits.append("Hearthkin couldn't copy these into Windows' "
                            "password store: " + ", ".join(said("failed"))
                            + ". It will try again next time it starts.")
            if bits:
                logbook.record(" ".join(bits) + " Nothing was removed: "
                               "Hearthkin still uses its old copies until "
                               "you say otherwise.")
        except Exception:
            pass
    return results
