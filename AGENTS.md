# The Office — Scranton Character = Sub-Agent System

This workspace maps every active character on **The Office** (Dunder Mifflin Scranton) live floor to a specialized AI worker/sub-agent.

---

## 1. Scranton Worker Roster & Specializations

- **Sales (`room-01`) — Backend & Python** (`server.py`, APIs, data logic, persistence):
  - **Jim Halpert** (`agt-jim`)
  - **Dwight Schrute** (`agt-dwight`)
  - **Pam Beesly** (`agt-pam`)
  - **Ryan Howard** (`agt-ryan`)
- **QA (`room-02`) — Testing, Terminal Commands, Verification & Bug Hunting**:
  - **Andy Bernard** (`agt-andy`)
  - **Gabe Lewis** (`agt-gabe`)
  - **Phyllis Vance** (`agt-phyllis`)
  - **Stanley Hudson** (`agt-stanley`)
- **Pixel Art & Synth (`room-03`) — Frontend, HTML/CSS/JS, Canvas Pixel Art & UI**:
  - **Angela Martin** (`agt-angela`)
  - **Kevin Malone** (`agt-kevin`)
  - **Oscar Martinez** (`agt-oscar`)
  - **Toby Flenderson** (`agt-toby`)
- **Build & Release (`room-04`) — Planning, Git, Docs, Hooks & Automation**:
  - **Creed Bratton** (`agt-creed`)
  - **Meredith Palmer** (`agt-meredith`)
  - **Darryl Philbin** (`agt-darryl`)
  - **Kelly Kapoor** (`agt-kelly`)
- **Manager (`room-manager`) — Coordinator**:
  - **Michael Scott** (`agt-michael`) — Represents the user / lead orchestrator.
- **Decorative Reception (NEVER ASSIGN TASKS)**:
  - **Erin Hannon** is decorative Reception only. **Never** assign tasks, hooks, or sub-agents to Erin.

---

## 2. Natural-Language Sub-Agent Rule

Whenever the user's prompt names specific Scranton characters (for example: *"Have Angela, Jim, Stanley, and Andy..."* or *"Put Dwight and Kevin on this"*):

1. Treat **each named character** as a parallel sub-agent (`invoke_subagent`) automatically—even if the user never says the word `"sub-agent"`.
2. Match each character's sub-agent role and task slice to their department specialization whenever possible.
3. Never spawn a sub-agent for Erin Hannon.

---

## 3. Mandatory Tagging & `.agents/dispatch.json`

Whenever characters, departments, or a worker count are requested:

1. **First step of the turn — write `.agents/dispatch.json`**:
   Write `.agents/dispatch.json` at the workspace root with the assigned characters, departments, and/or worker count so live hooks route accurately:
   ```json
   {
     "characters": ["Angela", "Jim", "Stanley", "Andy"],
     "departments": ["Pixel Art & Synth", "Sales", "QA"],
     "worker_count": 4
   }
   ```
   *(This file is automatically cleared on `Stop`.)*

2. **Prefix every character sub-agent with `[Character: <FirstName>]`**:
   Always start each sub-agent's `Prompt` (and optionally include the name in `Role`) with `[Character: <FirstName>]` so `antigravity_hook.py` and `server.py` immediately light up that exact character on the Scranton floor:
   - Example `Role`: `"Angela - Canvas Auditor"`
   - Example `Prompt`: `"[Character: Angela] Audit canvas alignment in index.html and report any overlapping labels."`

---

## 4. Department-Only or Worker-Count Requests

- **Department-only requests** (e.g., *"Sales only"*, *"Have QA verify this"*):
  - Pick characters exclusively from the requested department(s), write `.agents/dispatch.json` with `"departments"` and `"characters"`, and spawn/tag sub-agents with `[Character: <FirstName>]`.
- **Worker-count requests** (e.g., *"put 4 workers on this"*, *"assign 3 people to debug this"*):
  - Pick that exact number of characters from the relevant department(s) or balanced across the office (excluding Erin), write `.agents/dispatch.json` with `"worker_count"` and `"characters"`, and spawn/tag each worker with `[Character: <FirstName>]`.
- **Default (no characters, department, or count specified)**:
  - Do not write `.agents/dispatch.json`; let `antigravity_hook.py` perform normal automatic tool-to-department routing.
