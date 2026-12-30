"""clflmgr client - Communicates with the daemon via Unix socket."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.paths import get_socket_path


class FlagManagerClient:
    def __init__(self, socket_path: Path):
        self.socket_path = socket_path

    async def _send(self, request: dict) -> dict:
        reader, writer = await asyncio.open_unix_connection(str(self.socket_path))
        try:
            writer.write(json.dumps(request).encode() + b"\n")
            await writer.drain()
            data = await reader.readline()
            return json.loads(data.decode())
        finally:
            writer.close()
            await writer.wait_closed()

    async def check(
        self, session_id: str, tool_name: str, tool_input: str
    ) -> dict:
        """Check tool usage. Returns: {allowed, rule_id, message?}"""
        return await self._send(
            {
                "action": "check",
                "session_id": session_id,
                "tool_name": tool_name,
                "tool_input": tool_input,
            }
        )

    async def list_rules(self) -> list[dict]:
        resp = await self._send({"action": "list_rules"})
        return resp.get("rules", [])

    async def list_flags(self, session_id: str | None = None) -> list[dict]:
        req: dict = {"action": "list_flags"}
        if session_id:
            req["session_id"] = session_id
        resp = await self._send(req)
        return resp.get("flags", [])

    async def add_rule(self, rule: dict) -> dict:
        return await self._send({"action": "add_rule", "rule": rule})

    async def remove_rule(self, rule_id: str) -> dict:
        return await self._send({"action": "remove_rule", "rule_id": rule_id})

    async def reset_flags(self, session_id: str | None = None) -> dict:
        req: dict = {"action": "reset"}
        if session_id:
            req["session_id"] = session_id
        return await self._send(req)

    async def reload_rules(self) -> dict:
        return await self._send({"action": "reload"})

    async def ping(self) -> bool:
        try:
            resp = await self._send({"action": "ping"})
            return resp.get("ok", False)
        except (ConnectionRefusedError, FileNotFoundError):
            return False


# ── CLI Interface ──


async def cli_main() -> None:
    project_dir = os.getcwd()
    socket_path = get_socket_path(project_dir)
    client = FlagManagerClient(socket_path)

    args = sys.argv[1:]

    if not args:
        print("Usage: client.py <command> [args...]")
        print("Commands: check, list-rules, list-flags, add-rule, remove-rule, reset, reload, ping")
        sys.exit(1)

    cmd = args[0]

    if cmd == "check" and len(args) >= 4:
        # check <session_id> <tool_name> <tool_input>
        result = await client.check(args[1], args[2], " ".join(args[3:]))
        print(json.dumps(result, ensure_ascii=False))

    elif cmd == "list-rules":
        rules = await client.list_rules()
        print(json.dumps(rules, indent=2, ensure_ascii=False))

    elif cmd == "list-flags":
        session_id = args[1] if len(args) >= 2 else None
        flags = await client.list_flags(session_id)
        print(json.dumps(flags, indent=2, ensure_ascii=False))

    elif cmd == "add-rule" and len(args) >= 2:
        rule = json.loads(args[1])
        result = await client.add_rule(rule)
        print(json.dumps(result, ensure_ascii=False))

    elif cmd == "remove-rule" and len(args) >= 2:
        result = await client.remove_rule(args[1])
        print(json.dumps(result, ensure_ascii=False))

    elif cmd == "reset":
        session_id = args[1] if len(args) >= 2 else None
        result = await client.reset_flags(session_id)
        print(json.dumps(result, ensure_ascii=False))

    elif cmd == "reload":
        result = await client.reload_rules()
        print(json.dumps(result, ensure_ascii=False))

    elif cmd == "ping":
        alive = await client.ping()
        print("alive" if alive else "dead")
        sys.exit(0 if alive else 1)

    else:
        print(f"Unknown command or missing args: {cmd}")
        sys.exit(1)


if __name__ == "__main__":
    try:
        asyncio.run(cli_main())
    except (ConnectionRefusedError, FileNotFoundError):
        print(f"No daemon is running for {os.getcwd()}", file=sys.stderr)
        sys.exit(1)
