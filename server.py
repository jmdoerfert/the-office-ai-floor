#!/usr/bin/env python3
"""The Office — Local HTTP server using only Python's standard library."""

import ctypes
import ctypes.wintypes
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import random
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
MICHAEL_DONE_HOLD_SECONDS = float(os.environ.get("THE_OFFICE_MICHAEL_DONE_SEC", "15.0"))
PC_WORK_ACTIVE_SECONDS = float(os.environ.get("THE_OFFICE_PC_ACTIVE_SEC", "30.0"))
PC_IDLE_SOLITAIRE_SECONDS = float(os.environ.get("THE_OFFICE_PC_IDLE_SEC", "45.0"))
PC_POLL_INTERVAL_SECONDS = float(os.environ.get("THE_OFFICE_PC_POLL_SEC", "2.0"))
HOOK_DEDUPE_WINDOW_SECONDS = 1.5

DATA_LOCK = threading.Lock()
ACTIVE_TOOL_CALLS: dict[str, str] = {}
DEPT_ROTATION: dict[str, int] = {}
LIFECYCLE_STATE: dict[str, dict] = {}
RECENT_HOOK_KEYS: dict[tuple, float] = {}
PC_WATCHER_STATE: dict[str, object] = {
    "was_working": False,
    "last_app": "",
    "last_hook_mono": 0.0,
    "last_solitaire_quote_mono": 0.0,
    "manual_override_until": 0.0,
}
STOP_EVENT = threading.Event()

PASSIVE_MEDIA_KEYWORDS = (
    "youtube",
    "netflix",
    "twitch",
    "vlc",
    "spotify",
    "prime video",
    "disney+",
    "hulu",
    "plex",
    "media player",
    "movies & tv",
    "crunchyroll",
    "tiktok",
)

MICHAEL_SOLITAIRE_QUOTES = [
    "I am NOT procrastinating. Solitaire is a strategic paper-stacking simulation.",
    "Red seven on black eight... Boom. Corporate could never handle this level of multitasking.",
    "If Jan walks in, everybody yell 'CONFERENCE ROOM!' while I Alt-Tab out of Solitaire.",
    "Almost won Solitaire! Waiting for those bouncing victory cards—best feeling in management.",
    "Look busy? I AM busy! Do you know how hard it is to find the Ace of Spades?!",
    "Why is the Jack of Hearts ALWAYS buried at the bottom?! This is Toby's fault somehow.",
    "I call this 'executive recharge time.' Also known as Klondike Solitaire.",
    "Working hard or hardly working? Trick question. I'm winning Solitaire.",
    "Solitaire is basically a metaphor for sales: flip cards until something sticks. That's what she said.",
    "I'm one King away from winning Solitaire—do NOT interrupt my flow, Dwight!",
]

MICHAEL_WORK_APP_QUOTES = [
    "Typing memos at lightning boss speed—nobody manages like Michael Gary Scott!",
    "In the zone! Sometimes I'll start a sentence and I don't even know where it's going.",
    "Look at me go—basically the Steve Jobs of Scranton paper!",
    "My mind is going a mile an hour right now!",
    "I'm an early bird and a night owl. So I'm wise, and I have worms—and I'm getting work done!",
]

MICHAEL_BURST_DONE_QUOTES = [
    "Well, well, well... how the turntables! Work burst complete!",
    "Boom! Roasted—I mean, DONE! Time to admire my Dundie trophy.",
    "Wrapped that up clean! I think I've earned a quick round of Solitaire.",
    "And scene! Threat Level Midnight couldn't have wrapped cleaner than that!",
]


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
    "agt-oscar": ("prideflag", "Mini Pride flag"),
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
                            "deskProp": "prideflag",
                            "deskItem": "Mini Pride flag",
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
                cooldown = MICHAEL_DONE_HOLD_SECONDS if aid == "agt-michael" else DONE_TO_IDLE_SECONDS
                if done_since is not None and (now_mono - done_since) >= cooldown:
                    ag["status"] = "IDLE"
                    st["done_since"] = None
                    if aid == "agt-michael":
                        ag["task"] = "Playing Windows Solitaire"
                        data["boss_state"] = {
                            "action": "solitaire",
                            "quote": random.choice(MICHAEL_SOLITAIRE_QUOTES),
                            "event_label": "Playing Solitaire",
                            "updated_at": utc_now_iso(),
                        }
                    changed = True

    if changed:
        bump_revision(data)
        save_data_locked(data)
    return changed


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.wintypes.UINT),
        ("dwTime", ctypes.wintypes.DWORD),
    ]


_WIN_API_READY = False
_USER32 = None
_KERNEL32 = None

