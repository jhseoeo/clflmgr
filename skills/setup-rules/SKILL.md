---
name: clflmgr-setup-rules
description: >
  This skill should be used when the user asks to "set up clflmgr rules",
  "show an instruction before a command", "move command-specific rules out of CLAUDE.md",
  "configure flag rules", "add gating rules for this project",
  "create clflmgr-rules.json", "set up command gating",
  or mentions wanting Claude to see a note when it runs a specific command.
version: 0.1.0
---

# clflmgr Project Rule Setup

Write clflmgr rules tailored to a project and save them to `.claude/clflmgr-rules.json`.
Each rule attaches an instruction to a command: the first attempt is blocked and returns the instruction, and the retry goes through. That way the instruction does not have to be in CLAUDE.md.

## Rules File Location

- Project level: `<project-root>/.claude/clflmgr-rules.json`
- It is read on every tool call, so changes apply at once, also in the current session.

## Rule Structure

```json
{
  "rules": [
    {
      "id": "rule-id-in-kebab-case",
      "matcher": "ToolName",
      "pattern": "regex-pattern-for-tool-input",
      "message": "Instruction Claude sees when blocked",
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
| `message` | Instruction Claude sees when the first attempt is blocked |
| `match_mode` | `"regex"` (default): `re.search` on full field value. `"segment_start"`: split Bash commands at `&&`, `\|\|`, `;`, `\|`, `&` and newlines, and `re.match` at each segment start. Quoted text, redirections and heredoc bodies are not split. Prevents false positives from patterns inside string arguments. |
| `timeout` | Flag auto-expiry time in seconds (default: 30) |

## Setup Process

### Step 1: Find Instructions That Belong to One Command

Look for conventions and checks that only matter when a specific command runs:
- Sections of CLAUDE.md that are about one command (commit message format, release steps)
- CONTRIBUTING, pull request templates, commit lint config
- Deploy, release and publish scripts
- Past incidents or operations that need a look first

Leave anything Claude should know from the start in CLAUDE.md. A rule is shown only when the command is attempted. Do not remove text from CLAUDE.md without asking.

### Step 2: Choose the Commands

**Everyday commands** (usually the most useful):
- `git commit`: message format
- `gh pr create`: title and body format, tests to run first
- Deploy command: pre-deploy checklist
- `npm publish`, `cargo publish`, etc.: version, changelog, tag

**Commands worth a second look:**
- Force push, branch deletion, `reset --hard`, `rm -rf`
- Docker push, `kubectl apply`, migrations
- Writes to specific files

Avoid commands Claude runs constantly. Every block costs one extra round trip.

Consult `references/rule-templates.md` for common templates.

### Step 3: Write the Instruction

Say what to follow or check, then how to continue:

```
[clflmgr] Nothing in this command has run yet. <The convention, or what to check>. <Fix the command if needed / Check anything you have not checked yet>, then run the whole command again.
```

- Write the project's actual convention, not a pointer to it.
- Keep "Nothing in this command has run yet" and "the whole command". In `git add . && git commit`, the `git add` was blocked too. Without these words Claude may retry only the commit, or amend the previous one.
- For git commands, add that this is a reminder and not a git hook, so `--no-verify` is not needed.
- Do not tell Claude to run something the same rule matches. That command would use up the retry.
- Raise `timeout` if the instruction asks for checks that take a while.

### Step 4: Create rules.json

Save the completed rules to `.claude/clflmgr-rules.json` using the Write tool.

### Step 5: Check the Rules

Run this from the project root (the working directory selects the project):

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/src/client.py" list-rules
```

It prints the rules in effect. If it reports a problem, fix the rule it names and run it again. Nothing needs to be reloaded.

## Notes

- `pattern` matches against the extracted field value (Bash → `command`, Write/Edit → `file_path`), not the raw JSON string.
- For Bash rules, prefer `"match_mode": "segment_start"` to avoid false positives from patterns appearing inside string arguments (e.g. `echo "git push"`, `git commit -m "git push"`).
- `matcher` must exactly match the tool name (case-sensitive).
- If timeout is too short (< 5s), the flag may expire before the agent retries. Minimum 15 seconds recommended.

## References

- **`references/rule-templates.md`** - Collection of common rule templates
