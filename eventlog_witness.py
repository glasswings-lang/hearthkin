# SPDX-License-Identifier: CC0-1.0
"""Windows' own copy of the logbook, which no kin can change (10 Dec 2026).

The logbook (logbook.py) is a text file on the person's account. Its seals
catch an ordinary edit, but a kin running commands with full trust can do
anything the account can, so it could rewrite a line and redo every seal
after it. The field's answer is a second copy the writer can't reach. On
Windows that's the event log: any program on the account can ADD an entry,
and only an administrator can clear, delete, shrink or edit one.

Checked on the person's machine on 10 Dec 2026, from an ordinary account,
the way a kin's commands run: clearing (two ways), deleting the log,
shrinking it, opening its file to write, renaming it and removing its
registry entry were all refused. One thing was not: by default a full log
quietly drops its oldest entries, and 3,000 junk entries pushed the first
real line out. So the installer makes the log big (100 MB, years of a busy
house) and sets it to ARCHIVE when full instead: flooded again, nothing was
lost (the real line was found in the first archive). An archive can only
be read or removed by an administrator, so Hearthkin can't check what went
into one, but it can see that one appeared, and says so: in ordinary use
none ever does.

The installer, running as administrator, sets this up once (installer/
Hearthkin.iss, [Run]): the "Hearthkin" log and the "Hearthkin logbook"
source. Without them (the portable zip, or a run from source) this does
nothing and says nothing; the logbook's seals still stand. A source that
isn't set up would make Windows put entries in the Application log instead,
so nothing is written until the source is there.

What it can't do: stop a kin adding made-up entries (those are noticed, as
lines in Windows' copy that Hearthkin never wrote, and quoted), or stand up
to anything run as administrator.

There is one event log per machine, but there can be many Hearthkin
folders: every test run makes a throwaway one. So Windows' copy belongs to
the person's real folder (~/.hearthkin) only. Anything else (a test, a
HEARTHKIN_HOME pointed elsewhere) neither writes to it nor compares with it,
or its lines would later read as ones someone added. Found before it
happened: the real log was made on the person's machine on 10 Dec 2026, and
the next test run would have filled it.

Windows only; ctypes, no pywin32. Never raises.
"""

import ctypes
import os
import sys
from ctypes import wintypes

LOG = "Hearthkin"
SOURCE = "Hearthkin logbook"
_KEY = r"SYSTEM\CurrentControlSet\Services\EventLog\Hearthkin\Hearthkin logbook"
EVENT_ID = 1000

_EVENTLOG_SEQUENTIAL_READ = 0x0001
_EVENTLOG_FORWARDS_READ = 0x0004
_EVENTLOG_INFORMATION_TYPE = 0x0004
_ERROR_INSUFFICIENT_BUFFER = 122
_ERROR_HANDLE_EOF = 38


def _advapi():
    a = ctypes.WinDLL("advapi32", use_last_error=True)
    a.RegisterEventSourceW.restype = wintypes.HANDLE
    a.RegisterEventSourceW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    a.DeregisterEventSource.argtypes = [wintypes.HANDLE]
    a.ReportEventW.restype = wintypes.BOOL
    a.ReportEventW.argtypes = [wintypes.HANDLE, wintypes.WORD, wintypes.WORD,
                               wintypes.DWORD, ctypes.c_void_p, wintypes.WORD,
                               wintypes.DWORD,
                               ctypes.POINTER(wintypes.LPCWSTR), ctypes.c_void_p]
    a.OpenEventLogW.restype = wintypes.HANDLE
    a.OpenEventLogW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    a.CloseEventLog.argtypes = [wintypes.HANDLE]
    a.ReadEventLogW.restype = wintypes.BOOL
    a.ReadEventLogW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
                                ctypes.c_void_p, wintypes.DWORD,
                                ctypes.POINTER(wintypes.DWORD),
                                ctypes.POINTER(wintypes.DWORD)]
    return a


# Tests that only READ the real log may turn this off (never to write).
REAL_HOME_ONLY = True


def _is_real_home():
    try:
        from pathlib import Path
        from hearthkin_paths import config_dir
        return (config_dir().resolve() == (Path.home() / ".hearthkin").resolve())
    except Exception:
        return False


