#!/usr/bin/env python3
"""The Office — Local HTTP server using only Python's standard library."""

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "index.html"
DATA_FILE = BASE_DIR / "agents.json"
DISPATCH_FILE = BASE_DIR / ".agents" / "dispatch.json"
CHARACTER_TAG_RE = re.compile(r"\[\s*character\s*:\s*([A-Za-z][A-Za-z\s.-]{0,28}?)\s*\]", re.IGNORECASE)

HOST = os.environ.get("STUDIO_FLOOR_HOST", "127.0.0.1")
PORT = int(os.environ.get("STUDIO_FLOOR_PORT", "8000"))

SCHEMA_VERSION = "the-office-v2"
VALID_STATUSES = ("WORKING", "IDLE", "DONE")
MAX_LIVE_EVENTS = 150

MIN_WORKING_SECONDS = float(os.environ.get("THE_OFFICE_MIN_WORKING_SEC", "4.0"))
DONE_TO_IDLE_SECONDS = float(os.environ.get("THE_OFFICE_DONE_TO_IDLE_SEC", "20.0"))

DATA_LOCK = threading.Lock()
ACTIVE_TOOL_CALLS: dict[str, str] = {}
DEPT_ROTATION: dict[str, int] = {}
LIFECYCLE_STATE: dict[str, dict] = {}
STOP_EVENT = threading.Event()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


SIGNATURE_DESK_PROPS: dict[str, tuple[str, str]] = {
    "agt-michael": ("dundie", "\"World's Best Boss\" mug & gold Dundie trophy"),
    "agt-jim": ("teapot", "Green Secret Santa teapot"),
    "agt-dwight": ("jello", "Stapler in Jell-O"),
    "agt-pam": ("palette", "Artist's paint palette & brush"),
    "agt-ryan": ("pita", "Burnt cheese pita"),
    "agt-andy": ("banjo", "Mini banjo"),
    "agt-gabe": ("vhs", "Horror movie VHS tape"),
    "agt-phyllis": ("yarn", "Yarn ball & knitting needles"),
    "agt-stanley": ("pretzel", "Soft pretzel with salt"),
    "agt-angela": ("cat", "Small desk cat"),
    "agt-kevin": ("chili", "Pot of famous chili"),
    "agt-oscar": ("calculator", "Accounting calculator"),
    "agt-toby": ("rock", "Rock with yellow Post-it note"),
    "agt-creed": ("mungbeans", "Jar of sprouting mung beans"),
    "agt-meredith": ("flask", "Silver hip flask"),
    "agt-darryl": ("synth", "Mini keyboard synth"),
    "agt-kelly": ("magazine", "Pink celebrity gossip magazine"),
}


