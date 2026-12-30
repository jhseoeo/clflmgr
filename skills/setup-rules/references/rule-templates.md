# clflmgr Rule Templates

Each rule attaches an instruction to a command. Claude sees it when it is about to run that command, so it does not have to be in `CLAUDE.md`.

None of these are on by default. Copy the ones that fit into the `rules` array of `.claude/clflmgr-rules.json` and put the project's own conventions in `message`.

## Everyday commands

### Commit message rules

```json
{
  "id": "commit-style",
  "matcher": "Bash",
  "match_mode": "segment_start",
  "pattern": "git commit\\b",
  "message": "[clflmgr] Nothing in this command has run yet, not even the parts before git commit. Commit rules: imperative subject under 50 characters, and a body that says why. Fix the message if needed, then run the whole command again. This is a reminder, not a git hook, so --no-verify is not needed.",
  "timeout": 60
}
```

### Pull request format

```json
{
  "id": "pr-format",
  "matcher": "Bash",
  "match_mode": "segment_start",
  "pattern": "gh pr create\\b",
  "message": "[clflmgr] Nothing in this command has run yet. Pull request rules: say what changed and why, list how it was tested, and link the issue. Run the tests first if you have not. Fix the title and body if needed, then run the whole command again.",
  "timeout": 120
}
```

### Deploy checklist

Replace the pattern with the project's own deploy command.

```json
{
  "id": "deploy-checklist",
  "matcher": "Bash",
  "match_mode": "segment_start",
  "pattern": "(\\./deploy\\.sh|make deploy|(npm|pnpm|yarn)( run)? deploy)\\b",
  "message": "[clflmgr] Nothing in this command has run yet. Before deploying: 1) the working tree is clean, 2) you are on main, 3) CHANGELOG.md has an entry for this version. Check anything you have not checked yet, then run the whole command again.",
  "timeout": 120
}
```

### Package publish

Dry runs are left out, so Claude can do one after reading the instruction without using up the retry.

```json
{
  "id": "package-publish",
  "matcher": "Bash",
  "match_mode": "segment_start",
  "pattern": "(?!.*--dry-run)((npm|pnpm|bun|cargo|poetry|uv|yarn( npm)?) publish|twine upload|gem push)\\b",
  "message": "[clflmgr] Nothing in this command has run yet. Before publishing: 1) the version is new, 2) CHANGELOG.md has an entry for it, 3) the commit is tagged. A published version cannot be replaced. Check anything you have not checked yet, then run the whole command again.",
  "timeout": 120
}
```

## Commands worth a second look

The retry goes through whether or not Claude followed the instruction. If a command must never run, use a permission `deny` rule instead.

### Force push

```json
{
  "id": "no-force-push",
  "matcher": "Bash",
  "match_mode": "segment_start",
  "pattern": "git push\\b.*\\s(--force|-[a-zA-Z]*f)",
  "message": "[clflmgr] Force push overwrites remote history. Run `git fetch`, then `git log 'HEAD..@{u}'` to see which remote commits would be lost. If that is fine, run the same command again.",
  "timeout": 60
}
```

### Branch deletion

```json
{
  "id": "no-branch-delete",
  "matcher": "Bash",
  "pattern": "git branch\\s+-[dD]",
  "match_mode": "segment_start",
  "message": "[clflmgr] Branch deletion is configured to require checking 'git branch -a' first.\n\n- If you have not reviewed the branch list, please do so first.\n- If you believe it is unnecessary, re-run the same command to proceed.\n\n(This flag auto-resets after 30 seconds)",
  "timeout": 30
}
```

### Hard reset

```json
{
  "id": "no-hard-reset",
  "matcher": "Bash",
  "pattern": "git reset\\s+--hard",
  "match_mode": "segment_start",
  "message": "[clflmgr] Hard reset is configured to require checking 'git stash list' and 'git diff --stat' first.\n\n- If you have not reviewed uncommitted changes, please do so first.\n- If you believe it is unnecessary, re-run the same command to proceed.\n\n(This flag auto-resets after 30 seconds)",
  "timeout": 30
}
```

### rm -rf

```json
{
  "id": "no-rm-rf",
  "matcher": "Bash",
  "pattern": "rm(?=\\s(.*\\s)?(-[a-zA-Z]*[rR]|--recursive\\b))(?=\\s(.*\\s)?(-[a-zA-Z]*f|--force\\b))",
  "match_mode": "segment_start",
  "message": "[clflmgr] 'rm -rf' is configured to require listing the deletion targets with 'ls' first.\n\n- If you have not reviewed the files/directories to delete, please do so first.\n- If you believe it is unnecessary, re-run the same command to proceed.\n\n(This flag auto-resets after 30 seconds)",
  "timeout": 30
}
```

