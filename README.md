# browserq

Several Claude Code sessions, one real Chrome. `browserq` makes the sessions take
turns, and a hook blocks the ones that skip the line.

The Claude in Chrome extension drives one Chrome at a time for the whole account.
When two sessions use it together, one switches the other's tab, profile or
signed-in account in the middle of a task. This happened to us often enough to
build a lock, then a queue so sessions could wait unattended overnight.

Standard library only (Python 3.9+). Tested on Windows 11; Linux and macOS use `ps`
for the process lookup.

## How it works

- **Queue.** `python -m browserq acquire "task"` puts the session in line and returns
  when it is its turn (exit 0). If the wait limit passes first, it returns exit 3 and
  keeps the place, so the session simply runs it again. A session can wait for hours
  with nobody at the keyboard.
- **Owner is the session, not the command.** The lock records the Claude Code process
  (PID plus creation time) that ran `acquire`. When that session ends, the next one
  in line takes over. No heartbeat to forget, and a recycled PID is not mistaken for
  the old owner.
- **Hook.** A `PreToolUse` hook on `mcp__claude-in-chrome__*` blocks write actions
  (click, type, navigate, JavaScript) from any session that does not hold the lock.
  Screenshots and page reads always pass. Unknown tool names take the strict path.
- **Profile map.** The skill tells Claude to map each Chrome profile once: deviceId
  (labels like "Browser 2" change on every reconnect), profile name, signed-in account
  read from the screen, and what the user uses it for. When the map exists, the hook
  blocks `select_browser` to an unmapped deviceId, so work does not land in the wrong
  profile.

State lives in `~/.browserq/` (or `$BROWSERQ_HOME`), on your machine only.

The desktop app's built-in browser (`mcp__Claude_Browser__*`) is isolated per session,
so it is not locked.

## Install

```bash
git clone https://github.com/SrCortez/browserq
```

No dependencies beyond the Python 3 standard library. Run the commands from the clone
(`python -m browserq ...`), or `pip install -e .` to get `browserq` on the PATH.

Add the hook to `~/.claude/settings.json` (all projects) or a project's
`.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "mcp__claude-in-chrome__.*",
        "hooks": [{ "type": "command", "command": "python /path/to/browserq/hook_guard.py" }]
      }
    ]
  }
}
```

Point the command at `hook_guard.py` by absolute path, not at `python -m browserq.hook`.
Claude Code blocks a call only when the hook exits with 2; any other failure lets it
through. `hook_guard.py` turns every failure (module not found, crash, bad input) into
exit 2, so a broken install blocks the browser instead of silently switching the queue
off. If `python` itself is missing, nothing can run and the call goes through: check
that the command works once (it should exit 0 and print nothing):

```text
echo {} | python /path/to/hook_guard.py                  cmd, bash, zsh
cmd /c "echo {} | python C:\path\to\hook_guard.py"       Windows PowerShell
```

Windows PowerShell 5.1 does not pass `{}` through the pipe as JSON, so the direct form
exits 2 there even when the install is fine.

Copy `skill/browser-queue/` to `~/.claude/skills/` so every session knows the routine.

## Commands

```text
python -m browserq acquire "<task>" [--wait 540] [--poll 5]   wait for your turn
python -m browserq release [--force]                         give the browser back
python -m browserq status                                    holder and queue
python -m browserq profile set <deviceId> --label L --purpose P
python -m browserq profile list
```

`acquire` exits 0 (yours), 3 (still queued, run again) or 2 (not inside a Claude Code
session; set `BROWSERQ_SESSION=<pid>` to override).

## Limits

- The hook cannot see the screen. It knows who holds the browser, not which account
  is signed in. The skill asks Claude to take a screenshot and confirm the account
  after `select_browser`.
- One machine per state folder. Two computers on the same Claude account each need
  their own queue, and should only select their own Chrome.
- A session that holds the browser and then idles keeps it. `status` shows how long;
  `release --force` frees it after you check.

## Tests

```bash
python -m pip install pytest
python -m pytest tests
```

This runs all 20 tests. `python -m unittest discover -s tests` runs only 17: it skips
the 3 tests of `hook_guard.py`.

## License

MIT
