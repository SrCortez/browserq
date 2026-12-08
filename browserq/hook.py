"""Claude Code PreToolUse hook: refuse Chrome actions from a session that does not hold the browser.

Register it for the Claude in Chrome tools (see README). Exit code 2 blocks the
call and shows the reason to the agent; exit 0 allows it.

Rules, in order:
1. Not a Claude in Chrome tool: allow. The desktop app's built-in browser
   (mcp__Claude_Browser__*) is isolated per session, so sessions cannot collide there.
2. Read-only tools and actions (screenshot, read_page, tab list...): allow. They are
   how a session looks at the screen, and they change nothing.
3. select_browser to a deviceId that is not in the profile map, when a map exists:
   block, and ask for the profile to be mapped first.
4. Anything else: allow only when this session holds the browser lock.

An unknown tool name falls into rule 4 (the strict path), never into rule 2. Input
that is not valid JSON blocks everything, reads included.
"""

import json
import sys

from . import proc, state

PREFIX = "mcp__claude-in-chrome__"

READ_TOOLS = frozenset({
    "read_page", "find", "get_page_text", "read_console_messages", "read_network_requests",
    "list_connected_browsers", "tabs_context_mcp",
})
READ_ACTIONS = frozenset({"screenshot", "zoom", "wait", "scroll_to", "hover"})


def decide(event, session=None, holder=None, known=None):
    """Return (allow, reason). Arguments other than `event` are for tests."""
    tool = event.get("tool_name", "")
    if not tool.startswith(PREFIX):
        return True, ""
    short = tool[len(PREFIX):]
    args = event.get("tool_input") or {}

    if short in READ_TOOLS or args.get("action") in READ_ACTIONS:
        return True, ""

    if short == "select_browser":
        known = state.profiles() if known is None else known
        device = args.get("deviceId") or args.get("device_id") or ""
        if known and device not in known:
            return False, ("deviceId %s is not in the profile map. Ask the user which Chrome profile this is "
                           "and what it is for, then run: python -m browserq profile set %s --label ... --purpose ..."
                           % (device, device))

    session = proc.current_session() if session is None else session
    if holder is None:
        with state.mutex():
            holder = state.lock_holder()
    if holder is None:
        return False, 'the browser is not locked. Run: python -m browserq acquire "<task>"'
    if not session or not state.same(holder["session"], session):
        return False, ("the browser belongs to another session (task '%s'). Wait for it: "
                       'python -m browserq acquire "<task>"' % holder.get("task"))
    return True, ""


def main(stdin_text=None):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    text = sys.stdin.read() if stdin_text is None else stdin_text
    try:
        event = json.loads(text or "{}")
    except json.JSONDecodeError:
        print("BLOCKED by browserq: the hook input is not valid JSON (reads are blocked too).", file=sys.stderr)
        return 2
    try:
        allow, reason = decide(event)
    except Exception as exc:  # an exception would exit 1, which Claude Code treats as allow
        allow, reason = False, "browserq could not check the lock (%s)" % exc
    if allow:
        return 0
    print("BLOCKED by browserq: " + reason, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
