# clflmgr Rule Templates

Adjust `id`, `message`, and `timeout` to fit the project.

## Git

### Prevent Force Push

```json
{
  "id": "no-force-push",
  "matcher": "Bash",
  "pattern": "git push\\b.*\\s(--force|-[a-zA-Z]*f)",
  "message": "[clflmgr] Force push is configured to require checking 'git status' and 'git log --oneline -5' first.\n\n- If you have not checked the current branch state, please do so first.\n- If you believe it is unnecessary, re-run the same command to proceed.\n\n(This flag auto-resets after 30 seconds)",
  "match_mode": "segment_start",
  "timeout": 30
}
```

### Prevent Branch Deletion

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

### Prevent Hard Reset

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

## Filesystem

### Prevent rm -rf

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

### Protect Config Files

```json
{
  "id": "protect-env-file",
  "matcher": "Write",
  "pattern": "\\.env",
  "message": "[clflmgr] Modifying .env is configured to require reading the current file contents first.\n\n- If you have not read the existing .env with the Read tool, please do so first.\n- If you believe it is unnecessary, re-run the same command to proceed.\n\n(This flag auto-resets after 60 seconds)",
  "timeout": 60
}
```

## Infrastructure / Deployment

### Prevent Docker Push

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

### Prevent kubectl apply/delete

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

### Prevent DB Migration

```json
{
  "id": "no-db-migrate",
  "matcher": "Bash",
  "pattern": "(migrate|migration).*(run|up|apply|execute)",
  "match_mode": "segment_start",
  "message": "[clflmgr] DB migration is configured to require checking migration status first.\n\n- If you have not reviewed 'migrate status' or pending migrations, please do so first.\n- If you believe it is unnecessary, re-run the same command to proceed.\n\n(This flag auto-resets after 60 seconds)",
  "timeout": 60
}
```

## Package Management

### Prevent Package Removal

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
- Regex special characters need escaping (`.` -> `\\.`, `$` -> `\\$`).
