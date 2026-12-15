#!/usr/bin/env python3
"""The Office — Local HTTP server using only Python's standard library."""

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "index.html"
DATA_FILE = BASE_DIR / "agents.json"

HOST = os.environ.get("STUDIO_FLOOR_HOST", "127.0.0.1")
PORT = int(os.environ.get("STUDIO_FLOOR_PORT", "8000"))

SCHEMA_VERSION = "the-office-v2"
VALID_STATUSES = ("WORKING", "IDLE", "DONE")
DATA_LOCK = threading.Lock()
ACTIVE_TOOL_CALLS: dict[str, str] = {}
DEPT_ROTATION: dict[str, int] = {}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def build_default_data() -> dict:
    return {
        "schema": SCHEMA_VERSION,
        "studio": "The Office",
        "branch": "Dunder Mifflin — Scranton Branch",
        "revision": 1,
        "updated_at": utc_now_iso(),
        "boss_state": {
            "action": "manage",
            "quote": "Scranton Branch live! Connected to Antigravity hooks & your clicks.",
            "event_label": "Watching bullpen · live",
            "updated_at": utc_now_iso(),
        },
        "live_events": [
            {
                "time": utc_now_iso(),
                "speaker": "Michael",
                "text": "Dunder Mifflin Scranton online — awaiting Antigravity hooks.",
            }
        ],
        "rooms": [
            {
                "id": "room-manager",
                "code": "MGR",
                "name": "Manager",
                "subtitle": "Corner Office · Live Sync",
                "accent": "#fbbf24",
                "isManagerOffice": True,
                "decor": "dundie",
                "agents": [
                    {
                        "id": "agt-michael",
                        "name": "Michael Scott",
                        "role": "Regional Manager",
                        "task": "Synced to Antigravity & your actions",
                        "status": "WORKING",
                        "isPlayer": True,
                        "avatar": {
                            "skin": "#f2c19c",
                            "hair": "#1f1b18",
                            "hairStyle": "slick",
                            "shirt": "#334155",
                            "tie": "#38bdf8",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#f8fafc",
                            "deskProp": "dundie",
                        },
                    }
                ],
            },
            {
                "id": "room-01",
                "code": "01",
                "name": "Sales",
                "subtitle": "Backend & File Edits",
                "accent": "#38bdf8",
                "decor": "paper",
                "agents": [
                    {
                        "id": "agt-jim",
                        "name": "Jim Halpert",
                        "role": "Sales Rep",
                        "task": "Closing Blue Cross paper renewal",
                        "status": "WORKING",
                        "avatar": {
                            "skin": "#f5c6a5",
                            "hair": "#5c3a21",
                            "hairStyle": "shaggy",
                            "shirt": "#93c5fd",
                            "tie": "#1e3a8a",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#e2e8f0",
                            "deskProp": "jello",
                        },
                    },
                    {
                        "id": "agt-dwight",
                        "name": "Dwight Schrute",
                        "role": "Asst. (to the) RM",
                        "task": "Auditing beet yields & top sales",
                        "status": "WORKING",
                        "avatar": {
                            "skin": "#f4c7a1",
                            "hair": "#6b4423",
                            "hairStyle": "middlepart",
                            "shirt": "#eab308",
                            "tie": "#713f12",
                            "accessory": "glasses",
                            "facialHair": "none",
                            "mug": "#991b1b",
                            "deskProp": "beet",
                        },
                    },
                    {
                        "id": "agt-pam",
                        "name": "Pam Beesly",
                        "role": "Sales & Reception",
                        "task": "Delivered client quote & sketch",
                        "status": "DONE",
                        "avatar": {
                            "skin": "#fae0cc",
                            "hair": "#b4653c",
                            "hairStyle": "wavy",
                            "shirt": "#f472b6",
                            "tie": "none",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#38bdf8",
                            "deskProp": "sketch",
                        },
                    },
                    {
                        "id": "agt-ryan",
                        "name": "Ryan Howard",
                        "role": "Temp / WUPHF",
                        "task": "Pitching WUPHF.com from closet",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#ecc19c",
                            "hair": "#18181b",
                            "hairStyle": "slick",
                            "shirt": "#1f2937",
                            "tie": "none",
                            "accessory": "none",
                            "facialHair": "stubble",
                            "mug": "#0f172a",
                            "deskProp": "note",
                        },
                    },
                ],
            },
            {
                "id": "room-02",
                "code": "02",
                "name": "Quality Assurance",
                "subtitle": "Commands, Tests & Browser",
                "accent": "#f59e0b",
                "decor": "cooler",
                "agents": [
                    {
                        "id": "agt-andy",
                        "name": "Andy Bernard",
                        "role": "QA Lead · Cornell",
                        "task": "Running acapella regression suite",
                        "status": "WORKING",
                        "avatar": {
                            "skin": "#f4c5a3",
                            "hair": "#8c5a2b",
                            "hairStyle": "preppy",
                            "shirt": "#fde047",
                            "tie": "#ec4899",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#dc2626",
                            "deskProp": "note",
                        },
                    },
                    {
                        "id": "agt-erin",
                        "name": "Erin Hannon",
                        "role": "QA Coordinator",
                        "task": "Verified browser checks cleanly",
                        "status": "DONE",
                        "avatar": {
                            "skin": "#f9d6be",
                            "hair": "#a34828",
                            "hairStyle": "bob",
                            "shirt": "#14b8a6",
                            "tie": "none",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#fb7185",
                            "deskProp": "plant",
                        },
                    },
                    {
                        "id": "agt-phyllis",
                        "name": "Phyllis Vance",
                        "role": "QA Specialist",
                        "task": "Checking Vance Refrigeration logs",
                        "status": "WORKING",
                        "avatar": {
                            "skin": "#f3c7aa",
                            "hair": "#7c4a32",
                            "hairStyle": "curly",
                            "shirt": "#a855f7",
                            "tie": "none",
                            "accessory": "glasses",
                            "facialHair": "none",
                            "mug": "#e879f9",
                            "deskProp": "plant",
                        },
                    },
                    {
                        "id": "agt-stanley",
                        "name": "Stanley Hudson",
                        "role": "Senior QA",
                        "task": "Crossword puzzle · waiting for 5 PM",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#7c4b2b",
                            "hair": "#1c1917",
                            "hairStyle": "receding",
                            "shirt": "#e2e8f0",
                            "tie": "#475569",
                            "accessory": "none",
                            "facialHair": "mustache",
                            "mug": "#f59e0b",
                            "deskProp": "pretzel",
                        },
                    },
                ],
            },
            {
                "id": "room-03",
                "code": "03",
                "name": "Pixel Art & Synth",
                "subtitle": "Frontend HTML / CSS / JS",
                "accent": "#c084fc",
                "decor": "easel",
                "agents": [
                    {
                        "id": "agt-angela",
                        "name": "Angela Martin",
                        "role": "Sprite Auditor",
                        "task": "Enforcing strict 16x16 palette",
                        "status": "WORKING",
                        "avatar": {
                            "skin": "#fbe1cd",
                            "hair": "#eab308",
                            "hairStyle": "bun",
                            "shirt": "#94a3b8",
                            "tie": "none",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#f8fafc",
                            "deskProp": "cat",
                        },
                    },
                    {
                        "id": "agt-kevin",
                        "name": "Kevin Malone",
                        "role": "Chiptune & Chili",
                        "task": "Simmered chili & exported BGM",
                        "status": "DONE",
                        "avatar": {
                            "skin": "#f1be9c",
                            "hair": "#44403c",
                            "hairStyle": "baldside",
                            "shirt": "#475569",
                            "tie": "#94a3b8",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#dc2626",
                            "deskProp": "chili",
                        },
                    },
                    {
                        "id": "agt-oscar",
                        "name": "Oscar Martinez",
                        "role": "Shader Architect",
                        "task": "Actually, tuned the CSS grid",
                        "status": "DONE",
                        "avatar": {
                            "skin": "#c98f65",
                            "hair": "#18181b",
                            "hairStyle": "short",
                            "shirt": "#3b82f6",
                            "tie": "#1e293b",
                            "accessory": "glasses",
                            "facialHair": "none",
                            "mug": "#38bdf8",
                            "deskProp": "note",
                        },
                    },
                    {
                        "id": "agt-toby",
                        "name": "Toby Flenderson",
                        "role": "Annex HR & Docs",
                        "task": "Quietly drafting Radon memo",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#ecc4a8",
                            "hair": "#9a7b56",
                            "hairStyle": "receding",
                            "shirt": "#d6c7a9",
                            "tie": "#78716c",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#a8a29e",
                            "deskProp": "note",
                        },
                    },
                ],
            },
            {
                "id": "room-04",
                "code": "04",
                "name": "Build & Release",
                "subtitle": "Subagents, Git & Ops",
                "accent": "#34d399",
                "decor": "copier",
                "agents": [
                    {
                        "id": "agt-creed",
                        "name": "Creed Bratton",
                        "role": "Quabity Release",
                        "task": "Deploying mystery build cleanly",
                        "status": "WORKING",
                        "avatar": {
                            "skin": "#e8bf9e",
                            "hair": "#cbd5e1",
                            "hairStyle": "receding",
                            "shirt": "#64748b",
                            "tie": "none",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#84cc16",
                            "deskProp": "plant",
                        },
                    },
                    {
                        "id": "agt-meredith",
                        "name": "Meredith Palmer",
                        "role": "Supplier Ops",
                        "task": "Secured CI runner discount",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#f5cbb0",
                            "hair": "#dc2626",
                            "hairStyle": "messy",
                            "shirt": "#7c3aed",
                            "tie": "none",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#f97316",
                            "deskProp": "note",
                        },
                    },
                    {
                        "id": "agt-darryl",
                        "name": "Darryl Philbin",
                        "role": "Warehouse Foreman",
                        "task": "Shipped v1.0 pallet & release",
                        "status": "DONE",
                        "avatar": {
                            "skin": "#6f4124",
                            "hair": "#111827",
                            "hairStyle": "fade",
                            "shirt": "#1d4ed8",
                            "tie": "none",
                            "accessory": "none",
                            "facialHair": "goatee",
                            "mug": "#34d399",
                            "deskProp": "synth",
                        },
                    },
                    {
                        "id": "agt-kelly",
                        "name": "Kelly Kapoor",
                        "role": "Release Comms",
                        "task": "Writing dramatic patch notes",
                        "status": "WORKING",
                        "avatar": {
                            "skin": "#b87a52",
                            "hair": "#111827",
                            "hairStyle": "long",
                            "shirt": "#ec4899",
                            "tie": "none",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#f472b6",
                            "deskProp": "phone",
                        },
                    },
                ],
            },
        ],
    }


