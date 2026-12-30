# clflmgr

A Claude Code plugin that shows Claude an instruction right when it is about to run the command the instruction is about.

<!--
DEMO GIF PLACEHOLDER
Replace this comment with: ![Claude is stopped at git commit, reads the commit rules, and commits again](docs/demo.gif)

What to record (about 15 seconds, one terminal, large font):
  1. Two seconds on .claude/clflmgr-rules.json with the "commit-style" rule from the example below.
  2. Claude Code on branch app-42-login-redirect with one changed file. Prompt: "Commit the login redirect fix."
  3. Claude runs git commit with an ordinary subject. The call is blocked and the commit rules appear.
  4. Claude rewrites the message as "APP-42: ..." and commits again. This time it goes through.
  5. End on `git log --oneline -1` showing the new subject.
Do not cut out the blocked attempt. It is the point of the demo.
-->

Some instructions only matter for one command: how to write a commit message, what to check before a deploy, what to look at before a force push. Instead of keeping all of them in `CLAUDE.md`, attach each one to its command:

1. Claude tries the command. clflmgr blocks that first attempt and returns your instruction.
2. Claude reads it and decides what to do: fix the command, check something first, stop, or just run it again.
3. The retry goes through.

## Example

A rule that holds the commit conventions for a repo:

```json
{
  "id": "commit-style",
  "matcher": "Bash",
  "match_mode": "segment_start",
  "pattern": "git commit\\b",
  "message": "[clflmgr] Nothing in this command has run yet, not even the parts before git commit. Commit rules for this repo: start the subject with the ticket ID from the branch name (e.g. \"APP-42: Fix login redirect\"), and use the body to say why, not what. Fix the message if needed, then run the whole command again. This is a reminder, not a git hook, so --no-verify is not needed.",
  "timeout": 60
}
```

What happened when Claude was asked to "Commit the login redirect fix" on branch `app-42-login-redirect`:

```text
Claude   git add auth.py && git commit … "Redirect to next_url after login" …

Blocked  PreToolUse:Bash hook error: [clflmgr] Nothing in this command has run yet, not
         even the parts before git commit. Commit rules for this repo: start the subject
         with the ticket ID from the branch name (e.g. "APP-42: Fix login redirect"),
         and use the body to say why, not what. Fix the message if needed, then run the
         whole command again. This is a reminder, not a git hook, so --no-verify is not
         needed.

Claude   git add auth.py && git commit … "APP-42: Redirect to next_url after login" …

Passed   76f779b APP-42: Redirect to next_url after login
```

<sub>From a real session in a throwaway repo (Claude Code 2.1.358, Haiku 5.5). Trimmed to the relevant calls. The left-hand labels and line breaks were added, and the commands are condensed where you see "…".</sub>

