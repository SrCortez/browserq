"""Fail-closed entry point for the browserq PreToolUse hook.

Claude Code blocks a tool call only when the hook exits with 2. Any other
non-zero exit (for example ``python -m browserq.hook`` when browserq is not
importable) lets the call through, so a broken install would silently turn
the queue off. This file needs nothing but the standard library: it puts its
own folder on ``sys.path`` and turns every failure into exit 2.

Use it by absolute path:  python /path/to/claude-browser-queue/hook_guard.py
"""
import os
import sys


def run() -> int:
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from browserq.hook import main
        code = main()
    except SystemExit as e:  # main() may call sys.exit
        code = e.code
    except BaseException as e:  # noqa: BLE001 - fail closed on anything
        print(f"BLOCKED by browserq: the hook could not run ({e!r}). "
              "Fix the install or remove the hook.", file=sys.stderr)
        return 2
    # only 0 (allow) and 2 (block) are meaningful; anything else would allow
    return 0 if code in (0, None) else 2


if __name__ == "__main__":
    sys.exit(run())
