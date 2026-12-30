# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**clflmgr** (Claude Code Flag Manager) is a Claude Code plugin that shows Claude an instruction right when it is about to run the command the instruction is about. Instructions that only matter for one command (commit rules, a deploy checklist) then do not have to live in the project's CLAUDE.md.

The first matching attempt is blocked and returns the instruction, and a time-limited flag lets the retry through. Looking twice at a risky command is one use of this, not the point of the plugin, and it is not a security control: the retry passes whether or not Claude followed the instruction.

## Architecture

Daemon-client architecture over Unix domain sockets:

```
SessionStart hook ─→ init.py ─→ starts daemon (background process), reports rule file problems
PreToolUse hook   ─→ gate.py ─→ daemon "check" (session_id, tool, input, tool_use_id)
                                  ├─ no rule match       → no output (allowed)
                                  ├─ match + unflagged   → permissionDecision "deny" + message, set flags
                                  └─ match + all flagged → no output (allowed)
PostToolUse, PostToolUseFailure hooks ─→ done.py ─→ daemon "done" (session_id, tool_use_id)
                                  └─ clears the flags that let this call through
```

- **Daemon** (`src/daemon.py`): asyncio server, holds rules + session-scoped flags, `call_later()` for flag expiry
- **Gate hook** (`hooks/scripts/gate.py`): reads hook stdin JSON, sends check to daemon, fail-open if daemon unavailable
- **Done hook** (`hooks/scripts/done.py`): clears flags only after the call has run. A call refused at the permission prompt fires neither Post event, so its flag stays and the next attempt passes
- **Init hook** (`hooks/scripts/init.py`): starts daemon if not already running for this project, prints `systemMessage` if a rule file has problems
- **Client** (`src/client.py`): async client + CLI for daemon interaction
- **Models** (`src/models.py`): `Rule` (including matching) and `Flag` dataclasses
- **Rule files** (`src/rules.py`): reading and checking rule files
- **Shell** (`src/shell.py`): splits Bash commands for `segment_start`
- **Paths** (`src/paths.py`): shared path calculation (project hash → socket/PID paths)

Keep matching and rule checking (`models.py`, `rules.py`, `shell.py`) free of socket and daemon code.

## Isolation Model

- **Project isolation**: socket at `/tmp/clflmgr/<sha256(project_dir)[:12]>/clflmgr.sock` - one daemon per project
- **Session isolation**: flags keyed by `(session_id, rule_id)` - multiple Claude sessions in the same project don't share flag state
- **Rule sharing**: same project = same rules (plugin `config/rules.json` merged with project `.claude/clflmgr-rules.json`, project overrides)

## Rules

Rules live in `.claude/clflmgr-rules.json` (project-level) or `config/rules.json` (plugin-level fallback, empty: no rule is on by default).

```json
{
  "id": "commit-style",
  "matcher": "Bash",
  "match_mode": "segment_start",
  "pattern": "git commit\\b",
  "message": "instruction shown to Claude",
  "timeout": 60
}
```

- `pattern` is a regex matched against one field of the tool input: `command` for Bash, `file_path` for Write/Edit/Read, `pattern` for Glob/Grep. Other tools match against the whole input as JSON.
- `match_mode` is `regex` (default, `re.search` anywhere) or `segment_start` (Bash only: split at `&&`, `||`, `;`, `|`, `&` and newlines, then `re.match` each part). Heredoc bodies stay with the command that opened them and are not matched as commands.
- `matcher` must exactly match the Claude Code tool name (Bash, Write, Edit, Read, Glob, Grep).
- `timeout` defaults to 30. Minimum ~15s recommended to avoid expiring before agent retries.

When multiple rules match the same tool input, all are evaluated together: unflagged rules get their flags set at once with combined messages. Always exactly 2 attempts to pass regardless of rule count.

An invalid rule is skipped and reported at session start and by `reload`; the other rules keep working. A file that is not valid JSON keeps the daemon from starting (or keeps the old rules on `reload`).

Existing rule files must keep working unchanged: do not rename fields or change defaults.

## Running the Daemon Manually

```bash
# Start daemon for current project directory
CLFLMGR_PROJECT_DIR=$(pwd) python3 src/daemon.py

# CLI commands. The working directory selects the project, so run them from the
# project root. client.py finds its own modules; PYTHONPATH is not needed.
python3 /path/to/clflmgr/src/client.py ping
python3 /path/to/clflmgr/src/client.py list-rules
python3 /path/to/clflmgr/src/client.py list-flags
python3 /path/to/clflmgr/src/client.py reload
```

## Testing as Plugin

```bash
# Test as a local plugin from another project
claude --plugin-dir /path/to/clflmgr
```

## Gotchas

- hooks.json must be wrapped: `{"hooks": {"PreToolUse": [...]}}` - bare event names at root cause plugin load failure
- To block, `gate.py` prints `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "..."}}` and exits 0. Not `continue: false`, which ends the turn, and not exit code 2
- Quote `${CLAUDE_PLUGIN_ROOT}` in hooks.json. An unquoted path with a space makes python exit 2, which blocks every tool call
- Stale PID/socket: if the daemon exits abnormally, leftovers remain in `/tmp/clflmgr/<hash>/`. `init.py` checks PID and cleans up, but orphaned sockets may need manual deletion
- `config/rules.json` is empty by default - create project rules via the `setup-rules` skill or manually at `.claude/clflmgr-rules.json`
- After a command that runs `cd`, PostToolUse already reports the new `cwd`. `done.py` also tries `CLAUDE_PROJECT_DIR` for that reason
- `add-rule` and `remove-rule` rewrite the project rules file, so they must write skipped invalid entries back

## Hook Input (stdin JSON)

All hook scripts receive JSON via stdin from Claude Code. Common fields across all hook events:

```json
{"session_id": "...", "cwd": "/project/root", "hook_event_name": "PreToolUse"}
```

- PreToolUse/PostToolUse/PostToolUseFailure add: `tool_name`, `tool_input`, `tool_use_id`
- SessionStart adds: `source` (startup/resume/clear/compact)

## Dependencies

Pure Python stdlib - no external packages. Keep it that way unless strictly necessary.

## Development Notes

- This is a Claude Code plugin - follows plugin-dev conventions (`.claude-plugin/plugin.json`, auto-discovery for skills/hooks)
- Tests: `python3 -m unittest` from the repository root. Standard library only, must pass on Python 3.9. Each test starts its own daemon for a temporary project. No CI yet
- Bump `version` in `.claude-plugin/plugin.json` on each push with functional changes

