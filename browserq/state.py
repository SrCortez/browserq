"""Lock, queue and profile map, stored as small JSON files.

Location: $BROWSERQ_HOME, or ~/.browserq. It sits outside any project and outside
AppData on purpose: on Windows, scheduled tasks and app-sandboxed shells can see
different AppData folders, while the home folder is the same for all of them.

Every read-modify-write runs under a cross-process mutex (a file created with
O_EXCL). A mutex left by a dead process expires after MUTEX_EXPIRES seconds.
"""

import contextlib
import json
import os
import time
from pathlib import Path

from . import proc

MUTEX_EXPIRES = 30


def home():
    base = os.environ.get("BROWSERQ_HOME")
    path = Path(base) if base else Path.home() / ".browserq"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _unlink(path):
    # Windows can refuse an unlink for a moment (antivirus, late handle).
    for _ in range(5):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.05)


@contextlib.contextmanager
def mutex(wait_max=10.0):
    path = home() / "mutex"
    deadline = time.time() + wait_max
    while True:
        try:
            os.close(os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):
            # PermissionError: on Windows, creating a file whose delete is still pending.
            try:
                if time.time() - path.stat().st_mtime > MUTEX_EXPIRES:
                    _unlink(path)
                    continue
            except OSError:
                pass
            if time.time() >= deadline:
                raise TimeoutError("browserq state is busy; try again")
            time.sleep(0.02)
    try:
        yield
    finally:
        _unlink(path)


def read_json(name, default):
    path = home() / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def write_json(name, data):
    """Atomic write: a crash mid-write must not leave half a JSON file."""
    path = home() / name
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def same(a, b):
    return bool(a and b) and a.get("pid") == b.get("pid") and a.get("created") == b.get("created")


# Lock

def lock_holder(alive=proc.alive):
    """The live lock, or None. A lock whose session died is dropped here."""
    lock = read_json("lock.json", None)
    if lock and not alive(lock.get("session")):
        (home() / "lock.json").unlink(missing_ok=True)
        return None
    return lock


# Queue

def live_queue(alive=proc.alive):
    """Queue without entries whose session is gone. Call under mutex."""
    queue = read_json("queue.json", [])
    kept = [e for e in queue if alive(e.get("session"))]
    if len(kept) != len(queue):
        write_json("queue.json", kept)
    return kept


def step(session, task, alive=proc.alive, now=None):
    """One waiting step for `session`. Returns ("owner", lock) or ("waiting", position).

    The first call puts the session at the end of the queue. Later calls keep its
    place, so a command that times out and is run again does not lose its turn.
    """
    now = time.time() if now is None else now
    with mutex():
        lock = lock_holder(alive)
        if lock and same(lock["session"], session):
            return "owner", lock
        queue = live_queue(alive)
        if not any(same(e["session"], session) for e in queue):
            queue.append({"session": session, "task": task, "since": now})
            write_json("queue.json", queue)
        position = next(i for i, e in enumerate(queue, 1) if same(e["session"], session))
        if lock is None and position == 1:
            lock = {"session": session, "task": task, "since": now}
            write_json("lock.json", lock)
            write_json("queue.json", queue[1:])
            return "owner", lock
        return "waiting", position


def release(session, force=False, alive=proc.alive):
    """Free the lock if `session` holds it (or always, with force). Also leaves the queue."""
    with mutex():
        lock = lock_holder(alive)
        queue = live_queue(alive)
        left = [e for e in queue if not same(e["session"], session)]
        if len(left) != len(queue):
            write_json("queue.json", left)
        if lock is None:
            return False, "the browser was already free"
        if not force and not same(lock["session"], session):
            return False, "the browser belongs to another session (%s); use --force only if you checked it" % lock.get("task")
        (home() / "lock.json").unlink(missing_ok=True)
        return True, "browser released"


# Profiles

def profiles():
    """{deviceId: {"label", "purpose", "checked"}} written by the mapping step."""
    return read_json("profiles.json", {})


def set_profile(device_id, label, purpose, today):
    with mutex():
        data = profiles()
        data[device_id] = {"label": label, "purpose": purpose, "checked": today}
        write_json("profiles.json", data)
    return data[device_id]
