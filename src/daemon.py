"""clflmgr daemon - asyncio-based flag manager server.

Handles hook/command requests over Unix domain socket and
schedules automatic flag expiry via asyncio.call_later().

Sockets are isolated by project path hash.
Flags are isolated by session_id.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.models import Flag, Rule
from src.paths import get_pid_path, get_socket_dir, get_socket_path
from src.rules import RuleFile, read_rule_file, rule_error

logger = logging.getLogger("clflmgr")


class FlagManagerDaemon:
    def __init__(
        self,
        project_dir: str,
        plugin_rules_path: Path,
        project_rules_path: Path | None = None,
    ):
        self.project_dir = project_dir
        self.plugin_rules_path = plugin_rules_path
        self.project_rules_path = project_rules_path

        self.socket_dir = get_socket_dir(project_dir)
        self.socket_path = get_socket_path(project_dir)
        self.pid_path = get_pid_path(project_dir)

        self.rules: list[Rule] = []
        # Problems found by the last load, and the entries it had to leave out
        self.problems: list[str] = []
        self._invalid_entries: list = []
        # session_id → {rule_id → Flag}
        self.flags: dict[str, dict[str, Flag]] = {}
        # (session_id, rule_id) → TimerHandle
        self._expiry_handles: dict[tuple[str, str], asyncio.TimerHandle] = {}
        self._server: asyncio.Server | None = None

    # ── Rule Loading ──

    def load_rules(self) -> None:
        """Load and merge plugin default rules + project rules.

        Project rules override plugin rules when IDs match. Invalid rules are
        left out. An unreadable file raises, and the current rules stay loaded.
        """
        plugin = read_rule_file(self.plugin_rules_path)
        project = (
            read_rule_file(self.project_rules_path)
            if self.project_rules_path
            else RuleFile()
        )

        merged: dict[str, Rule] = {}
        for rule in plugin.rules + project.rules:
            merged[rule.id] = rule

        self.rules = list(merged.values())
        self.problems = plugin.problems + project.problems
        self._invalid_entries = (
            project.invalid if self.project_rules_path else plugin.invalid
        )
        for problem in self.problems:
            logger.warning("%s", problem)
        logger.info(
            "Loaded %d rules (plugin: %d, project: %d)",
            len(self.rules),
            len(plugin.rules),
            len(project.rules),
        )

    # ── Flag Management ──

    def _set_flag(self, session_id: str, rule: Rule) -> None:
        """Set a flag and schedule its automatic expiry."""
        key = (session_id, rule.id)

        # Cancel existing expiry timer if present
        if key in self._expiry_handles:
            self._expiry_handles[key].cancel()

        if session_id not in self.flags:
            self.flags[session_id] = {}
        self.flags[session_id][rule.id] = Flag(rule_id=rule.id)

        loop = asyncio.get_running_loop()
        handle = loop.call_later(
            rule.timeout, self._expire_flag, session_id, rule.id
        )
        self._expiry_handles[key] = handle
        logger.info(
            "Flag set: %s/%s (expires in %ds)", session_id[:8], rule.id, rule.timeout
        )

    def _expire_flag(self, session_id: str, rule_id: str) -> None:
        """Flag expiry callback."""
        key = (session_id, rule_id)
        self._expiry_handles.pop(key, None)
        session_flags = self.flags.get(session_id)
        if session_flags:
            session_flags.pop(rule_id, None)
            if not session_flags:
                del self.flags[session_id]
        logger.info("Flag expired: %s/%s", session_id[:8], rule_id)

    def _remove_flag(self, session_id: str, rule_id: str) -> None:
        key = (session_id, rule_id)
        if key in self._expiry_handles:
            self._expiry_handles[key].cancel()
            del self._expiry_handles[key]
        session_flags = self.flags.get(session_id)
        if session_flags:
            session_flags.pop(rule_id, None)
            if not session_flags:
                del self.flags[session_id]

    def _reset_session_flags(self, session_id: str) -> None:
        """Reset flags for a specific session only."""
        session_flags = self.flags.pop(session_id, {})
        for rule_id in session_flags:
            key = (session_id, rule_id)
            if key in self._expiry_handles:
                self._expiry_handles.pop(key).cancel()

    def _reset_all_flags(self) -> None:
        for handle in self._expiry_handles.values():
            handle.cancel()
        self._expiry_handles.clear()
        self.flags.clear()

    # ── Request Handling ──

    async def handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            data = await reader.readline()
            if not data:
                return
            request = json.loads(data.decode())
            response = self._dispatch(request)
            writer.write(json.dumps(response).encode() + b"\n")
            await writer.drain()
        except Exception as e:
            logger.error("Client error: %s", e)
            error_resp = {"error": str(e)}
            writer.write(json.dumps(error_resp).encode() + b"\n")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    def _dispatch(self, request: dict) -> dict:
        action = request.get("action", "")
        handler = {
            "check": self._handle_check,
            "done": self._handle_done,
            "list_rules": self._handle_list_rules,
            "list_flags": self._handle_list_flags,
            "add_rule": self._handle_add_rule,
            "remove_rule": self._handle_remove_rule,
            "reset": self._handle_reset,
            "reload": self._handle_reload,
            "ping": lambda _: {"ok": True},
        }.get(action)

        if handler is None:
            return {"error": f"Unknown action: {action}"}
        return handler(request)

    def _handle_check(self, request: dict) -> dict:
        """Check tool usage against all matching rules.

        All matching rules are evaluated (not just the first).
        If any lack an active flag, their flags are set and the tool is blocked.
        If all have active flags, the tool is allowed.

        The flags are cleared once the call has run (see _handle_done), so a
        retry that is refused at the permission prompt can be tried again.
        Without a tool_use_id there is no way to match the two up, and the flags
        are cleared right away.
        """
        session_id = request.get("session_id", "")
        tool_name = request.get("tool_name", "")
        tool_input = request.get("tool_input", "")
        tool_use_id = request.get("tool_use_id", "")

        matched = [r for r in self.rules if r.matches(tool_name, tool_input)]
        if not matched:
            return {"allowed": True, "rule_id": None}

        session_flags = self.flags.get(session_id, {})
        unflagged = [r for r in matched if r.id not in session_flags]

        if unflagged:
            # Block: set flags for all unflagged rules, return combined message
            for rule in unflagged:
                self._set_flag(session_id, rule)
            message = "\n\n".join(r.message for r in unflagged)
            rule_ids = [r.id for r in unflagged]
            return {"allowed": False, "rule_ids": rule_ids, "message": message}

        # All matched rules have active flags - allow
        for rule in matched:
            if tool_use_id:
                session_flags[rule.id].passed.add(tool_use_id)
            else:
                self._remove_flag(session_id, rule.id)
        rule_ids = [r.id for r in matched]
        return {"allowed": True, "rule_ids": rule_ids}

    def _handle_done(self, request: dict) -> dict:
        """Clear the flags that let this tool call through, now that it has run."""
        session_id = request.get("session_id", "")
        tool_use_id = request.get("tool_use_id", "")
        used = [
            rule_id
            for rule_id, flag in self.flags.get(session_id, {}).items()
            if tool_use_id in flag.passed
        ]
        for rule_id in used:
            self._remove_flag(session_id, rule_id)
        return {"ok": True}

    def _handle_list_rules(self, _: dict) -> dict:
        return {"rules": [r.to_dict() for r in self.rules]}

    def _handle_list_flags(self, request: dict) -> dict:
        session_id = request.get("session_id")  # None = list all
        result = []
        for sid, session_flags in self.flags.items():
            if session_id and sid != session_id:
                continue
            for rule_id, flag in session_flags.items():
                rule = next((r for r in self.rules if r.id == rule_id), None)
                timeout = rule.timeout if rule else 0
                result.append(
                    {
                        "session_id": sid,
                        "rule_id": rule_id,
                        "created_at": flag.created_at,
                        "remaining": flag.remaining(timeout),
                    }
                )
        return {"flags": result}

    def _handle_add_rule(self, request: dict) -> dict:
        rule_data = request.get("rule")
        if not rule_data:
            return {"error": "Missing 'rule' field"}
        error = rule_error(rule_data)
        if error:
            return {"error": error}
        rule = Rule.from_dict(rule_data)

        self.rules = [r for r in self.rules if r.id != rule.id]
        self.rules.append(rule)
        self._forget_invalid_entry(rule.id)
        self._save_rules()
        return {"ok": True}

    def _handle_remove_rule(self, request: dict) -> dict:
        rule_id = request.get("rule_id", "")
        self.rules = [r for r in self.rules if r.id != rule_id]
        self._forget_invalid_entry(rule_id)
        # Remove flags for this rule across all sessions
        for sid in list(self.flags.keys()):
            self._remove_flag(sid, rule_id)
        self._save_rules()
        return {"ok": True}

    def _handle_reset(self, request: dict) -> dict:
        session_id = request.get("session_id")
        if session_id:
            self._reset_session_flags(session_id)
        else:
            self._reset_all_flags()
        return {"ok": True}

    def _handle_reload(self, _: dict) -> dict:
        self.load_rules()
        response = {"ok": True, "count": len(self.rules)}
        if self.problems:
            response["problems"] = self.problems
        return response

    # ── Rule Persistence ──

    def _forget_invalid_entry(self, rule_id: str) -> None:
        self._invalid_entries = [
            e
            for e in self._invalid_entries
            if not (isinstance(e, dict) and e.get("id") == rule_id)
        ]

    def _save_rules(self) -> None:
        """Save to project rules file. Falls back to plugin default path.

        Invalid entries are written back as they were, so that adding a rule
        does not delete one the user still has to fix.
        """
        save_path = self.project_rules_path or self.plugin_rules_path
        save_path.parent.mkdir(parents=True, exist_ok=True)
        data = {"rules": [r.to_dict() for r in self.rules] + self._invalid_entries}
        with open(save_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")

    # ── Server Lifecycle ──

    async def start(self) -> None:
        self.socket_dir.mkdir(parents=True, exist_ok=True)

        if self.socket_path.exists():
            self.socket_path.unlink()

        self.load_rules()

        self._server = await asyncio.start_unix_server(
            self.handle_client, path=str(self.socket_path)
        )

        self.pid_path.write_text(str(os.getpid()))

        logger.info(
            "Daemon started on %s (PID %d, project: %s)",
            self.socket_path,
            os.getpid(),
            self.project_dir,
        )

        async with self._server:
            await self._server.serve_forever()

    def _cleanup(self) -> None:
        if self.socket_path.exists():
            self.socket_path.unlink()
        if self.pid_path.exists():
            self.pid_path.unlink()


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="[clflmgr] %(asctime)s %(levelname)s %(message)s",
    )

    plugin_root = os.environ.get(
        "CLAUDE_PLUGIN_ROOT",
        str(Path(__file__).resolve().parent.parent),
    )
    plugin_rules_path = Path(plugin_root) / "config" / "rules.json"

    project_dir = os.environ.get("CLFLMGR_PROJECT_DIR", os.getcwd())
    project_rules_path = Path(project_dir) / ".claude" / "clflmgr-rules.json"

    daemon = FlagManagerDaemon(project_dir, plugin_rules_path, project_rules_path)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, lambda: asyncio.create_task(_shutdown(daemon)))

    try:
        await daemon.start()
    finally:
        daemon._cleanup()


async def _shutdown(daemon: FlagManagerDaemon) -> None:
    logger.info("Shutting down...")
    if daemon._server:
        daemon._server.close()


if __name__ == "__main__":
    asyncio.run(main())
