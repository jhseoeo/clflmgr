"""The rules shown in the docs are valid and match the commands they name."""

import json
import re
import unittest

from tests.helpers import REPO_ROOT

from src.models import Rule
from src.rules import rule_error

TEMPLATES = REPO_ROOT / "skills" / "setup-rules" / "references" / "rule-templates.md"


def rules_in(path) -> dict:
    found = {}
    for block in re.findall(r"```json\n(.*?)```", path.read_text(), re.S):
        data = json.loads(block)
        if "pattern" in data:
            assert rule_error(data) is None, data["id"]
            found[data["id"]] = Rule.from_dict(data)
    return found


class TemplateTest(unittest.TestCase):
    def check(self, rule, matching, not_matching):
        for expected, commands in ((True, matching), (False, not_matching)):
            for command in commands:
                with self.subTest(rule=rule.id, command=command):
                    tool_input = json.dumps({"command": command})
                    self.assertEqual(rule.matches("Bash", tool_input), expected)

    def test_force_push(self):
        for rule in (
            rules_in(TEMPLATES)["no-force-push"],
            rules_in(REPO_ROOT / "README.md")["force-push"],
        ):
            self.check(
                rule,
                [
                    "git push -f",
                    "git push origin main -f",
                    "git push -uf origin main",
                    "git push -fu origin main",
                    "git push --force",
                    "git push --force-with-lease origin main",
                    "git push \\\n  origin main \\\n  --force",
                    "git fetch && git push -f",
                ],
                [
                    "git push",
                    "git push origin my-feature",
                    "git push origin fix-f",
                    "git push -u origin feature",
                    "git push --follow-tags",
                    'echo "git push -f"',
                    "git push && rm -f x",
                ],
            )

    def test_recursive_force_delete(self):
        self.check(
            rules_in(TEMPLATES)["no-rm-rf"],
            [
                "rm -rf build",
                "rm -fr build",
                "rm -Rf build",
                "rm -fR build",
                "rm -rvf build",
                "rm -r -f build",
                "rm -f -v -r build",
                "rm --recursive --force build",
                "rm -r --force build",
                "rm build -rf",
                "ls; rm -rf build",
            ],
            [
                "rm build",
                "rm -r build",
                "rm -f build",
                "rm --force my-r",
                "rm -f dir-r",
                "rmdir -rf",
                "npm run rm -rf",
            ],
        )

    def test_everyday_commands(self):
        rules = rules_in(TEMPLATES)
        for id, matching, not_matching in [
            (
                "commit-style",
                ["git commit -m x", "git add . && git commit", "cd x\ngit commit"],
                ["git status", 'echo "git commit"'],
            ),
            (
                "pr-format",
                ["gh pr create --fill", "git push && gh pr create"],
                ["gh pr view", "gh pr list"],
            ),
            (
                "deploy-checklist",
                ["./deploy.sh prod", "make deploy", "npm run deploy", "yarn deploy"],
                ["cat ./deploy.sh", "npm run build"],
            ),
            (
                "package-publish",
                [
                    "npm publish",
                    "npm publish --access public",
                    "yarn npm publish",
                    "cargo publish",
                    "twine upload dist/*",
                ],
                ["npm publish --dry-run", "npm install", "twine check dist/*"],
            ),
        ]:
            self.check(rules[id], matching, not_matching)

    def test_migrations(self):
        self.check(
            rules_in(TEMPLATES)["no-db-migrate"],
            [
                "npx prisma migrate deploy",
                "python manage.py migrate",
                "alembic upgrade head",
                "bin/rails db:migrate",
                "migrate -path db up",
            ],
            ["npx prisma migrate status", "alembic current", "rails db:migrate:status"],
        )

    def test_env_file(self):
        env = rules_in(TEMPLATES)["protect-env-file"]
        for path, expected in [
            ("/a/.env", True),
            (".env.local", True),
            ("/a/config.environment.ts", False),
        ]:
            with self.subTest(path=path):
                tool_input = json.dumps({"file_path": path})
                self.assertEqual(env.matches("Write", tool_input), expected)

    def test_no_rule_is_on_by_default(self):
        config = json.loads((REPO_ROOT / "config" / "rules.json").read_text())
        self.assertEqual(config, {"rules": []})
