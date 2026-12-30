---
name: clflmgr-setup-rules
description: >
  This skill should be used when the user asks to "set up clflmgr rules",
  "configure flag rules", "add gating rules for this project",
  "create clflmgr-rules.json", "set up command gating",
  or mentions wanting to gate/block specific tool actions with warnings.
version: 0.1.0
---

# clflmgr Project Rule Setup

Generate clflmgr gating rules tailored to a project and save them to `.claude/clflmgr-rules.json`.
These rules block specific tool usage on first attempt, inject a warning prompt, and allow the retry to proceed.

## Rules File Location

- Project level: `<project-root>/.claude/clflmgr-rules.json`
- The daemon automatically loads this file on session start.

## Rule Structure

```json
{
  "rules": [
    {
      "id": "rule-id-in-kebab-case",
      "matcher": "ToolName",
      "pattern": "regex-pattern-for-tool-input",
      "message": "Warning message displayed when blocked",
      "match_mode": "segment_start",
      "timeout": 30
    }
  ]
}
```

| Field | Description |
|-------|-------------|
| `id` | Unique rule identifier (kebab-case) |
| `matcher` | Tool name to match: `Bash`, `Write`, `Edit`, `Read`, etc. |
| `pattern` | Regex pattern applied to the extracted tool input field |
| `message` | Warning message injected to the agent when blocked |
| `match_mode` | `"regex"` (default): `re.search` on full field value. `"segment_start"`: split Bash commands at `&&`, `\|\|`, `;`, `\|`, `&` and newlines, and `re.match` at each segment start. Quoted text, redirections and heredoc bodies are not split. Prevents false positives from patterns inside string arguments. |
| `timeout` | Flag auto-expiry time in seconds (default: 30) |

## Setup Process

### Step 1: Analyze the Project

Identify the project's characteristics:
- Tech stack in use (git, Docker, DB, deployment tools, etc.)
- Constraints specified in CLAUDE.md or project configuration
- Past incidents or operations requiring caution

### Step 2: Identify Risky Operations

Determine which operations to gate, organized by category:

**Git:**
- force push, branch deletion, reset --hard, etc.

**Filesystem:**
- rm -rf, overwriting critical config files, etc.

**Infrastructure/Deployment:**
- Docker image build/push, kubectl apply, migration execution, etc.

**Project-specific:**
- Modifying certain directories, specific command patterns, etc.

Consult `references/rule-templates.md` for common templates.

### Step 3: Craft Warning Messages

Each rule's warning message should follow this structure:

```
[clflmgr] <action description> is configured to require <prerequisite action> first.

- If you have not performed <prerequisite action>, please do so first.
- If you believe it is unnecessary, re-run the same command to proceed.

(This flag auto-resets after {timeout} seconds)
```

### Step 4: Create rules.json

Save the completed rules to `.claude/clflmgr-rules.json` using the Write tool.

### Step 5: Reload the Daemon

After saving the rules file, reload it from the project root (the working directory selects the project):

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/src/client.py" reload
```

If the output has `error` or `problems`, fix the rules it names and reload again.

If it prints `No daemon is running for …`, the rules will be loaded automatically on next session start.

## Notes

- `pattern` matches against the extracted field value (Bash → `command`, Write/Edit → `file_path`), not the raw JSON string.
- For Bash rules, prefer `"match_mode": "segment_start"` to avoid false positives from patterns appearing inside string arguments (e.g. `echo "git push"`, `git commit -m "git push"`).
- `matcher` must exactly match the tool name (case-sensitive).
- If timeout is too short (< 5s), the flag may expire before the agent retries. Minimum 15 seconds recommended.

## References

- **`references/rule-templates.md`** - Collection of common rule templates