def save_data_locked(data: dict) -> None:
    tmp_path = DATA_FILE.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp_path, DATA_FILE)


def load_data_locked() -> dict:
    if not DATA_FILE.exists():
        data = build_default_data()
        save_data_locked(data)
        return data
    try:
        with DATA_FILE.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if (
            not isinstance(data, dict)
            or data.get("schema") != SCHEMA_VERSION
            or not isinstance(data.get("rooms"), list)
        ):
            raise ValueError("Outdated or invalid agents.json schema")
        return data
    except (json.JSONDecodeError, ValueError, OSError):
        data = build_default_data()
        save_data_locked(data)
        return data


def load_or_create_data() -> dict:
    with DATA_LOCK:
        return load_data_locked()


MAX_LIVE_EVENTS = 150


def find_agent_with_room(data: dict, agent_id: str) -> tuple[dict | None, dict | None]:
    for room in data.get("rooms", []):
        for agent in room.get("agents", []):
            if agent.get("id") == agent_id:
                return agent, room
    return None, None


def append_live_event(
    data: dict,
    speaker: str,
    text: str,
    *,
    character: str = "",
    agent_id: str = "",
    department: str = "",
    status: str = "",
    tool: str = "",
    event: str = "",
) -> None:
    events = data.setdefault("live_events", [])
    if not isinstance(events, list):
        events = []
        data["live_events"] = events
    entry = {
        "time": utc_now_iso(),
        "speaker": speaker,
        "character": character or speaker,
        "agent_id": agent_id,
        "department": department,
        "status": status,
        "tool": tool,
        "event": event,
        "text": text,
    }
    events.insert(0, entry)
    del events[MAX_LIVE_EVENTS:]