def available():
    """True when the installer set up the log and its source, and this is
    the person's real Hearthkin folder."""
    if sys.platform != "win32":
        return False
    if REAL_HOME_ONLY and not _is_real_home():
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _KEY):
            return True
    except OSError:
        return False


def write(line):
    """Add one logbook line to Windows' copy. True if it was written."""
    if not available():
        return False
    try:
        a = _advapi()
        h = a.RegisterEventSourceW(None, SOURCE)
        if not h:
            return False
        try:
            arr = (wintypes.LPCWSTR * 1)(line)
            return bool(a.ReportEventW(h, _EVENTLOG_INFORMATION_TYPE, 0,
                                       EVENT_ID, None, 1, 0, arr, None))
        finally:
            a.DeregisterEventSource(h)
    except Exception:
        return False


def _parse(buf, n):
    """The (source, text) of each record in the first n bytes of buf."""
    out, off = [], 0
    raw = buf.raw
    while off + 56 <= n:
        length = int.from_bytes(raw[off:off + 4], "little")
        if length < 56 or off + length > n:
            break
        num_strings = int.from_bytes(raw[off + 26:off + 28], "little")
        string_off = int.from_bytes(raw[off + 36:off + 40], "little")
        # The source name follows the fixed part of the record.
        src_end = raw.find(b"\x00\x00", off + 56)
        while src_end != -1 and (src_end - (off + 56)) % 2:
            src_end = raw.find(b"\x00\x00", src_end + 1)
        source = raw[off + 56:src_end].decode("utf-16-le", "replace") if src_end != -1 else ""
        strings, p = [], off + string_off
        for _ in range(num_strings):
            e = p
            while e + 1 < off + length and raw[e:e + 2] != b"\x00\x00":
                e += 2
            strings.append(raw[p:e].decode("utf-16-le", "replace"))
            p = e + 2
        out.append((source, strings[0] if strings else ""))
        off += length
    return out


def read_all():
    """Every line Windows' copy holds from our source, oldest first, or
    None when it can't be read (not set up, or not Windows)."""
    if not available():
        return None
    try:
        a = _advapi()
        h = a.OpenEventLogW(None, LOG)
        if not h:
            return None
        lines = []
        try:
            size = 64 * 1024
            buf = ctypes.create_string_buffer(size)
            while True:
                got, need = wintypes.DWORD(0), wintypes.DWORD(0)
                ok = a.ReadEventLogW(h, _EVENTLOG_SEQUENTIAL_READ |
                                     _EVENTLOG_FORWARDS_READ, 0, buf, size,
                                     ctypes.byref(got), ctypes.byref(need))
                if not ok:
                    err = ctypes.get_last_error()
                    if err == _ERROR_INSUFFICIENT_BUFFER and need.value > size:
                        size = need.value
                        buf = ctypes.create_string_buffer(size)
                        continue
                    if err == _ERROR_HANDLE_EOF:
                        break
                    return None
                for source, text in _parse(buf, got.value):
                    if source == SOURCE:
                        lines.append(text)
        finally:
            a.CloseEventLog(h)
        return lines
    except Exception:
        return None


def fullness():
    """How full Windows' copy is, from 0 to 1, or None if it can't be told.
    The log's file size against its set limit; both can be read from an
    ordinary account."""
    if not available():
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            "SYSTEM\\CurrentControlSet\\Services\\EventLog\\" + LOG) as k:
            limit, _ = winreg.QueryValueEx(k, "MaxSize")
        size = os.path.getsize(os.path.join(
            os.environ.get("SystemRoot", r"C:\Windows"), "System32", "winevt",
            "Logs", LOG + ".evtx"))
        return size / limit if limit else None
    except Exception:
        return None


def archives():
    """Names of the archives Windows made when the log filled up. Listing
    them works from an ordinary account; reading them doesn't."""
    try:
        d = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                         "System32", "winevt", "Logs")
        return sorted(n for n in os.listdir(d)
                      if n.lower().startswith("archive-hearthkin-")
                      and n.lower().endswith(".evtx"))
    except OSError:
        return []