def build_gabe_agent() -> dict:
    return {
        "id": "agt-gabe",
        "name": "Gabe Lewis",
        "role": "QA Coordinator · Sabre",
        "task": "Standing by for browser & QA checks",
        "status": "IDLE",
        "avatar": {
            "skin": "#f7dcc8",
            "hair": "#231f20",
            "hairStyle": "slick",
            "shirt": "#c7c0b0",
            "tie": "#4b5563",
            "accessory": "none",
            "facialHair": "none",
            "mug": "#334155",
            "deskProp": "vhs",
            "deskItem": "Horror movie VHS tape",
            "tall": True,
        },
    }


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
                "character": "Michael Scott",
                "agent_id": "agt-michael",
                "department": "Manager",
                "status": "IDLE",
                "tool": "startup",
                "event": "Startup",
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
                        "status": "IDLE",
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
                        "task": "Standing by for backend code edits",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#f5c6a5",
                            "hair": "#5c3a21",
                            "hairStyle": "shaggy",
                            "shirt": "#93c5fd",
                            "tie": "#1e3a8a",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#e2e8f0",
                            "deskProp": "teapot",
                            "deskItem": "Green Secret Santa teapot",
                        },
                    },
                    {
                        "id": "agt-dwight",
                        "name": "Dwight Schrute",
                        "role": "Asst. (to the) RM",
                        "task": "Ready for high-priority Python edits",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#f4c7a1",
                            "hair": "#6b4423",
                            "hairStyle": "middlepart",
                            "shirt": "#eab308",
                            "tie": "#713f12",
                            "accessory": "glasses",
                            "facialHair": "none",
                            "mug": "#991b1b",
                            "deskProp": "jello",
                            "deskItem": "Stapler in Jell-O",
                        },
                    },
                    {
                        "id": "agt-pam",
                        "name": "Pam Beesly",
                        "role": "Sales Rep",
                        "task": "Standing by to read project files",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#fae0cc",
                            "hair": "#b4653c",
                            "hairStyle": "wavy",
                            "shirt": "#f472b6",
                            "tie": "none",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#38bdf8",
                            "deskProp": "palette",
                            "deskItem": "Artist's paint palette & brush",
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
                            "deskProp": "pita",
                            "deskItem": "Burnt cheese pita",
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
                        "task": "Standing by for test runs",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#f4c5a3",
                            "hair": "#8c5a2b",
                            "hairStyle": "preppy",
                            "shirt": "#fde047",
                            "tie": "#ec4899",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#dc2626",
                            "deskProp": "banjo",
                            "deskItem": "Mini banjo",
                        },
                    },
                    build_gabe_agent(),
                    {
                        "id": "agt-phyllis",
                        "name": "Phyllis Vance",
                        "role": "QA Specialist",
                        "task": "Ready for endpoint & lint checks",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#f3c7aa",
                            "hair": "#7c4a32",
                            "hairStyle": "curly",
                            "shirt": "#a855f7",
                            "tie": "none",
                            "accessory": "glasses",
                            "facialHair": "none",
                            "mug": "#e879f9",
                            "deskProp": "yarn",
                            "deskItem": "Yarn ball & knitting needles",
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
                        "task": "Standing by for CSS & SVG polish",
                        "status": "IDLE",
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
                        "task": "Simmering chili & JS bundles",
                        "status": "IDLE",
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
                        "task": "Ready to refine HTML & Canvas UI",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#c98f65",
                            "hair": "#18181b",
                            "hairStyle": "short",
                            "shirt": "#3b82f6",
                            "tie": "#1e293b",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#38bdf8",
                            "deskProp": "calculator",
                            "deskItem": "Accounting calculator",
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
                            "deskProp": "rock",
                            "deskItem": "Rock with yellow Post-it note",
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
                        "task": "Standing by for subagent ops",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#e8bf9e",
                            "hair": "#cbd5e1",
                            "hairStyle": "receding",
                            "shirt": "#64748b",
                            "tie": "none",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#84cc16",
                            "deskProp": "mungbeans",
                            "deskItem": "Jar of sprouting mung beans",
                        },
                    },
                    {
                        "id": "agt-meredith",
                        "name": "Meredith Palmer",
                        "role": "Supplier Ops",
                        "task": "Standing by for planning & ops",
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
                            "deskProp": "flask",
                            "deskItem": "Silver hip flask",
                        },
                    },
                    {
                        "id": "agt-darryl",
                        "name": "Darryl Philbin",
                        "role": "Warehouse Foreman",
                        "task": "Ready for git & release builds",
                        "status": "IDLE",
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
                            "deskItem": "Mini keyboard synth",
                        },
                    },
                    {
                        "id": "agt-kelly",
                        "name": "Kelly Kapoor",
                        "role": "Release Comms",
                        "task": "Standing by for messages & web search",
                        "status": "IDLE",
                        "avatar": {
                            "skin": "#b87a52",
                            "hair": "#111827",
                            "hairStyle": "long",
                            "shirt": "#ec4899",
                            "tie": "none",
                            "accessory": "none",
                            "facialHair": "none",
                            "mug": "#f472b6",
                            "deskProp": "magazine",
                            "deskItem": "Pink celebrity gossip magazine",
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


def migrate_data_locked(data: dict) -> bool:
    """Migrate existing agents.json in-place without deleting history."""
    changed = False
    gabe_template = build_gabe_agent()

    for room in data.get("rooms", []):
        agents = room.get("agents", [])
        if room.get("id") == "room-02":
            has_gabe = False
            for idx, ag in enumerate(agents):
                if ag.get("id") == "agt-erin" or ag.get("name") == "Erin Hannon":
                    agents[idx] = gabe_template
                    has_gabe = True
                    changed = True
                elif ag.get("id") == "agt-gabe":
                    has_gabe = True
                    av = ag.setdefault("avatar", {})
                    if not av.get("tall"):
                        av["tall"] = True
                        changed = True
            if not has_gabe and len(agents) < 4:
                agents.append(gabe_template)
                changed = True
        else:
            # Ensure Erin is not kept as an active agent in any other room
            filtered = [
                ag for ag in agents if ag.get("id") != "agt-erin" and ag.get("name") != "Erin Hannon"
            ]
            if len(filtered) != len(agents):
                room["agents"] = filtered
                changed = True

        for ag in room.get("agents", []):
            aid = ag.get("id", "")
            av = ag.setdefault("avatar", {})
            if aid == "agt-oscar" or ag.get("name") == "Oscar Martinez":
                if av.get("accessory") != "none":
                    av["accessory"] = "none"
                    changed = True
            if aid == "agt-pam" and ag.get("role") == "Sales & Reception":
                ag["role"] = "Sales Rep"
                changed = True
            if aid in SIGNATURE_DESK_PROPS:
                prop_key, prop_label = SIGNATURE_DESK_PROPS[aid]
                if av.get("deskProp") != prop_key:
                    av["deskProp"] = prop_key
                    changed = True
                if av.get("deskItem") != prop_label:
                    av["deskItem"] = prop_label
                    changed = True

    if changed:
        bump_revision(data)
        save_data_locked(data)
    return changed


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
        migrate_data_locked(data)
        return data
    except (json.JSONDecodeError, ValueError, OSError):
        data = build_default_data()
        save_data_locked(data)
        return data


def get_lifecycle_entry(agent_id: str) -> dict:
    entry = LIFECYCLE_STATE.get(agent_id)
    if entry is None:
        entry = {
            "active_calls": set(),
            "working_since": None,
            "pending_done": False,
            "done_since": None,
            "manual_override": False,
        }
        LIFECYCLE_STATE[agent_id] = entry
    return entry


def settle_startup_statuses_locked() -> None:
    """On startup, migrate agents.json and ensure non-active agents start on IDLE."""
    data = load_data_locked()
    now_mono = time.monotonic()
    changed = False

    for room in data.get("rooms", []):
        for ag in room.get("agents", []):
            aid = ag.get("id", "")
            st = get_lifecycle_entry(aid)
            status = ag.get("status", "IDLE")
            if status in ("WORKING", "DONE"):
                # Reset stale non-active agents to IDLE so nobody stays stuck on DONE across restarts
                ag["status"] = "IDLE"
                st["active_calls"].clear()
                st["working_since"] = None
                st["pending_done"] = False
                st["done_since"] = None
                st["manual_override"] = False
                changed = True
            else:
                st["done_since"] = None
                st["working_since"] = None
                st["pending_done"] = False
                st["manual_override"] = False

    if changed:
        bump_revision(data)
        save_data_locked(data)


def tick_lifecycle_locked(data: dict) -> bool:
    """Advance automatic WORKING->DONE (after 4s min) and DONE->IDLE (after 20s)."""
    now_mono = time.monotonic()
    changed = False

    for room in data.get("rooms", []):
        for ag in room.get("agents", []):
            aid = ag.get("id", "")
            st = LIFECYCLE_STATE.get(aid)
            if not st or st.get("manual_override"):
                continue

            status = ag.get("status")
            if status == "WORKING" and st.get("pending_done") and not st.get("active_calls"):
                working_since = st.get("working_since")
                if working_since is None or (now_mono - working_since) >= MIN_WORKING_SECONDS:
                    ag["status"] = "DONE"
                    st["pending_done"] = False
                    st["working_since"] = None
                    st["done_since"] = now_mono
                    changed = True
            elif status == "DONE":
                done_since = st.get("done_since")
                if done_since is not None and (now_mono - done_since) >= DONE_TO_IDLE_SECONDS:
                    ag["status"] = "IDLE"
                    st["done_since"] = None
                    changed = True

    if changed:
        bump_revision(data)
        save_data_locked(data)
    return changed


def lifecycle_worker_loop() -> None:
    while not STOP_EVENT.wait(0.25):
        try:
            with DATA_LOCK:
                if DATA_FILE.exists():
                    data = load_data_locked()
                    tick_lifecycle_locked(data)
        except Exception:
            pass


def load_or_create_data() -> dict:
    with DATA_LOCK:
        data = load_data_locked()
        tick_lifecycle_locked(data)
        return data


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

        # Manual desk click overrides automatic timers until the next live hook event
        st = get_lifecycle_entry(agent_id)
        st["active_calls"].clear()
        st["working_since"] = None
        st["pending_done"] = False
        st["done_since"] = None
        st["manual_override"] = True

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


def mark_agent_working_hook(agent: dict, now_mono: float, tool_call_id: str = "") -> None:
    aid = agent.get("id", "")
    st = get_lifecycle_entry(aid)
    st["manual_override"] = False
    st["pending_done"] = False
    st["done_since"] = None
    st["working_since"] = now_mono
    if tool_call_id:
        st["active_calls"].add(tool_call_id)
    agent["status"] = "WORKING"


def mark_agent_finished_hook(agent: dict, now_mono: float, tool_call_id: str = "") -> str:
    """Finish hook work while honoring the minimum 4-second WORKING visibility window."""
    aid = agent.get("id", "")
    st = get_lifecycle_entry(aid)
    st["manual_override"] = False
    if tool_call_id:
        st["active_calls"].discard(tool_call_id)

    if st["active_calls"]:
        agent["status"] = "WORKING"
        return "WORKING"

    working_since = st.get("working_since")
    if working_since is not None and (now_mono - working_since) < MIN_WORKING_SECONDS:
        # Hold WORKING until 4 seconds have passed; lifecycle worker flips to DONE cleanly
        st["pending_done"] = True
        agent["status"] = "WORKING"
        return "WORKING"

    st["pending_done"] = False
    st["working_since"] = None
    st["done_since"] = now_mono
    agent["status"] = "DONE"
    return "DONE"


def find_agent_by_name(data: dict, raw_name: str) -> tuple[dict | None, dict | None]:
    key = " ".join(str(raw_name or "").strip().lower().split())
    if not key or "erin" in key:
        return None, None
    first_token = key.split()[0]
    for room in data.get("rooms", []):
        for agent in room.get("agents", []):
            aid = str(agent.get("id", "")).lower()
            full = str(agent.get("name", "")).lower()
            first = full.split()[0] if full else ""
            if key in (aid, full, first) or first_token == first:
                return agent, room
    return None, None


def extract_character_tag_from_payload(payload: dict) -> tuple[str | None, str]:
    """Extract [Character: <Name>] from payload fields or nested toolCall.args."""
    explicit_char = payload.get("character")
    if isinstance(explicit_char, str) and explicit_char.strip():
        return explicit_char.strip(), ""

    texts: list[str] = []
    for k in ("task", "prompt", "Prompt", "description", "Description", "Role", "Message"):
        v = payload.get(k)
        if isinstance(v, str) and v.strip():
            texts.append(v)

    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict):
        tc_args = tool_call.get("args")
        if isinstance(tc_args, dict):
            for k in ("Prompt", "Role", "Description", "Message", "task", "focus"):
                v = tc_args.get(k)
                if isinstance(v, str) and v.strip():
                    texts.append(v)

    for text in texts:
        m = CHARACTER_TAG_RE.search(text)
        if m:
            cleaned = CHARACTER_TAG_RE.sub("", text, count=1).strip(" :-–—\n\t")
            first_line = cleaned.splitlines()[0].strip() if cleaned else ""
            return m.group(1).strip(), first_line
    return None, ""


def resolve_agent_from_dispatch_file(data: dict, department: str) -> tuple[dict | None, dict | None]:
    try:
        if not DISPATCH_FILE.exists():
            return None, None
        raw = DISPATCH_FILE.read_text(encoding="utf-8").strip()
        if not raw:
            return None, None
        dispatch = json.loads(raw)
        if not isinstance(dispatch, dict):
            return None, None
    except Exception:
        return None, None

    raw_chars = dispatch.get("characters")
    if isinstance(raw_chars, list) and raw_chars:
        resolved: list[tuple[dict, dict]] = []
        for item in raw_chars:
            ag, rm = find_agent_by_name(data, str(item))
            if ag is not None and rm is not None and ag.get("id") != "agt-michael":
                resolved.append((ag, rm))
        if resolved:
            same_dept = [(ag, rm) for ag, rm in resolved if rm.get("id") == department]
            pool = same_dept if same_dept else resolved
            rot_key = f"dispatch:{department or 'all'}"
            idx = DEPT_ROTATION.get(rot_key, 0) % len(pool)
            DEPT_ROTATION[rot_key] = idx + 1
            return pool[idx]

    raw_depts = dispatch.get("departments")
    if isinstance(raw_depts, list) and raw_depts:
        dept_aliases = {
            "sales": "room-01",
            "room-01": "room-01",
            "qa": "room-02",
            "quality assurance": "room-02",
            "room-02": "room-02",
            "pixel art": "room-03",
            "pixel art & synth": "room-03",
            "room-03": "room-03",
            "build & release": "room-04",
            "build & rel": "room-04",
            "room-04": "room-04",
        }
        pool: list[tuple[dict, dict]] = []
        for d in raw_depts:
            rid = dept_aliases.get(str(d).strip().lower())
            rm = find_room(data, rid) if rid else None
            if rm:
                for ag in rm.get("agents", []):
                    pool.append((ag, rm))
        if pool:
            rot_key = "dispatch:depts"
            idx = DEPT_ROTATION.get(rot_key, 0) % len(pool)
            DEPT_ROTATION[rot_key] = idx + 1
            return pool[idx]

    return None, None


def clear_dispatch_file_safe() -> None:
    try:
        if DISPATCH_FILE.exists():
            DISPATCH_FILE.unlink()
    except Exception:
        pass


def process_hook_event(payload: dict) -> dict:
    with DATA_LOCK:
        data = load_data_locked()
        now = utc_now_iso()
        now_mono = time.monotonic()

        event_name = str(payload.get("event") or payload.get("hookEventName") or "PreToolUse").strip()
        tool_name = str(payload.get("tool") or "").strip()
        tool_call_id = str(payload.get("tool_call_id") or payload.get("toolCallId") or "").strip()
        agent_id = str(payload.get("agent_id") or payload.get("id") or "").strip()
        if agent_id == "agt-erin":
            agent_id = "agt-gabe"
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
                mark_agent_working_hook(michael, now_mono)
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
            clear_dispatch_file_safe()
            for room in data.get("rooms", []):
                for ag in room.get("agents", []):
                    aid = ag.get("id", "")
                    st = get_lifecycle_entry(aid)
                    if st.get("manual_override"):
                        continue
                    if ag.get("status") == "WORKING":
                        st["active_calls"].clear()
                        if aid == "agt-michael" and task_text:
                            ag["task"] = task_text
                        mark_agent_finished_hook(ag, now_mono)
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
                task_text or "Turn finished — active agents wrapping up",
                character="Michael Scott",
                agent_id="agt-michael",
                department="Manager",
                status="DONE",
                tool="turn_stop",
                event="Stop",
            )

        else:
            target_agent = None
            target_room = None
            if event_name == "PostToolUse" and tool_call_id and tool_call_id in ACTIVE_TOOL_CALLS:
                mapped_id = ACTIVE_TOOL_CALLS.pop(tool_call_id)
                target_agent, target_room = find_agent_with_room(data, mapped_id)

            # Priority 1: Explicit [Character: <Name>] tag or `character` field in payload
            tagged_name, cleaned_task = extract_character_tag_from_payload(payload)
            if target_agent is None and tagged_name:
                target_agent, target_room = find_agent_by_name(data, tagged_name)
                if target_agent is not None and cleaned_task:
                    task_text = cleaned_task

            if target_agent is None and agent_id:
                target_agent, target_room = find_agent_with_room(data, agent_id)

            # Priority 2: Fallback to .agents/dispatch.json
            if target_agent is None:
                target_agent, target_room = resolve_agent_from_dispatch_file(data, department)

            # Priority 3: Department fallback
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

            if target_agent is not None:
                if task_text:
                    target_agent["task"] = task_text
                if tool_name:
                    target_agent["last_tool"] = tool_name
                target_agent["last_event_at"] = now

                if event_name == "PreToolUse" or (event_name != "PostToolUse" and raw_status == "WORKING"):
                    mark_agent_working_hook(target_agent, now_mono, tool_call_id)
                    if tool_call_id:
                        ACTIVE_TOOL_CALLS[tool_call_id] = target_agent["id"]
                    logged_status = "WORKING"
                elif event_name == "PostToolUse" or raw_status == "DONE":
                    mark_agent_finished_hook(target_agent, now_mono, tool_call_id)
                    logged_status = "DONE"
                else:
                    target_agent["status"] = raw_status if raw_status in VALID_STATUSES else "IDLE"
                    logged_status = target_agent["status"]

                affected_agents.append(dict(target_agent))

                if michael and target_agent.get("id") != "agt-michael":
                    if logged_status == "WORKING":
                        mark_agent_working_hook(michael, now_mono, tool_call_id)
                    elif logged_status == "DONE":
                        mark_agent_finished_hook(michael, now_mono, tool_call_id)
                    if task_text:
                        michael["task"] = f"Live: {task_text}"

                full_name = target_agent.get("name", "Agent")
                first_name = full_name.split()[0]
                dept_name = target_room.get("name", "") if target_room else ""
                default_action = (
                    "shock"
                    if target_agent.get("id") == "agt-toby"
                    else ("celebrate" if logged_status == "DONE" else "typing")
                )
                default_quote = (
                    f"{first_name}: {task_text}"
                    if task_text
                    else f"{first_name} is now {logged_status} ({tool_name or event_name})"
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
                    status=logged_status,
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
    server_version = "TheOfficeFloor/2.1"

    def log_message(self, format: str, *args) -> None:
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
    with DATA_LOCK:
        settle_startup_statuses_locked()

    ticker = threading.Thread(target=lifecycle_worker_loop, daemon=True)
    ticker.start()

    server = ReusableThreadingHTTPServer((HOST, PORT), StudioFloorHandler)
    print(f"The Office server listening at http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down The Office server...", flush=True)
    finally:
        STOP_EVENT.set()
        server.server_close()


if __name__ == "__main__":
    main()
