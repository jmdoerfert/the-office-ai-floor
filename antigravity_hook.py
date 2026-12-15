#!/usr/bin/env python3
"""Antigravity lifecycle hook bridge for The Office live dashboard.

Reads Antigravity hook JSON from stdin, maps the active tool/task to a
Dunder Mifflin character, and POSTs to http://127.0.0.1:8000/api/hook-event
with a short timeout. Always fails silently and exits 0 so Antigravity is
never blocked if the dashboard server is offline.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request

HOOK_URL = os.environ.get("THE_OFFICE_HOOK_URL", "http://127.0.0.1:8000/api/hook-event")
HTTP_TIMEOUT_SECONDS = 0.6

FRONTEND_EXTS = {".html", ".htm", ".css", ".scss", ".less", ".js", ".jsx", ".ts", ".tsx", ".svg", ".vue", ".svelte"}
FILE_TOOLS = {
    "write_file",
    "edit_file",
    "read_file",
    "view_file",
    "write_to_file",
    "replace_file_content",
    "multi_replace_file_content",
    "view_file_outline",
    "view_code_item",
}
QA_TOOLS = {
    "run_command",
    "command_status",
    "read_terminal",
    "manage_task",
    "send_command_input",
}


def short_text(text: str, limit: int = 44) -> str:
    clean = " ".join(str(text or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


def extract_file_path(args: dict) -> str:
    for key in (
        "Path",
        "path",
        "TargetFile",
        "AbsolutePath",
        "file_path",
        "File",
        "filepath",
        "ScriptPath",
    ):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def extract_command(args: dict) -> str:
    for key in ("CommandLine", "command", "Command", "cmd"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def stable_pick(options: list[str], seed: str) -> str:
    digest = hashlib.md5(seed.encode("utf-8", errors="ignore")).digest()
    return options[digest[0] % len(options)]


def map_tool_to_character(tool_name: str, args: dict, event_name: str, error_text: str) -> tuple[str, str, str, str]:
    """Return (department_id, agent_id, live_task_description, michael_quote)."""
    t = (tool_name or "").strip().lower()
    is_post = event_name == "PostToolUse"

    # 1. File tools -> Pixel Art & Synth (frontend) OR Sales (backend/general code)
    if t in FILE_TOOLS:
        file_path = extract_file_path(args)
        name = Path(file_path).name if file_path else "file"
        ext = Path(file_path).suffix.lower() if file_path else ""

        is_read = t in ("read_file", "view_file", "view_file_outline", "view_code_item")
        is_write = t in ("write_file", "write_to_file")
        if is_post:
            verb = "Read" if is_read else ("Wrote" if is_write else "Edited")
        else:
            verb = "Reading" if is_read else ("Writing" if is_write else "Editing")
        task = short_text(f"{verb} {name}")

        if ext in FRONTEND_EXTS:
            # Pixel Art & Synth: Angela, Kevin, Oscar, Toby
            if is_read:
                agent_id = "agt-toby"
                quote = f"Toby is {task.lower()} in the Annex. Why?!"
            elif ext in (".css", ".scss", ".less", ".svg"):
                agent_id = "agt-angela"
                quote = f"Angela is enforcing strict pixel CSS: {task}"
            elif ext in (".html", ".htm"):
                agent_id = "agt-oscar"
                quote = f"Oscar says 'Actually...' while {task.lower()}."
            else:
                agent_id = "agt-kevin"
                quote = f"Kevin's cooking JS like famous chili: {task}"
            return "room-03", agent_id, task, quote

        # Sales: Jim, Dwight, Pam, Ryan
        if is_read:
            agent_id = "agt-pam"
            quote = f"Pam is on it: {task}!"
        elif ext in (".json", ".toml", ".yaml", ".yml", ".md", ".txt", ".env"):
            agent_id = "agt-ryan"
            quote = f"Ryan's handling config: {task}"
        else:
            agent_id = stable_pick(["agt-jim", "agt-dwight"], f"{t}:{name}")
            who = "Jimbo" if agent_id == "agt-jim" else "Dwight"
            quote = f"{who} is crushing backend code: {task}!"
        return "room-01", agent_id, task, quote

    # 2. Browser tools -> Quality Assurance (Gabe Lewis)
    if t.startswith("browser") or "browser" in t:
        action = t.replace("browser_", "").replace("_", " ").strip() or "check"
        task = short_text(("Checked browser " if is_post else "Browser ") + action)
        return "room-02", "agt-gabe", task, f"Gabe is auditing the UI: {task}!"

    # 3. Shell / command tools -> Build & Release if git, else Quality Assurance
    if t in QA_TOOLS:
        cmd = extract_command(args)
        summary = str(args.get("toolSummary") or "").strip()
        cmd_lower = cmd.lower()

        # Route git commands to Build & Release (Darryl)
        if cmd_lower.startswith("git ") or " git " in cmd_lower:
            label = short_text(cmd, 34) if cmd else (summary or "git")
            task = short_text(("Ran " if is_post else "Running ") + label)
            return "room-04", "agt-darryl", task, f"Darryl's shipping git ops: {task}"

        label = short_text(summary or cmd or t, 34)
        if error_text and is_post:
            task = short_text(f"Check failed: {label}")
        else:
            prefix = "Ran " if is_post else "Running "
            task = short_text(prefix + label)

        if any(k in cmd_lower for k in ("pytest", "unittest", "test", "vitest", "jest")):
            return "room-02", "agt-andy", task, f"Nard Dog on QA tests: {task}!"
        if any(k in cmd_lower for k in ("curl", "invoke-webrequest", "invoke-restmethod", "lint", "ruff")):
            return "room-02", "agt-phyllis", task, f"Phyllis is checking endpoints: {task}"
        if t == "manage_task":
            return "room-02", "agt-stanley", task, f"Stanley checked background tasks: {task}"
        agent_id = stable_pick(["agt-andy", "agt-gabe", "agt-phyllis", "agt-stanley"], cmd or summary or t)
        who = {"agt-andy": "Andy", "agt-gabe": "Gabe", "agt-phyllis": "Phyllis", "agt-stanley": "Stanley"}[agent_id]
        return "room-02", agent_id, task, f"{who} on QA terminal: {task}"

    # 4. Build & Release: subagents, messaging, planning, search, other tools
    if t in ("invoke_subagent", "define_subagent", "run_workflow"):
        role = str(args.get("Role") or args.get("TypeName") or args.get("Description") or "subagent").strip()
        task = short_text(("Finished: " if is_post else "Subagent: ") + role)
        return "room-04", "agt-creed", task, f"Creed delegated to {role}!"

    if t in ("send_message", "ask_question", "search_web", "search_marketplace"):
        query = str(args.get("query") or args.get("Recipient") or "").strip()
        base = f"{t.replace('_', ' ')} {query}".strip()
        task = short_text(base)
        return "room-04", "agt-kelly", task, f"Kelly's on comms: {task}!"

    if t in ("manage_subagents", "schedule"):
        task = short_text(f"{'Managed' if is_post else 'Managing'} {t.replace('_', ' ')}")
        return "room-04", "agt-darryl", task, f"Darryl's coordinating ops: {task}"

    # update_steps, update_focus, or any other tool
    focus = str(args.get("focus") or "").strip()
    task = short_text(focus if focus else f"{'Finished' if is_post else 'Running'} {t or 'tool'}")
    return "room-04", "agt-meredith", task, f"Meredith's handling release ops: {task}"


def post_event(payload: dict) -> None:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        HOOK_URL,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS):
            pass
    except Exception:
        # Fail silently if The Office server is offline or slow
        pass


def emit_hook_stdout(event_name: str) -> None:
    if event_name == "PreToolUse":
        sys.stdout.write('{"decision": "allow"}\n')
    else:
        sys.stdout.write("{}\n")
    sys.stdout.flush()


def main() -> int:
    raw = ""
    try:
        raw = sys.stdin.read()
    except Exception:
        raw = ""

    event_name = ""
    try:
        hook_data = json.loads(raw) if raw.strip() else {}
    except Exception:
        hook_data = {}

    if not isinstance(hook_data, dict):
        hook_data = {}

    event_name = str(hook_data.get("hookEventName") or "").strip()

    try:
        if event_name == "SessionStart":
            prompt_hint = short_text(hook_data.get("lastUserInput") or "Antigravity session started", 42)
            post_event(
                {
                    "event": "SessionStart",
                    "agent_id": "agt-michael",
                    "status": "WORKING",
                    "task": prompt_hint,
                    "michael_action": "manage",
                    "michael_quote": "New Antigravity session! Let's make Scranton proud!",
                    "source": "antigravity",
                }
            )
        elif event_name == "Stop":
            reason = str(hook_data.get("terminationReason") or "NO_TOOL_CALL")
            post_event(
                {
                    "event": "Stop",
                    "status": "DONE",
                    "task": "Turn completed" if reason == "NO_TOOL_CALL" else short_text(f"Stopped ({reason})"),
                    "michael_action": "celebrate",
                    "michael_quote": "Turn complete! Dundies for the whole Scranton branch!",
                    "source": "antigravity",
                }
            )
        elif event_name in ("PreToolUse", "PostToolUse"):
            tool_call = hook_data.get("toolCall") if isinstance(hook_data.get("toolCall"), dict) else {}
            tool_name = str(tool_call.get("name") or hook_data.get("toolName") or "").strip()
            tool_call_id = str(tool_call.get("id") or "").strip()
            args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
            error_text = str(hook_data.get("error") or "").strip()

            dept_id, agent_id, task_text, quote = map_tool_to_character(
                tool_name, args, event_name, error_text
            )
            status = "WORKING" if event_name == "PreToolUse" else "DONE"
            michael_action = (
                "shock"
                if agent_id == "agt-toby"
                else ("typing" if status == "WORKING" else "celebrate")
            )

            post_event(
                {
                    "event": event_name,
                    "department": dept_id,
                    "agent_id": agent_id,
                    "status": status,
                    "task": task_text,
                    "tool": tool_name,
                    "tool_call_id": tool_call_id,
                    "michael_action": michael_action,
                    "michael_quote": quote,
                    "source": "antigravity",
                }
            )
    except Exception:
        pass

    emit_hook_stdout(event_name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
