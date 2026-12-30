# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**clflmgr** (Claude Code Flag Manager) is a Claude Code plugin that implements flag-based tool gating. Instead of outright blocking tool usage via hooks, it injects a warning prompt on first attempt, sets a time-limited flag, and allows the retry to pass through. Flags auto-expire after a configurable timeout.

## Architecture

Daemon-client architecture over Unix domain sockets:

```
SessionStart hook ─→ init.py ─→ starts daemon (background process)
PreToolUse hook   ─→ gate.py ─→ daemon.check(session_id, tool, input)
                                  ├─ no rule match    → {"continue": true}
                                  ├─ match + all flagged → {"continue": true}, consume flags
                                  └─ match + unflagged   → {"continue": false, "stopReason": "..."}
```

- **Daemon** (`src/daemon.py`): asyncio server, manages rules + session-scoped flags, `call_later()` for flag expiry
- **Gate hook** (`hooks/scripts/gate.py`): reads hook stdin JSON, sends check to daemon, fail-open if daemon unavailable
- **Init hook** (`hooks/scripts/init.py`): starts daemon if not already running for this project
- **Client** (`src/client.py`): async client + CLI for daemon interaction
- **Models** (`src/models.py`): `Rule` (matcher/pattern/message/timeout) and `Flag` (rule_id/created_at) dataclasses
- **Paths** (`src/paths.py`): shared path calculation (project hash → socket/PID paths)

## Isolation Model

- **Project isolation**: socket at `/tmp/clflmgr/<sha256(project_dir)[:12]>/clflmgr.sock` - one daemon per project
- **Session isolation**: flags keyed by `(session_id, rule_id)` - multiple Claude sessions in the same project don't share flag state
- **Rule sharing**: same project = same rules (plugin `config/rules.json` merged with project `.claude/clflmgr-rules.json`, project overrides)

## Rules

Rules live in `.claude/clflmgr-rules.json` (project-level) or `config/rules.json` (plugin-level fallback). Pattern is regex matched against JSON-serialized tool input.

```json
{
  "id": "no-force-push",
  "matcher": "Bash",
  "pattern": "git push.*(--force|-f)",
  "message": "warning message injected to Claude",
  "timeout": 30
}
```

When multiple rules match the same tool input, all are evaluated together: unflagged rules get their flags set at once with combined warning messages. Always exactly 2 attempts to pass regardless of rule count.

`matcher` must exactly match the Claude Code tool name (Bash, Write, Edit, Read, Glob, Grep). `timeout` minimum ~15s recommended to avoid expiring before agent retries.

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
- Hook scripts must output JSON (`{"continue": false, "stopReason": "..."}`) + exit 0, not plain text + exit code 2
- Stale PID/socket: if the daemon exits abnormally, leftovers remain in `/tmp/clflmgr/<hash>/`. `init.py` checks PID and cleans up, but orphaned sockets may need manual deletion
- `config/rules.json` is empty by default - create project rules via the `setup-rules` skill or manually at `.claude/clflmgr-rules.json`
- `pattern` matches against the JSON-serialized tool_input string - for Bash `{"command": "..."}` simple command patterns suffice, but Write/Edit use `{"file_path": "..."}` structure

## Hook Input (stdin JSON)

Both `init.py` and `gate.py` receive JSON via stdin from Claude Code. Common fields across all hook events:

```json
{"session_id": "...", "cwd": "/project/root", "hook_event_name": "PreToolUse"}
```

- PreToolUse/PostToolUse add: `tool_name`, `tool_input`
- SessionStart adds: `source` (startup/resume/clear/compact)

## Dependencies

Pure Python stdlib - no external packages. Keep it that way unless strictly necessary.

## Development Notes

- This is a Claude Code plugin - follows plugin-dev conventions (`.claude-plugin/plugin.json`, auto-discovery for skills/hooks)
- No test framework or CI yet - early stage
- Bump `version` in `.claude-plugin/plugin.json` on each push with functional changes

