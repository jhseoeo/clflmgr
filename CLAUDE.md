# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**clflmgr** (Claude Code Flag Manager) is a Claude Code plugin that shows Claude an instruction right when it is about to run the command the instruction is about. Instructions that only matter for one command (commit rules, a deploy checklist) then do not have to live in the project's CLAUDE.md.

The first matching attempt is blocked and returns the instruction, and a time-limited flag lets the retry through. Looking twice at a risky command is one use of this, not the point of the plugin, and it is not a security control: the retry passes whether or not Claude followed the instruction.

## Architecture

No background process. Each hook call is a short Python process that reads what it needs from files:

```
PreToolUse hook   ─→ gate.py ─→ load rules, match them against the tool call
                                  ├─ no rule match       → no output (allowed)
                                  ├─ match + unflagged   → permissionDecision "deny" + message, set flags
                                  └─ match + all flagged → no output (allowed), clear flags
SessionStart hook ─→ init.py ─→ report problems, remove state of old sessions, stop a leftover 0.3.1 daemon
```

- **Gate hook** (`hooks/scripts/gate.py`): the whole feature. Anything unexpected allows the call and prints a `systemMessage`
- **Init hook** (`hooks/scripts/init.py`): housekeeping only, rules work without it
- **Models** (`src/models.py`): `Rule`, including matching
- **Rule files** (`src/rules.py`): reading, checking and merging rule files
- **Shell** (`src/shell.py`): splits Bash commands for `segment_start`
- **State** (`src/state.py`): flags and the last reported problem, one locked JSON file per session
- **Paths** (`src/paths.py`): project directory, rule file and state directory
- **CLI** (`src/client.py`): `list-rules`, `list-flags`. `reload` only says that it is no longer needed
- **Old daemon** (`src/old_daemon.py`): stops the background process of versions up to 0.3.1. Remove it, its call in `init.py` and its test once nobody updates from those

## Isolation Model

- **Project**: `CLAUDE_PROJECT_DIR`, the directory the session started in. The hook input's `cwd` follows Claude's `cd` and is only a fallback. Parent directories are not searched
- **Session isolation**: flags live in `~/.cache/clflmgr/<session_id>.json` as `{"shown": {rule_id: time}}` - sessions don't share flag state. Subagents have their parent's session ID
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

Rules are read on every tool call, so edits apply at once. An invalid rule is skipped; a file that is not valid JSON turns off its rules. Both are reported to the user at session start, and once per session if they appear later.

Existing rule files must keep working unchanged: do not rename fields or change defaults.

## CLI

```bash
# The working directory selects the project
python3 /path/to/clflmgr/src/client.py list-rules
python3 /path/to/clflmgr/src/client.py list-flags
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
- Claude Code runs the hooks of parallel tool calls at the same time. Change state only under the lock in `state.py`, and read the clock after getting it: a time read before waiting is older than the flag another call just set
- If the state file cannot be read or written, let the call pass. Blocking without being able to remember it would block the retry forever
- The gate hook runs on every tool call, and starting Python is most of its cost. Check import time before adding an import to `gate.py`, `rules.py`, `models.py`, `shell.py`, `state.py` or `paths.py`
- `config/rules.json` is empty by default - create project rules via the `setup-rules` skill or manually at `.claude/clflmgr-rules.json`

## Hook Input (stdin JSON)

All hook scripts receive JSON via stdin from Claude Code. Common fields across all hook events:

```json
{"session_id": "...", "cwd": "/project/root", "hook_event_name": "PreToolUse"}
```

- PreToolUse adds: `tool_name`, `tool_input`
- SessionStart adds: `source` (startup/resume/clear/compact)

## Dependencies

Pure Python stdlib - no external packages. Keep it that way unless strictly necessary.

## Development Notes

- This is a Claude Code plugin - follows plugin-dev conventions (`.claude-plugin/plugin.json`, auto-discovery for skills/hooks)
- Tests: `python3 -m unittest` from the repository root. Standard library only, must pass on Python 3.9. Each test uses a temporary project and home directory. GitHub Actions runs them on Ubuntu and macOS for pull requests and pushes to main
- Bump `version` in `.claude-plugin/plugin.json` on each push with functional changes