if os.name == "nt":
    try:
        _USER32 = ctypes.windll.user32
        _KERNEL32 = ctypes.windll.kernel32
        _USER32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
        _USER32.GetLastInputInfo.restype = ctypes.wintypes.BOOL
        _KERNEL32.GetTickCount.argtypes = []
        _KERNEL32.GetTickCount.restype = ctypes.wintypes.DWORD
        _USER32.GetForegroundWindow.argtypes = []
        _USER32.GetForegroundWindow.restype = ctypes.wintypes.HWND
        _USER32.GetWindowTextLengthW.argtypes = [ctypes.wintypes.HWND]
        _USER32.GetWindowTextLengthW.restype = ctypes.c_int
        _USER32.GetWindowTextW.argtypes = [
            ctypes.wintypes.HWND,
            ctypes.wintypes.LPWSTR,
            ctypes.c_int,
        ]
        _USER32.GetWindowTextW.restype = ctypes.c_int
        _WIN_API_READY = True
    except Exception:
        _WIN_API_READY = False


def read_windows_activity() -> tuple[float | None, str]:
    """Return (idle_seconds, foreground_window_title) using stdlib ctypes on Windows."""
    if not _WIN_API_READY or _USER32 is None or _KERNEL32 is None:
        return None, ""
    try:
        lii = _LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        idle_sec = None
        if _USER32.GetLastInputInfo(ctypes.byref(lii)):
            now_tick = _KERNEL32.GetTickCount()
            elapsed_ms = (now_tick - lii.dwTime) & 0xFFFFFFFF
            idle_sec = elapsed_ms / 1000.0

        title = ""
        hwnd = _USER32.GetForegroundWindow()
        if hwnd:
            length = _USER32.GetWindowTextLengthW(hwnd)
            if 0 < length < 512:
                buf = ctypes.create_unicode_buffer(length + 1)
                _USER32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
        return idle_sec, title
    except Exception:
        return None, ""


def classify_window_title(title: str) -> tuple[bool, str]:
    """Return (is_passive_media, friendly_app_label) without logging private titles."""
    t = (title or "").lower()
    if any(k in t for k in PASSIVE_MEDIA_KEYWORDS):
        return True, "Videos / Media"
    if "antigravity" in t:
        return False, "Antigravity"
    if "visual studio code" in t or t.endswith("- code"):
        return False, "VS Code"
    if any(k in t for k in ("powershell", "terminal", "command prompt", "cmd.exe", "git bash")):
        return False, "Terminal"
    if any(k in t for k in ("chrome", "edge", "firefox", "brave", "opera", "the office")):
        return False, "Browser"
    if any(k in t for k in ("cursor", "pycharm", "sublime", "notepad", "intellij", "webstorm")):
        return False, "Editor"
    return False, "PC Desktop"


