"""Which Claude Code session is running this command, and is a session still alive.

A session is identified by the first `claude` / `claude.exe` process above the
current one, plus its creation time (so a recycled PID is not mistaken for the
old owner). Standard library only.

On Windows `os.kill(pid, 0)` is not an existence test (it sends CTRL_C_EVENT and
fails on console-less processes even when they are alive), so liveness goes
through OpenProcess / GetExitCodeProcess instead.
"""

import os
import subprocess
import sys

WIN = sys.platform == "win32"
_TH32CS_SNAPPROCESS = 0x2
_QUERY_LIMITED = 0x1000
_STILL_ACTIVE = 259
_ACCESS_DENIED = 5


def _k32():
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k, ctypes, wintypes, Entry


def process_table():
    """{pid: (parent_pid, executable_name)} for every process."""
    if WIN:
        k, ctypes, _, Entry = _k32()
        snap = k.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
        table = {}
        e = Entry()
        e.dwSize = ctypes.sizeof(e)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            table[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile)
            ok = k.Process32NextW(snap, ctypes.byref(e))
        k.CloseHandle(snap)
        return table
    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,comm="], capture_output=True, text=True).stdout
    table = {}
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            table[int(parts[0])] = (int(parts[1]), os.path.basename(parts[2]))
    return table


def created(pid):
    """Process creation time as an int, or None when it cannot be read."""
    if WIN:
        k, ctypes, wintypes, _ = _k32()
        h = k.OpenProcess(_QUERY_LIMITED, False, pid)
        if not h:
            return None
        try:
            c, x, kk, u = (wintypes.FILETIME() for _ in range(4))
            if not k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(x), ctypes.byref(kk), ctypes.byref(u)):
                return None
            return (c.dwHighDateTime << 32) | c.dwLowDateTime
        finally:
            k.CloseHandle(h)
    out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return hash(out) if out else None


def exists(pid):
    if not WIN:
        try:
            os.kill(pid, 0)
            return True
        except PermissionError:
            return True
        except OSError:
            return False
    k, ctypes, wintypes, _ = _k32()
    h = k.OpenProcess(_QUERY_LIMITED, False, pid)
    if not h:
        return ctypes.get_last_error() == _ACCESS_DENIED
    try:
        code = wintypes.DWORD()
        if not k.GetExitCodeProcess(h, ctypes.byref(code)):
            return True
        return code.value == _STILL_ACTIVE
    finally:
        k.CloseHandle(h)


def is_claude(name):
    return name.lower() in ("claude", "claude.exe")


def current_session(pid=None, table=None):
    """{"pid", "created"} of the Claude Code process above `pid`, or None.

    BROWSERQ_SESSION=<pid> overrides the lookup (useful in tests and wrappers).
    """
    forced = os.environ.get("BROWSERQ_SESSION")
    if forced and forced.isdigit():
        return {"pid": int(forced), "created": created(int(forced))}
    pid = os.getpid() if pid is None else pid
    table = process_table() if table is None else table
    seen = set()
    while pid in table and pid not in seen:
        seen.add(pid)
        parent, name = table[pid]
        if is_claude(name):
            return {"pid": pid, "created": created(pid)}
        pid = parent
    return None


def alive(identity):
    """True when the process exists and is the same one (creation time matches)."""
    if not isinstance(identity, dict) or not isinstance(identity.get("pid"), int):
        return False
    if not exists(identity["pid"]):
        return False
    want = identity.get("created")
    if want is None:
        return True
    now = created(identity["pid"])
    return now is None or now == want