The same mechanism works for a deploy checklist or a risky command. See [more rules](#more-rules).

## Install

You need Claude Code, Python 3.9+ available as `python3`, and macOS or Linux. clflmgr uses POSIX file locks, so native Windows is not supported. There are no Python packages to install.

```bash
claude plugin marketplace add jhseoeo/clflmgr
claude plugin install clflmgr@clflmgr-marketplace
```

Or, inside a Claude Code session, use `/plugin marketplace add` and `/plugin install` with the same arguments.

## Your first rule

clflmgr ships with no rules, so nothing happens until you add one. In the root of a git project:

```bash
mkdir -p .claude
cat > .claude/clflmgr-rules.json <<'EOF'
{
  "rules": [
    {
      "id": "commit-style",
      "matcher": "Bash",
      "match_mode": "segment_start",
      "pattern": "git commit\\b",
      "message": "[clflmgr] Nothing in this command has run yet, not even the parts before git commit. Commit rules: imperative subject under 50 characters, and a body that says why. Fix the message if needed, then run the whole command again. This is a reminder, not a git hook, so --no-verify is not needed.",
      "timeout": 60
    }
  ]
}
EOF
```

Start Claude Code from that directory and ask Claude to commit something. The first `git commit` is blocked with your message, and the next one goes through.

Rules are read on every tool call, so later edits apply at once, also in sessions that are already open. Only installing or updating the plugin itself needs a new session.

You can also ask Claude to write rules for you with the bundled `setup-rules` skill:

```text
Set up clflmgr rules for this project
```

## Where it fits

clflmgr does not replace `CLAUDE.md` or permission rules. It is a place for instructions that only matter for a specific command.

| | When Claude sees it | What happens to the command | Good for |
|---|---|---|---|
| `CLAUDE.md` | At the start of every session | Nothing, it is context | Things Claude should always know |
| **clflmgr** | When it tries a matching command | Blocked once, then allowed on retry | Instructions for one command |
| Permission `deny` rule | When it tries a matching command | Always blocked | Things Claude must never do |

A permission prompt asks *you* to decide. clflmgr hands the instruction to Claude and lets it decide, without waiting for you. Your permission settings still apply to the retry.

### When not to use it

- **As a security control.** The retry goes through by design, whether or not Claude followed the instruction. If something must never run, use a `deny` rule or restrict access outside Claude Code.
- **For commands Claude runs constantly.** Each block costs one extra round trip, even when Claude's first attempt already followed the rule.
- **For things Claude should know from the start.** The instruction arrives only when the command is attempted. If it affects earlier work, keep it in `CLAUDE.md`.

### Known limits

- **It fails open.** If something is wrong, commands run without your instruction, and you get a message. A rule file that is not valid JSON turns off every rule in the project; a single invalid rule turns off only itself.
- **Rules come from the directory the session started in.** They keep applying when Claude runs `cd`. If you start Claude Code in a subdirectory, the rules in the project root are not read.
- **The pass belongs to the rule, not to the exact command.** After a block, the next command matching the same rule goes through, even if it is a different one. That is what lets Claude fix a commit message and retry.
- **The whole command is blocked, not just the matching part.** After `git add . && git commit` is blocked, nothing has been added either. Claude, and smaller models in particular, may think the commit was made and retry only `git commit`, which uses up the pass, or run `git commit --amend`, which changes the previous commit. It may also take the block for a failing git hook and add `--no-verify`. The wording in the commit rules above made this rarer in our tests, but did not rule it out.
- **Two matching commands sent at once can skip the instruction.** Claude can call several tools in one message. If two of them match the same rule, the first is blocked and the second takes the pass before Claude has read the instruction.
- **Refusing the retry uses up the pass.** The pass is spent as soon as the retry gets past clflmgr, before any permission prompt. If you refuse it there, Claude sees the instruction once more on its next attempt.
- **Patterns are only text matching.** A rule for `git push --force` does not catch `git push origin +main`.

## More rules

Add these to the `rules` array.

**Deploy checklist.** In a test run, Claude hit this rule, found that the changelog had no entry for the new version, and stopped to ask instead of deploying.

```json
{
  "id": "deploy-checklist",
  "matcher": "Bash",
  "match_mode": "segment_start",
  "pattern": "\\./deploy\\.sh\\b",
  "message": "[clflmgr] Before deploying: 1) the working tree is clean, 2) you are on main, 3) CHANGELOG.md has an entry for this version. Check anything you have not checked yet, then run the command again.",
  "timeout": 120
}
```

**Look before a force push.** This one also matches `--force-with-lease`.

```json
{
  "id": "force-push",
  "matcher": "Bash",
  "match_mode": "segment_start",
  "pattern": "git push\\b.*\\s(--force|-[a-zA-Z]*f)",
  "message": "[clflmgr] Force push overwrites remote history. Run `git fetch`, then `git log 'HEAD..@{u}'` to see which remote commits would be lost. If that is fine, run the same command again.",
  "timeout": 60
}
```

There are more starting points in the [rule templates](skills/setup-rules/references/rule-templates.md) (commits, pull requests, deploys, publishing, and commands worth a second look). Try a pattern against your own commands before relying on it.

## Configuration

Rules live in `.claude/clflmgr-rules.json` in the project root. Commit the file to share the rules with your team.

| Field | Required | Description |
|---|---|---|
| `id` | yes | Unique name for the rule |
| `matcher` | yes | Exact, case-sensitive tool name: `Bash`, `Write`, `Edit`, `Read`, `Glob`, `Grep`, or any other tool name |
| `pattern` | yes | Python regular expression. See below for what it is matched against |
| `message` | yes | What Claude sees when the command is blocked |
| `match_mode` | no | `regex` (default) or `segment_start` |
| `timeout` | no | Seconds the retry stays open. Default 30. Use at least 15, and more if the message asks Claude to check something first |

**What the pattern is matched against**

| Tool | Text |
|---|---|
| `Bash` | the command |
| `Write`, `Edit`, `Read` | the file path, not the file content |
| `Glob`, `Grep` | the search pattern |
| anything else | the whole tool input as JSON |

**`match_mode`**

- `regex` searches anywhere in the text. With this mode, `echo "git commit"` also triggers a `git commit` rule.
- `segment_start` is for `Bash`. It splits the command wherever the shell would start a new one (`&&`, `||`, `;`, `|`, `&` and newlines) and matches only at the start of each part. It catches `git add . && git commit` but not `echo "git commit"`.

What `segment_start` does with less obvious input:

- Quoted text, redirections such as `2>&1` and `&>`, comments, and lines ending in a backslash are not split.
- A heredoc body stays with the command that opened it, and its lines are not treated as commands. Text written with `cat <<EOF` never triggers a rule by itself, but a script passed to `bash <<EOF` is not caught either. Use `regex` if you need that.
- It does not see past prefixes such as `sudo`, `VAR=value` or `then`.

If a command matches several rules, their messages are combined into one block.

The plugin also reads `config/rules.json` from its own directory, which is empty by default. A project rule with the same `id` overrides it.

### Checking your rules

`client.py` shows what the hooks see. Run it from the directory where you start Claude Code:

```bash
CLFLMGR=~/.claude/plugins/cache/clflmgr-marketplace/clflmgr/0.3.1  # use your installed version
python3 "$CLFLMGR/src/client.py" list-rules  # rules in effect here
python3 "$CLFLMGR/src/client.py" list-flags  # retries currently open, in any session
```

If the rule file has a problem, both commands also print what it is.

## How it works

```text
PreToolUse hook → gate.py → reads the rules and compares them with the tool call
                              ├─ no rule matches         → allow
                              ├─ rule matches, no flag   → block, return the message, set a flag
                              └─ rule matches, flag set  → allow, clear the flag
```

- A **flag** means "this instruction was just shown". It is cleared by the retry or when `timeout` runs out, and after that the rule blocks again.
- Flags are kept per session, so one session's block does not open the way for another. They are small files in `~/.cache/clflmgr/`, removed after a week without use.
- Nothing runs in the background. A second hook, at session start, only reports problems and cleans up.
- "Allow" means clflmgr stays out of the way. Claude Code's own permission checks still run.

The name is short for "Claude Code Flag Manager".

## Updating

```bash
claude plugin marketplace update clflmgr-marketplace
claude plugin update clflmgr@clflmgr-marketplace
```

**Open a new session in each project after updating from 0.3.1 or earlier.** Those versions ran a background process per project, and the first new session stops it. Sessions that were already open still use the old version and depend on that process, so their rules stop working. Close them, or run `/reload-plugins` in them.

You no longer need to run `client.py reload` after editing rules.

## Troubleshooting

| Problem | What to do |
|---|---|
| A rule never triggers | Run [`list-rules`](#checking-your-rules) in the directory where you started Claude Code. If the rule is missing, the file is in another directory or the rule has a problem. If it is there, check `matcher` and `pattern`. |
| `[clflmgr] Problem in …` | The message names the file or rule and the reason. Fix it and save; nothing needs a restart. You see each problem once per session, and again when a session starts. |
| `[clflmgr] A matching rule was not shown to Claude` | clflmgr could not use `~/.cache/clflmgr/`, so it let the command run. The message has the reason. |
| The retry is blocked too | The flag ran out before the retry. Raise `timeout`. |
| Rules stopped working after an update | Open a new session. See [Updating](#updating). |
| `ModuleNotFoundError: No module named 'src'` from `client.py` | You have an older version of the plugin. Update it. |

## Development

```bash
git clone https://github.com/jhseoeo/clflmgr.git
claude --plugin-dir /path/to/clflmgr
```

Changes to Python files apply on the next tool call. Run `/reload-plugins` to pick up changes to `hooks.json` and skills.

Run the tests from the repository root. They use only the standard library.

```bash
python3 -m unittest
```

## License

[MIT](LICENSE)