def bump_revision(data: dict) -> str:
    now = utc_now_iso()
    data["revision"] = int(data.get("revision", 0)) + 1
    data["updated_at"] = now
    return now


def find_agent(data: dict, agent_id: str) -> dict | None:
    agent, _ = find_agent_with_room(data, agent_id)
    return agent


def find_room(data: dict, room_id: str) -> dict | None:
    for room in data.get("rooms", []):
        if room.get("id") == room_id:
            return room
    return None


def update_agent_status(agent_id: str, new_status: str) -> tuple[dict | None, str | None, int]:
    with DATA_LOCK:
        data = load_data_locked()
        agent, room = find_agent_with_room(data, agent_id)
        if agent is None:
            return None, None, int(data.get("revision", 0))

        prev = agent.get("status", "IDLE")
        agent["status"] = new_status
        updated_at = bump_revision(data)
        full_name = agent.get("name", agent_id)
        append_live_event(
            data,
            full_name.split()[0],
            f"Manual status override: {prev} -> {new_status}",
            character=full_name,
            agent_id=agent_id,
            department=room.get("name", "") if room else "",
            status=new_status,
            tool="manual_override",
            event="StatusOverride",
        )
        save_data_locked(data)
        return dict(agent), updated_at, int(data["revision"])


def process_hook_event(payload: dict) -> dict:
    with DATA_LOCK:
        data = load_data_locked()
        now = utc_now_iso()

        event_name = str(payload.get("event") or payload.get("hookEventName") or "PreToolUse").strip()
        tool_name = str(payload.get("tool") or "").strip()
        tool_call_id = str(payload.get("tool_call_id") or payload.get("toolCallId") or "").strip()
        agent_id = str(payload.get("agent_id") or payload.get("id") or "").strip()
        department = str(payload.get("department") or "").strip()
        raw_status = str(payload.get("status") or "").strip().upper()
        task_text = str(payload.get("task") or "").strip()
        michael_action = str(payload.get("michael_action") or "").strip()
        michael_quote = str(payload.get("michael_quote") or "").strip()

        michael, michael_room = find_agent_with_room(data, "agt-michael")
        affected_agents: list[dict] = []

        if event_name == "SessionStart":
            ACTIVE_TOOL_CALLS.clear()
            if michael:
                michael["status"] = "WORKING"
                if task_text:
                    michael["task"] = task_text
                affected_agents.append(dict(michael))
            data["boss_state"] = {
                "action": michael_action or "manage",
                "quote": michael_quote or "New Antigravity session started! Scranton Branch ready!",
                "event_label": "SessionStart · live",
                "updated_at": now,
            }
            append_live_event(
                data,
                "Michael",
                task_text or "Session started",
                character="Michael Scott",
                agent_id="agt-michael",
                department=michael_room.get("name", "Manager") if michael_room else "Manager",
                status="WORKING",
                tool="session_start",
                event="SessionStart",
            )

        elif event_name == "Stop":
            ACTIVE_TOOL_CALLS.clear()
            for room in data.get("rooms", []):
                for ag in room.get("agents", []):
                    if ag.get("status") == "WORKING":
                        ag["status"] = "DONE"
                        if ag.get("id") == "agt-michael" and task_text:
                            ag["task"] = task_text
                        affected_agents.append(dict(ag))
            data["boss_state"] = {
                "action": michael_action or "celebrate",
                "quote": michael_quote or "Turn complete! Dundies for the whole Scranton branch!",
                "event_label": "Stop · Turn complete",
                "updated_at": now,
            }
            append_live_event(
                data,
                "Michael",
                task_text or "Turn finished — active agents marked DONE",
                character="Michael Scott",
                agent_id="agt-michael",
                department="Manager",
                status="DONE",
                tool="turn_stop",
                event="Stop",
            )

        else:
            # PreToolUse / PostToolUse or generic live update
            target_agent = None
            target_room = None
            if event_name == "PostToolUse" and tool_call_id and tool_call_id in ACTIVE_TOOL_CALLS:
                mapped_id = ACTIVE_TOOL_CALLS.pop(tool_call_id)
                target_agent, target_room = find_agent_with_room(data, mapped_id)

            if target_agent is None and agent_id:
                target_agent, target_room = find_agent_with_room(data, agent_id)

            if target_agent is None and department:
                room = find_room(data, department)
                if room and room.get("agents"):
                    agents_in_room = room["agents"]
                    idx = DEPT_ROTATION.get(department, 0) % len(agents_in_room)
                    DEPT_ROTATION[department] = idx + 1
                    target_agent = agents_in_room[idx]
                    target_room = room

            if target_agent is None:
                target_agent, target_room = find_agent_with_room(data, "agt-creed")
                if target_agent is None:
                    target_agent, target_room = michael, michael_room

            if raw_status in VALID_STATUSES:
                next_status = raw_status
            elif event_name == "PostToolUse":
                next_status = "DONE"
            else:
                next_status = "WORKING"

            if target_agent is not None:
                target_agent["status"] = next_status
                if task_text:
                    target_agent["task"] = task_text
                if tool_name:
                    target_agent["last_tool"] = tool_name
                target_agent["last_event_at"] = now
                if event_name == "PreToolUse" and tool_call_id:
                    ACTIVE_TOOL_CALLS[tool_call_id] = target_agent["id"]
                affected_agents.append(dict(target_agent))

                if michael and target_agent.get("id") != "agt-michael":
                    michael["status"] = "WORKING" if next_status == "WORKING" else michael.get("status", "WORKING")
                    if task_text:
                        michael["task"] = f"Live: {task_text}"

                full_name = target_agent.get("name", "Agent")
                first_name = full_name.split()[0]
                dept_name = target_room.get("name", "") if target_room else ""
                default_action = (
                    "shock"
                    if target_agent.get("id") == "agt-toby"
                    else ("celebrate" if next_status == "DONE" else "typing")
                )
                default_quote = (
                    f"{first_name}: {task_text}"
                    if task_text
                    else f"{first_name} is now {next_status} ({tool_name or event_name})"
                )
                data["boss_state"] = {
                    "action": michael_action or default_action,
                    "quote": michael_quote or default_quote,
                    "event_label": f"{event_name} · {first_name}",
                    "updated_at": now,
                }
                append_live_event(
                    data,
                    first_name,
                    task_text if task_text else f"{event_name} ({tool_name})",
                    character=full_name,
                    agent_id=target_agent.get("id", ""),
                    department=dept_name,
                    status=next_status,
                    tool=tool_name,
                    event=event_name,
                )

        updated_at = bump_revision(data)
        save_data_locked(data)
        return {
            "ok": True,
            "event": event_name,
            "revision": data["revision"],
            "updated_at": updated_at,
            "agents": affected_agents,
        }


