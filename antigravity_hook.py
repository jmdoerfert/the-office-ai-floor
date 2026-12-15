#!/usr/bin/env python3
"""Antigravity lifecycle hook bridge for The Office live dashboard.

Reads Antigravity hook JSON from stdin, resolves the target Scranton character via:
  1. Explicit [Character: <Name>] tags in tool arguments / prompts / descriptions
  2. Workspace .agents/dispatch.json fallback (characters, departments, worker_count)
  3. Normal automatic tool-to-department mapping
and POSTs the event to http://127.0.0.1:8000/api/hook-event with a short timeout.
Always fails silently and exits 0 so Antigravity is never blocked if the server is off.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import random
import re
import sys
import urllib.request

HOOK_URL = os.environ.get("THE_OFFICE_HOOK_URL", "http://127.0.0.1:8000/api/hook-event")
HTTP_TIMEOUT_SECONDS = 0.6

CHARACTER_TAG_RE = re.compile(r"\[\s*character\s*:\s*([A-Za-z][A-Za-z\s.-]{0,28}?)\s*\]", re.IGNORECASE)

# Active Scranton worker roster (Erin Hannon is decorative Reception only and intentionally excluded)
CHARACTER_ROSTER: list[tuple[str, str, str, str]] = [
    ("agt-michael", "Michael", "Michael Scott", "room-manager"),
    ("agt-jim", "Jim", "Jim Halpert", "room-01"),
    ("agt-dwight", "Dwight", "Dwight Schrute", "room-01"),
    ("agt-pam", "Pam", "Pam Beesly", "room-01"),
    ("agt-ryan", "Ryan", "Ryan Howard", "room-01"),
    ("agt-andy", "Andy", "Andy Bernard", "room-02"),
    ("agt-gabe", "Gabe", "Gabe Lewis", "room-02"),
    ("agt-phyllis", "Phyllis", "Phyllis Vance", "room-02"),
    ("agt-stanley", "Stanley", "Stanley Hudson", "room-02"),
    ("agt-angela", "Angela", "Angela Martin", "room-03"),
    ("agt-kevin", "Kevin", "Kevin Malone", "room-03"),
    ("agt-oscar", "Oscar", "Oscar Martinez", "room-03"),
    ("agt-toby", "Toby", "Toby Flenderson", "room-03"),
    ("agt-creed", "Creed", "Creed Bratton", "room-04"),
    ("agt-meredith", "Meredith", "Meredith Palmer", "room-04"),
    ("agt-darryl", "Darryl", "Darryl Philbin", "room-04"),
    ("agt-kelly", "Kelly", "Kelly Kapoor", "room-04"),
]

NAME_TO_CHAR: dict[str, tuple[str, str, str, str]] = {}
AGENT_ID_TO_CHAR: dict[str, tuple[str, str, str, str]] = {}
DEPT_TO_CHARS: dict[str, list[tuple[str, str, str, str]]] = {}

for _entry in CHARACTER_ROSTER:
    _aid, _first, _full, _dept = _entry
    AGENT_ID_TO_CHAR[_aid] = _entry
    NAME_TO_CHAR[_first.lower()] = _entry
    NAME_TO_CHAR[_full.lower()] = _entry
    NAME_TO_CHAR[_aid.lower()] = _entry
    DEPT_TO_CHARS.setdefault(_dept, []).append(_entry)

DEPT_ALIASES: dict[str, str] = {
    "room-01": "room-01",
    "01": "room-01",
    "sales": "room-01",
    "backend": "room-01",
    "room-02": "room-02",
    "02": "room-02",
    "qa": "room-02",
    "quality assurance": "room-02",
    "testing": "room-02",
    "room-03": "room-03",
    "03": "room-03",
    "pixel art": "room-03",
    "pixel art & synth": "room-03",
    "pixel art and synth": "room-03",
    "frontend": "room-03",
    "ui": "room-03",
    "room-04": "room-04",
    "04": "room-04",
    "build": "room-04",
    "build & release": "room-04",
    "build and release": "room-04",
    "build & rel": "room-04",
    "ops": "room-04",
    "room-manager": "room-manager",
    "manager": "room-manager",
}

FRONTEND_EXTS = {
    ".html", ".htm", ".css", ".scss", ".less", ".js", ".jsx", ".ts", ".tsx", ".svg", ".vue", ".svelte"
}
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


def resolve_character_name(raw_name: str) -> tuple[str, str, str, str] | None:
    key = " ".join(str(raw_name or "").strip().lower().split())
    if not key or "erin" in key:
        return None
    if key in NAME_TO_CHAR:
        return NAME_TO_CHAR[key]
    first_token = key.split()[0]
    return NAME_TO_CHAR.get(first_token)


def resolve_department_name(raw_dept: str) -> str | None:
    key = " ".join(str(raw_dept or "").strip().lower().split())
    return DEPT_ALIASES.get(key)


def extract_tagged_character(args: dict) -> tuple[tuple[str, str, str, str] | None, str]:
    """Scan toolCall args for [Character: <Name>] and return (character_tuple, clean_task_hint)."""
    priority_keys = ("Prompt", "Role", "Description", "Message", "task", "focus", "toolSummary", "CommandLine")
    ordered_values: list[str] = []
    seen_keys: set[str] = set()

    for key in priority_keys:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            ordered_values.append(val)
            seen_keys.add(key)

    for key, val in args.items():
        if key not in seen_keys and isinstance(val, str) and val.strip():
            ordered_values.append(val)

    for text in ordered_values:
        match = CHARACTER_TAG_RE.search(text)
        if match:
            char = resolve_character_name(match.group(1))
            if char is not None:
                remainder = CHARACTER_TAG_RE.sub("", text, count=1).strip(" :-–—\n\t")
                first_line = remainder.splitlines()[0].strip() if remainder else ""
                return char, first_line

    return None, ""


def candidate_dispatch_paths(hook_data: dict) -> list[Path]:
    paths: list[Path] = []
    cwd = hook_data.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        paths.append(Path(cwd.strip()) / ".agents" / "dispatch.json")
    ws_paths = hook_data.get("workspacePaths")
    if isinstance(ws_paths, list):
        for ws in ws_paths:
            if isinstance(ws, str) and ws.strip():
                paths.append(Path(ws.strip()) / ".agents" / "dispatch.json")
    paths.append(Path(__file__).resolve().parent / ".agents" / "dispatch.json")

    deduped: list[Path] = []
    seen: set[str] = set()
    for p in paths:
        key = str(p).lower()
        if key not in seen:
            seen.add(key)
            deduped.append(p)
    return deduped


def load_dispatch_config(hook_data: dict) -> dict | None:
    for path in candidate_dispatch_paths(hook_data):
        try:
            if path.exists():
                raw = path.read_text(encoding="utf-8").strip()
                if not raw:
                    continue
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
        except Exception:
            continue
    return None


def clear_dispatch_files(hook_data: dict) -> None:
    for path in candidate_dispatch_paths(hook_data):
        try:
            if path.exists():
                path.unlink()
        except Exception:
            pass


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


MICHAEL_HOOK_QUOTES: dict[str, list[str]] = {
    "session_start": [
        "Sometimes I'll start a sentence and I don't even know where it's going. I just hope I find it along the way.",
        "Would I rather be feared or loved? Easy. Both. I want people to be afraid of how much they love me.",
        "I'm not superstitious, but I am a little stitious. Let's have a great day, Scranton!",
        "I'm an early bird and a night owl. So I'm wise, and I have worms. Let's get to work!",
        "It's Britney, b— I mean, it's Michael Scott! Ready to lead this family!",
        "I am Beyonce, always. Welcome back to Dunder Mifflin Scranton!",
        "I knew exactly what to do. But in a much more real sense, I had no idea what to do. Let's go!",
    ],
    "stop": [
        "Well, well, well... how the turntables! Everything is done!",
        "Boom! Roasted—I mean, DONE! Dundies for everybody tonight at Chili's!",
        "That's what she said! ...Wait, nobody tell Toby. Great job, team!",
        "I love inside jokes. I'd love to be a part of one someday. Anyway, we're all done!",
        "My mind is going a mile an hour—and we STILL finished on time!",
        "You miss 100% of the shots you don't take. — Wayne Gretzky — Michael Scott.",
        "And scene! Threat Level Midnight couldn't have ended cleaner than that!",
        "Fool me once, strike one. Fool me twice, strike three. Good thing we nailed it on the first try!",
    ],
    "agt-toby": [
        "NO! GOD! PLEASE NO! NO! NO! NOOOOOOO! Why is Toby touching anything?!",
        "Why are you the way that you are? Honestly, every time I try to do something fun, you make it not that way.",
        "Toby is in HR, which technically means he works for Corporate, so he's really not a part of our family.",
        "Who let the lemon-head into the room?! You are a waste of life and you should give up, Toby!",
        "I hate so much about the things that you choose to be, Toby.",
    ],
    "agt-dwight": [
        "Dwight, you ignorant—wait no, good hustle, Assistant TO the Regional Manager!",
        "Dwight's on it! Careful, he might start another 'simulated' fire drill.",
        "Look at Dwight go! Almost as intense as when he brought a live goose into the office.",
        "Fact: Dwight is working so hard he forgot to check his beet farm.",
    ],
    "agt-jim": [
        "Jimbo! Big Tuna! Stop smirking at the camera and sell some paper!",
        "Jim is on it! Hey Jim, remember when I burned my foot on my George Foreman grill? Good times.",
        "Look at Jim working—classic Halpert! Wait, is my stapler in Jell-O?!",
        "Big Tuna's making moves! Almost as smooth as Date Mike. Nice to meet me.",
    ],
    "agt-pam": [
        "Pam-a-lama-ding-dong! Best receptionist turned sales legend in Scranton!",
        "Pam's on it! Explain it to me like I'm five, Pam... okay, now explain it like I'm three.",
        "Go Pam! I would never say this to her face, but she's a wonderful person and a gifted artist.",
        "Beesly's got this! Grab me some milk and sugar when you're done, Pam!",
    ],
    "agt-ryan": [
        "Ryan! The hottest in the office! Just stay away from the toaster oven, Fire Guy!",
        "Look at my wunderkind go! Business school is finally paying off!",
        "Ryan's working! Still waiting on my WUPHF.com investment to go to the moon.",
        "Just as hot as Jan, but in a different way—go Ryan!",
    ],
    "agt-stanley": [
        "Whoa, Stanley is actually working! Did someone announce Pretzel Day?!",
        "Stanley's awake! I wake up every morning in a bed that's too small—wait, that's Stanley's line.",
        "Did I stutter?! Look at Stanley Hudson go!",
        "Stanley's powering through so he can get back to his crossword and his soft pretzel.",
    ],
    "agt-andy": [
        "Rit-dit-dit-do-doo! Nard Dog is on the case—just don't punch another hole in the wall!",
        "Andy went to Cornell—ever heard of it? Anyway, he's crushing QA right now!",
        "Look at Andy go! Almost as loud as his acapella solos in the break room.",
    ],
    "agt-gabe": [
        "Gabe's on it! Please, nobody ask him about his weird horror movie collection.",
        "Oh, get out, skeleton man! Just kidding, Gabe—great QA work!",
        "Shut up about the sun, Gabe! Keep auditing that browser!",
    ],
    "agt-phyllis": [
        "Phyllis is on it! Careful, don't make her call Bob Vance, Vance Refrigeration!",
        "Go Phyllis! Just please don't microwave popcorn in the break room—it smells like popcarn.",
        "Phyllis has got this handled! Smooth as a fresh ball of purple yarn.",
    ],
    "agt-angela": [
        "Angela's auditing pixels! Don't breathe near her desk or you'll violate Party Planning Committee bylaws.",
        "Angela's on it! Save Bandit—and save the CSS!",
        "Strictest accountant in Pennsylvania! Zero mercy for crooked pixels!",
    ],
    "agt-kevin": [
        "Why waste time say lot word when few word do trick? Go Kevin!",
        "Kevin's cooking! Whatever you do, buddy, DO NOT drop the chili pot on the carpet!",
        "A mistake plus Keleven gets you home by seven! You got this, Kevin!",
    ],
    "agt-oscar": [
        "Actually... Oscar is about to explain why he's smarter than all of us.",
        "Oscar's on it! Hey Oscar, explain what a surplus is like I'm five again!",
        "Look at Oscar go—our resident 'Actually...' genius!",
    ],
    "agt-creed": [
        "Creed's handling Quabity Assuance! Nobody ask what he actually does here.",
        "Creed's on it! If he asks about scuba diving or his third chair, just nod and smile.",
        "Mysterious Creed energy! That guy smells like sprouting mung beans, yet somehow it works.",
    ],
    "agt-meredith": [
        "Meredith's handling business! If this goes well, Outback Steakhouse gift cards for everyone!",
        "Go Meredith! Casual Friday starts whenever Meredith says it starts!",
        "Meredith's got this covered—and don't ask what's in the silver flask!",
    ],
    "agt-darryl": [
        "Dinkin flicka! Darryl's running things smooth as butter!",
        "Bippity boppity, give me the zoppity! Darryl's got this locked down!",
        "Look at Darryl go—fleece it out, my friend!",
    ],
    "agt-kelly": [
        "Kelly's typing 200 words a minute! Number one: how dare you doubt her?!",
        "Fashion show! Fashion show! Fashion show at lunch! Go Kelly!",
        "The Business B—uh, Release Comms Lead is totally crushing it!",
    ],
    "default": [
        "I am running away from my responsibilities. And it feels good. Glad my team's got this!",
        "Parkour!! Pure office athleticism right there!",
        "That's what she said! Wait—keep it professional, Michael. Great hustle, team!",
        "The worst thing about prison was the Dementors! Good thing this office is way better!",
    ],
}


def pick_michael_quote(key: str, task_text: str = "") -> str:
    pool = MICHAEL_HOOK_QUOTES.get(key) or MICHAEL_HOOK_QUOTES["default"]
    quote = random.choice(pool)
    if task_text and key not in ("session_start", "stop", "agt-toby") and random.random() < 0.35:
        return f"{quote} ({task_text})"
    return quote


def map_tool_to_character(tool_name: str, args: dict, event_name: str, error_text: str) -> tuple[str, str, str, str]:
    """Normal automatic tool-to-department mapping: returns (dept_id, agent_id, task, quote)."""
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

    focus = str(args.get("focus") or "").strip()
    task = short_text(focus if focus else f"{'Finished' if is_post else 'Running'} {t or 'tool'}")
    return "room-04", "agt-meredith", task, f"Meredith's handling release ops: {task}"


def resolve_from_dispatch(
    dispatch: dict,
    default_dept: str,
    default_agent_id: str,
    seed: str,
) -> tuple[str, str] | None:
    """Resolve (department_id, agent_id) from .agents/dispatch.json if active."""
    raw_chars = dispatch.get("characters")
    if isinstance(raw_chars, list) and raw_chars:
        resolved = []
        for item in raw_chars:
            ch = resolve_character_name(str(item))
            if ch is not None and ch[0] != "agt-michael":
                resolved.append(ch)
        if resolved:
            if any(ch[0] == default_agent_id for ch in resolved):
                return default_dept, default_agent_id
            same_dept = [ch for ch in resolved if ch[3] == default_dept]
            pool = same_dept if same_dept else resolved
            picked_id = stable_pick([ch[0] for ch in pool], seed)
            picked = AGENT_ID_TO_CHAR[picked_id]
            return picked[3], picked[0]

    raw_depts = dispatch.get("departments")
    if isinstance(raw_depts, list) and raw_depts:
        dept_ids = []
        for item in raw_depts:
            d = resolve_department_name(str(item))
            if d and d != "room-manager" and d not in dept_ids:
                dept_ids.append(d)
        if dept_ids:
            if default_dept in dept_ids:
                return default_dept, default_agent_id
            pool_chars = []
            for d in dept_ids:
                pool_chars.extend(DEPT_TO_CHARS.get(d, []))
            if pool_chars:
                picked_id = stable_pick([ch[0] for ch in pool_chars], seed)
                picked = AGENT_ID_TO_CHAR[picked_id]
                return picked[3], picked[0]

    raw_count = dispatch.get("worker_count")
    if isinstance(raw_count, int) and raw_count > 0:
        bullpen = [ch for ch in CHARACTER_ROSTER if ch[3] != "room-manager"]
        ordered = [ch for ch in bullpen if ch[3] == default_dept] + [
            ch for ch in bullpen if ch[3] != default_dept
        ]
        pool = ordered[: min(raw_count, len(ordered))]
        if pool:
            if any(ch[0] == default_agent_id for ch in pool):
                return default_dept, default_agent_id
            picked_id = stable_pick([ch[0] for ch in pool], seed)
            picked = AGENT_ID_TO_CHAR[picked_id]
            return picked[3], picked[0]

    return None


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
                    "michael_quote": pick_michael_quote("session_start"),
                    "source": "antigravity",
                }
            )
        elif event_name == "Stop":
            clear_dispatch_files(hook_data)
            reason = str(hook_data.get("terminationReason") or "NO_TOOL_CALL")
            post_event(
                {
                    "event": "Stop",
                    "status": "DONE",
                    "task": "Turn completed" if reason == "NO_TOOL_CALL" else short_text(f"Stopped ({reason})"),
                    "michael_action": "celebrate",
                    "michael_quote": pick_michael_quote("stop"),
                    "source": "antigravity",
                }
            )
        elif event_name in ("PreToolUse", "PostToolUse"):
            tool_call = hook_data.get("toolCall") if isinstance(hook_data.get("toolCall"), dict) else {}
            tool_name = str(tool_call.get("name") or hook_data.get("toolName") or "").strip()
            tool_call_id = str(tool_call.get("id") or "").strip()
            args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
            error_text = str(hook_data.get("error") or "").strip()

            # Baseline automatic tool-to-department mapping
            dept_id, agent_id, task_text, _ = map_tool_to_character(
                tool_name, args, event_name, error_text
            )
            status = "WORKING" if event_name == "PreToolUse" else "DONE"

            # Priority 1: Explicit [Character: <Name>] tag in tool args / prompt / description
            tagged_char, tagged_task = extract_tagged_character(args)
            if tagged_char is not None:
                agent_id, first_name, _full_name, dept_id = tagged_char
                if tagged_task:
                    task_text = short_text(tagged_task)
            else:
                # Priority 2: Fallback to .agents/dispatch.json if present
                dispatch = load_dispatch_config(hook_data)
                if dispatch:
                    seed = f"{tool_call_id}:{tool_name}:{task_text}"
                    dispatched = resolve_from_dispatch(dispatch, dept_id, agent_id, seed)
                    if dispatched is not None:
                        dept_id, agent_id = dispatched

            quote = pick_michael_quote(agent_id, task_text)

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
