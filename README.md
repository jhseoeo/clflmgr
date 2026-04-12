# clflmgr

**Claude Code Flag Manager** - A Claude Code plugin that gates tool usage with warning prompts instead of outright blocking.

## How It Works

```
Agent tries tool → Hook blocks on first attempt → Warning injected
                → Agent retries  → Flag active → Allowed through
                → After timeout  → Flag expires → Blocks again
```

Instead of permanently blocking dangerous commands, clflmgr:

1. **Blocks** the first attempt and injects a warning message (e.g. "Run `git status` first")
2. **Allows** the immediate retry (flag is consumed on use)
3. **Resets** the flag after a configurable timeout, so the next attempt is gated again

## Prerequisites

- **Claude Code** (latest version recommended)
- **Python 3.9+** (for the daemon process)
- Claude Code account: Pro, Max, Team, Enterprise, or Console

## Installation

### From GitHub

```bash
# Inside Claude Code, add as a marketplace
/plugin marketplace add jhseoeo/clflmgr

# Then install the plugin
/plugin install clflmgr@jhseoeo-clflmgr
```

### Local Development

```bash
git clone https://github.com/jhseoeo/clflmgr.git
claude --plugin-dir /path/to/clflmgr
```

After making changes, reload without restarting:

```
/reload-plugins
```

## Setup

clflmgr ships with **no rules by default**. Create project-specific rules using one of:

### Option A: Use the setup skill

The `setup-rules` skill guides you through an interactive process to identify risky operations and generate rules:

```
Set up clflmgr rules for this project
```

### Option B: Create rules manually

Create `.claude/clflmgr-rules.json` in your project root:

```json
{
  "rules": [
    {
      "id": "no-force-push",
      "matcher": "Bash",
      "pattern": "git push.*(--force|-f)",
      "message": "[clflmgr] Force push requires checking 'git status' first.\n\n- If you have not checked, please do so first.\n- If unnecessary, re-run the same command.\n\n(Auto-resets after 30s)",
      "timeout": 30
    }
  ]
}
```

### Rule Fields

| Field | Description |
|-------|-------------|
| `id` | Unique identifier (kebab-case) |
| `matcher` | Tool name: `Bash`, `Write`, `Edit`, `Read`, `Glob`, `Grep` |
| `pattern` | Regex matched against JSON-serialized tool input |
| `message` | Warning injected to the agent when blocked |
| `timeout` | Flag auto-expiry in seconds (default: 30, min recommended: 15) |

See [rule templates](skills/setup-rules/references/rule-templates.md) for common examples (git, filesystem, infra, packages).

## Architecture

```
SessionStart hook → init.py → starts daemon (background, per-project)
PreToolUse hook   → gate.py → daemon.check(session_id, tool, input)
                                ├─ no rule match    → allow (exit 0)
                                ├─ match + flag set → allow, consume flag (exit 0)
                                └─ match + no flag  → block, set flag, echo warning (exit 2)
```

- **Daemon** (`src/daemon.py`): asyncio server on Unix domain socket, `call_later()` for flag expiry
- **Project isolation**: one daemon per project directory (socket path derived from path hash)
- **Session isolation**: flags scoped to `(session_id, rule_id)` - multiple Claude sessions don't interfere
- **Fail-open**: if the daemon is unavailable, all tools are allowed

## License

MIT