class StudioFloorHandler(BaseHTTPRequestHandler):
    server_version = "TheOfficeFloor/2.0"

    def log_message(self, format: str, *args) -> None:
        # Keep logs quiet for high-frequency GET /api/agents polling
        if args and isinstance(args[0], str) and args[0].startswith("GET /api/agents "):
            return
        super().log_message(format, *args)

    def send_json(self, status_code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_html(self, file_path: Path) -> None:
        try:
            body = file_path.read_bytes()
        except OSError:
            self.send_json(500, {"error": "index.html not found"})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def read_json_body(self) -> tuple[dict | None, str | None]:
        content_length = int(self.headers.get("Content-Length", "0") or "0")
        if content_length <= 0 or content_length > 131072:
            return None, "Invalid or missing JSON payload"
        raw_body = self.rfile.read(content_length)
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, "Malformed JSON payload"
        if not isinstance(payload, dict):
            return None, "JSON body must be an object"
        return payload, None

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self.send_html(INDEX_FILE)
            return
        if path == "/api/agents":
            data = load_or_create_data()
            self.send_json(200, data)
            return
        self.send_json(404, {"error": f"Not found: {path}"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path

        if path == "/api/hook-event":
            payload, err = self.read_json_body()
            if err is not None:
                self.send_json(400, {"error": err})
                return
            result = process_hook_event(payload)
            self.send_json(200, result)
            return

        if path == "/api/agents/status":
            payload, err = self.read_json_body()
            if err is not None:
                self.send_json(400, {"error": err})
                return

            agent_id = payload.get("id") or payload.get("agent_id")
            raw_status = payload.get("status")

            if not isinstance(agent_id, str) or not agent_id.strip():
                self.send_json(400, {"error": "Missing required field: id"})
                return
            if not isinstance(raw_status, str):
                self.send_json(400, {"error": "Missing required field: status"})
                return

            status = raw_status.strip().upper()
            if status not in VALID_STATUSES:
                self.send_json(
                    400,
                    {
                        "error": f"Invalid status '{raw_status}'. Must be one of: {', '.join(VALID_STATUSES)}"
                    },
                )
                return

            updated_agent, updated_at, revision = update_agent_status(agent_id.strip(), status)
            if updated_agent is None:
                self.send_json(404, {"error": f"Agent not found: {agent_id}"})
                return

            self.send_json(
                200,
                {
                    "ok": True,
                    "agent": updated_agent,
                    "revision": revision,
                    "updated_at": updated_at,
                },
            )
            return

        self.send_json(404, {"error": f"Not found: {path}"})


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"


def main() -> None:
    load_or_create_data()
    server = ReusableThreadingHTTPServer((HOST, PORT), StudioFloorHandler)
    print(f"The Office server listening at http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down The Office server...", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
