"""browserq: one Claude Code session at a time drives the real Chrome.

    python -m browserq acquire "upload video 3" [--wait 540] [--poll 5]
    python -m browserq release [--force]
    python -m browserq status
    python -m browserq profile set <deviceId> --label "Work" --purpose "client dashboards"
    python -m browserq profile list

Exit codes for `acquire`: 0 the browser is yours, 3 still queued (run it again:
the place in line is kept), 2 not running inside a Claude Code session.
"""

import argparse
import datetime
import sys
import time

from . import __version__, proc, state


def _who():
    session = proc.current_session()
    if session is None:
        print("browserq: no Claude Code process found above this command. "
              "Run it from a Claude Code session, or set BROWSERQ_SESSION=<pid>.", file=sys.stderr)
    return session


def _hint():
    known = state.profiles()
    if not known:
        return ("No Chrome profiles mapped yet. Map them first (see the skill): "
                "list_connected_browsers, then `browserq profile set` for each one.")
    lines = ["Mapped Chrome profiles (select_browser with the deviceId, then take a screenshot "
             "to confirm the signed-in account):"]
    for dev, p in known.items():
        lines.append("  %s  %s: %s" % (dev, p.get("label", "?"), p.get("purpose", "")))
    return "\n".join(lines)


def cmd_acquire(a):
    session = _who()
    if session is None:
        return 2
    deadline = time.time() + a.wait
    last = None
    while True:
        status, info = state.step(session, a.task)
        if status == "owner":
            print("browserq: the browser is yours (%s)." % info["task"])
            print(_hint())
            print("Release it when done: python -m browserq release")
            return 0
        if info != last:
            print("browserq: waiting, position %d in the queue" % info, flush=True)
            last = info
        if time.time() >= deadline:
            print("browserq: still queued at position %d. Run the same command again; "
                  "your place is kept while this session is alive." % info)
            return 3
        time.sleep(a.poll)


def cmd_release(a):
    session = _who()
    if session is None and not a.force:
        return 2
    ok, msg = state.release(session or {}, force=a.force)
    print("browserq: " + msg)
    return 0 if ok or "already free" in msg else 1


def cmd_status(_a):
    with state.mutex():
        lock = state.lock_holder()
        queue = state.live_queue()
    now = time.time()
    if lock:
        print("holder: session %s, task '%s', for %d min" % (
            lock["session"]["pid"], lock["task"], (now - lock["since"]) // 60))
    else:
        print("holder: none (the browser is free)")
    for i, e in enumerate(queue, 1):
        print("  %d. session %s, task '%s', waiting %d min" % (
            i, e["session"]["pid"], e["task"], (now - e["since"]) // 60))
    return 0


def cmd_profile(a):
    if a.action == "set":
        p = state.set_profile(a.device_id, a.label, a.purpose, datetime.date.today().isoformat())
        print("saved %s: %s (%s)" % (a.device_id, p["label"], p["purpose"]))
        return 0
    print(_hint())
    return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(prog="browserq", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("acquire", help="queue for the browser and wait for your turn")
    p.add_argument("task")
    p.add_argument("--wait", type=float, default=540, help="seconds to wait before returning (default 540)")
    p.add_argument("--poll", type=float, default=5)
    p.set_defaults(fn=cmd_acquire)
    p = sub.add_parser("release", help="free the browser and leave the queue")
    p.add_argument("--force", action="store_true", help="free it even if another session holds it")
    p.set_defaults(fn=cmd_release)
    sub.add_parser("status", help="who holds the browser and who is waiting").set_defaults(fn=cmd_status)
    p = sub.add_parser("profile", help="map Chrome profiles (deviceId -> what it is for)")
    p.add_argument("action", choices=["set", "list"])
    p.add_argument("device_id", nargs="?")
    p.add_argument("--label", default="")
    p.add_argument("--purpose", default="")
    p.set_defaults(fn=cmd_profile)
    a = ap.parse_args(argv)
    if a.cmd == "profile" and a.action == "set" and not a.device_id:
        ap.error("profile set needs a deviceId")
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
