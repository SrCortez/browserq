---
name: browser-queue
description: Use before any Claude in Chrome action (mcp__claude-in-chrome__*). Maps the user's Chrome profiles once, then queues this session for the shared browser so several sessions can wait their turn, even with nobody at the keyboard.
---

# Browser queue

The Claude in Chrome extension drives one real Chrome at a time for the whole
account. Two sessions that use it together switch each other's tabs, profiles
and signed-in accounts. This skill makes sessions take turns.

## 1. Map the Chrome profiles (once, and when a new one shows up)

Run `python -m browserq profile list`. If it says no profiles are mapped, or
`list_connected_browsers` shows a deviceId that is not in the list:

1. Call `list_connected_browsers`. Labels such as "Browser 2" change on every
   reconnect. The deviceId is the stable identifier.
2. For each deviceId, `select_browser` it and take a screenshot. Read the profile
   name and the signed-in account from the screen. Do not guess them.
3. Ask the user what this profile is for: which work, which accounts, which
   sites. With one profile, still record it.
4. Save it:
   `python -m browserq profile set <deviceId> --label "<profile name>" --purpose "<what it is for>"`

The map lives in `~/.browserq/profiles.json` on the user's machine. Never copy
account names or deviceIds into project files or commits.

Mapping needs the browser too, so acquire it first (step 2).

## 2. Take your turn

Before the first write action (click, type, navigate, form input, JavaScript):

```bash
python -m browserq acquire "<short task name>"
```

- Exit 0: the browser is yours. The output lists the mapped profiles. Pick the
  profile whose purpose matches the task, `select_browser` it, and take a
  screenshot to confirm the account before you change anything.
- Exit 3: another session holds it and you are still in line. Run the same
  command again. Your place is kept while this session is alive. This is how a
  session waits unattended: keep re-running `acquire` until it returns 0.
- Exit 2: you are not inside a Claude Code session.

Read-only tools (screenshot, read_page, tab list) work without a turn.

## 3. Give it back

As soon as the browser work is done, and before long non-browser work:

```bash
python -m browserq release
```

A session that ends without releasing frees the browser automatically: the next
session in line takes over once the old session's process is gone.

`python -m browserq status` shows who holds the browser and who waits. Use
`release --force` only after you have checked that the holder is really stuck,
and say so to the user.