def apply_windows_activity_locked(data: dict, idle_sec: float, window_title: str, now_mono: float) -> bool:
    """Update Michael Scott based on real Windows idle time and active foreground app."""
    michael, _ = find_agent_with_room(data, "agt-michael")
    if michael is None:
        return False

    st = get_lifecycle_entry("agt-michael")
    override_until = float(PC_WATCHER_STATE.get("manual_override_until") or 0.0)
    if st.get("manual_override") and now_mono < override_until:
        return False
    if st.get("manual_override") and now_mono >= override_until:
        st["manual_override"] = False

    # Do not override Michael while an Antigravity hook is actively running or holding its 4s window
    last_hook = float(PC_WATCHER_STATE.get("last_hook_mono") or 0.0)
    if st.get("active_calls") or st.get("pending_done") or (now_mono - last_hook) < 5.0:
        return False

    is_media, app_label = classify_window_title(window_title)
    now_iso = utc_now_iso()
    cur_status = michael.get("status", "IDLE")
    changed = False

    # 1. Inactive 45+ seconds OR passively watching videos/media (>= 8s without input) -> IDLE (Playing Solitaire)
    if idle_sec >= PC_IDLE_SOLITAIRE_SECONDS or (is_media and idle_sec >= 8.0):
        PC_WATCHER_STATE["was_working"] = False
        solitaire_task = (
            "Playing Solitaire (watching videos)" if is_media else "Playing Windows Solitaire"
        )
        if cur_status != "IDLE" or michael.get("task") != solitaire_task:
            michael["status"] = "IDLE"
            michael["task"] = solitaire_task
            st["done_since"] = None
            st["working_since"] = None
            PC_WATCHER_STATE["last_solitaire_quote_mono"] = now_mono
            data["boss_state"] = {
                "action": "solitaire",
                "quote": random.choice(MICHAEL_SOLITAIRE_QUOTES),
                "event_label": "Playing Solitaire",
                "updated_at": now_iso,
            }
            changed = True
        else:
            # Periodically rotate funny Solitaire lines while Michael procrastinates
            last_q = float(PC_WATCHER_STATE.get("last_solitaire_quote_mono") or 0.0)
            if (now_mono - last_q) >= 24.0:
                PC_WATCHER_STATE["last_solitaire_quote_mono"] = now_mono
                data["boss_state"] = {
                    "action": "solitaire",
                    "quote": random.choice(MICHAEL_SOLITAIRE_QUOTES),
                    "event_label": "Playing Solitaire",
                    "updated_at": now_iso,
                }
                changed = True

    # 2. Work burst just ended (30s..45s idle after active work) -> DONE (~15s before Solitaire)
    elif idle_sec >= PC_WORK_ACTIVE_SECONDS:
        if cur_status == "WORKING" and PC_WATCHER_STATE.get("was_working"):
            michael["status"] = "DONE"
            michael["task"] = "Finished work burst"
            st["working_since"] = None
            st["done_since"] = now_mono
            PC_WATCHER_STATE["was_working"] = False
            data["boss_state"] = {
                "action": "celebrate",
                "quote": random.choice(MICHAEL_BURST_DONE_QUOTES),
                "event_label": "Work burst done",
                "updated_at": now_iso,
            }
            changed = True

    # 3. Active keyboard/mouse input within last 30s in work app -> WORKING
    elif not is_media:
        # If Michael is briefly celebrating a Stop/burst DONE, let it show unless fresh input (<4s) arrives
        if cur_status == "DONE" and idle_sec >= 4.0:
            return False
        work_task = f"Active in {app_label}"
        PC_WATCHER_STATE["was_working"] = True
        if cur_status != "WORKING" or michael.get("task") != work_task:
            michael["status"] = "WORKING"
            michael["task"] = work_task
            st["done_since"] = None
            st["working_since"] = now_mono
            prev_app = str(PC_WATCHER_STATE.get("last_app") or "")
            PC_WATCHER_STATE["last_app"] = app_label
            if cur_status != "WORKING" or prev_app != app_label:
                data["boss_state"] = {
                    "action": "typing",
                    "quote": random.choice(MICHAEL_WORK_APP_QUOTES),
                    "event_label": f"Working · {app_label}",
                    "updated_at": now_iso,
                }
            changed = True

    if changed:
        data["pc_activity"] = {
            "idle_seconds": round(idle_sec, 1),
            "app": app_label,
            "mode": "solitaire" if michael.get("status") == "IDLE" else michael.get("status", "IDLE").lower(),
        }
        bump_revision(data)
        save_data_locked(data)
    return changed


def windows_activity_watcher_loop() -> None:
    """Poll Windows system idle time and active foreground app every 2 seconds."""
    if not _WIN_API_READY:
        return
    while not STOP_EVENT.wait(PC_POLL_INTERVAL_SECONDS):
        try:
            idle_sec, title = read_windows_activity()
            if idle_sec is None:
                continue
            with DATA_LOCK:
                if DATA_FILE.exists():
                    data = load_data_locked()
                    apply_windows_activity_locked(data, idle_sec, title, time.monotonic())
        except Exception:
            pass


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
        if agent_id == "agt-michael":
            PC_WATCHER_STATE["manual_override_until"] = time.monotonic() + 30.0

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

        # Deduplicate duplicate hook events (e.g., if both global and local hooks fire)
        for k in list(RECENT_HOOK_KEYS.keys()):
            if (now_mono - RECENT_HOOK_KEYS[k]) > 5.0:
                RECENT_HOOK_KEYS.pop(k, None)
        dedupe_key = (
            (event_name, tool_call_id, tool_name, agent_id, task_text)
            if event_name in ("PreToolUse", "PostToolUse")
            else (event_name, task_text)
        )
        last_seen = RECENT_HOOK_KEYS.get(dedupe_key)
        if last_seen is not None and (now_mono - last_seen) < HOOK_DEDUPE_WINDOW_SECONDS:
            return {
                "ok": True,
                "deduplicated": True,
                "event": event_name,
                "revision": data.get("revision", 0),
                "updated_at": data.get("updated_at", now),
                "agents": [],
            }
        RECENT_HOOK_KEYS[dedupe_key] = now_mono
        PC_WATCHER_STATE["last_hook_mono"] = now_mono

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

    if _WIN_API_READY:
        watcher = threading.Thread(target=windows_activity_watcher_loop, daemon=True)
        watcher.start()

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