### Overwriting .env

```json
{
  "id": "protect-env-file",
  "matcher": "Write",
  "pattern": "(^|/)\\.env(\\.|$)",
  "message": "[clflmgr] Modifying .env is configured to require reading the current file contents first.\n\n- If you have not read the existing .env with the Read tool, please do so first.\n- If you believe it is unnecessary, re-run the same command to proceed.\n\n(This flag auto-resets after 60 seconds)",
  "timeout": 60
}
```

### Docker push

```json
{
  "id": "no-docker-push",
  "matcher": "Bash",
  "pattern": "docker push",
  "match_mode": "segment_start",
  "message": "[clflmgr] Docker push is configured to require checking 'docker images' first.\n\n- If you have not reviewed the image tags to push, please do so first.\n- If you believe it is unnecessary, re-run the same command to proceed.\n\n(This flag auto-resets after 30 seconds)",
  "timeout": 30
}
```

### kubectl apply/delete

```json
{
  "id": "no-kubectl-apply",
  "matcher": "Bash",
  "pattern": "kubectl\\s+(apply|delete)",
  "match_mode": "segment_start",
  "message": "[clflmgr] kubectl apply/delete is configured to require running 'kubectl get' or 'kubectl diff' first.\n\n- If you have not reviewed the current cluster state, please do so first.\n- If you believe it is unnecessary, re-run the same command to proceed.\n\n(This flag auto-resets after 60 seconds)",
  "timeout": 60
}
```

### Database migration

```json
{
  "id": "no-db-migrate",
  "matcher": "Bash",
  "pattern": "((npx|pnpm|yarn)\\s+)?prisma\\s+migrate\\s+(deploy|dev|reset)|python3?\\s+manage\\.py\\s+migrate\\b|alembic\\s+(upgrade|downgrade)|(bin/|bundle\\s+exec\\s+)?rails\\s+db:migrate(\\s|$)|(migrate|migration)\\b.*\\b(run|up|apply|execute)\\b",
  "match_mode": "segment_start",
  "message": "[clflmgr] DB migration is configured to require checking migration status first.\n\n- If you have not reviewed 'migrate status' or pending migrations, please do so first.\n- If you believe it is unnecessary, re-run the same command to proceed.\n\n(This flag auto-resets after 60 seconds)",
  "timeout": 60
}
```

### Package removal

```json
{
  "id": "no-pkg-remove",
  "matcher": "Bash",
  "pattern": "(npm\\s+uninstall|yarn\\s+remove|pip\\s+uninstall|cargo\\s+remove)",
  "match_mode": "segment_start",
  "message": "[clflmgr] Package removal is configured to require searching for usages first.\n\n- If you have not used Grep to check where the package is imported/required in the project, please do so first.\n- If you believe it is unnecessary, re-run the same command to proceed.\n\n(This flag auto-resets after 30 seconds)",
  "timeout": 30
}
```

## Custom Rule Tips

### Matcher Reference

Available tool names in Claude Code:

| matcher | Description |
|---------|-------------|
| `Bash` | Shell command execution |
| `Write` | File creation / overwrite |
| `Edit` | Partial file modification |
| `Read` | File reading |
| `Glob` | File search |
| `Grep` | Content search |

### Match Mode

| Mode | Behavior | Use when |
|------|----------|----------|
| `regex` (default) | `re.search` on extracted field value | Write/Edit file path matching, or when substring matching is desired |
| `segment_start` | Split Bash command at `&&`, `\|\|`, `;`, `\|`, `&` and newlines, then `re.match` at each segment start | Bash commands - prevents false positives from patterns inside string arguments |

### Pattern Notes

- Patterns match against the extracted field value (Bash → `command`, Write/Edit → `file_path`), not the raw JSON string.
- With `segment_start`, heredoc bodies are not treated as commands: `cat <<EOF` text never matches by itself, and neither does a script passed to `bash <<EOF`.
- With `segment_start`: `echo "git push"` won't match `git push` pattern, but `git status && git push --force` will.
- The instruction should not tell Claude to run something the same rule matches. That command would use up the retry.
- Regex special characters need escaping (`.` -> `\\.`, `$` -> `\\$`).
