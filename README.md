# The Office AI Floor

A 16-bit Dunder Mifflin Scranton dashboard that visualizes live AI coding agent hooks, parallel sub-agent workflows, and real-time Windows activity—built with zero-dependency Python and HTML5 Canvas.

![The Office AI Floor Preview](preview.png)

## Features

* **Live Agent Hook Visualizer:** Maps `SessionStart`, `PreToolUse`, `PostToolUse`, and `Stop` hook events to 16 Scranton desks across four departments (`01 SALES`, `02 QA`, `03 PIXEL ART`, `04 BUILD & REL`), cycling characters smoothly through `IDLE`, `WORKING`, and `DONE`.
* **Natural-Language Sub-Agent Dispatch (`AGENTS.md`):** Delegate tasks by character name or department in prompts (for example, *"Have Angela, Jim, Stanley, and Andy review the codebase"*) to spawn tagged parallel sub-agents (`[Character: Name]`) and light up the exact desks working on your turn.
* **Windows Activity Sync & Solitaire Mode:** Uses Python's built-in `ctypes` (`user32.dll`) to track system idle state and active foreground windows so Michael Scott types while you code, celebrates when turns finish, and plays Windows Solitaire on his monitor when you step away.
* **Interactive Reception TV & Custom Desk Props:** Includes Erin Hannon at Reception, a clickable `LOGS` TV displaying the last 150 timestamped events, live staff search/filtering, and signature 16-bit props on every desk (stapler in Jell-O, pot of chili, green teapot, soft pretzel, horror VHS, and more).
* **Responsive Canvas Reflow:** Uses `ResizeObserver` to switch seamlessly between a wide 2×2 bullpen layout and a compact vertical hallway designed to sit beside an IDE.
* **Zero External Dependencies:** Runs purely on Python's standard library (`http.server`, `json`, `ctypes`, `threading`) and vanilla HTML5 `<canvas>`.

## Scranton Roster & Roles

| Station / Department | Characters | Focus Area |
| :--- | :--- | :--- |
| **Manager** | Michael Scott | Session lifecycle (`SessionStart` / `Stop`) & live Windows activity |
| **Reception** | Erin Hannon | Decorative receptionist & interactive `LOGS` TV monitor |
| **01 SALES** | Jim, Dwight, Pam, Ryan | Backend logic, Python APIs, and data handling |
| **02 QA** | Andy, Gabe, Phyllis, Stanley | Verification, terminal commands, and bug hunting |
| **03 PIXEL ART** | Angela, Kevin, Oscar, Toby | Frontend UI, HTML/CSS/JS, and canvas rendering |
| **04 BUILD & REL** | Creed, Meredith, Darryl, Kelly | Planning, Git workflows, hooks, and documentation |

## Quick Start

1. **Clone the repository and start the local server:**
   ```bash
   git clone [https://github.com/jmdoerfert/the-office-ai-floor.git](https://github.com/jmdoerfert/the-office-ai-floor.git)
   cd the-office-ai-floor
   python server.py
   ```
2. **Open the dashboard:**
   Visit `http://127.0.0.1:8000` in your browser (or dock a narrow window alongside your IDE).
3. **Wire up global agent hooks:**
   Point your agent hook configuration (`~/.gemini/config/hooks.json`) to the absolute path of `antigravity_hook.py` for `SessionStart`, `PreToolUse`, `PostToolUse`, and `Stop` so the dashboard reacts across all your projects.

## Project Structure

* `server.py` — Lightweight HTTP server, REST API (`/api/agents`, `/api/hook`, `/api/dispatch`), status lifecycle manager, and Windows activity watcher.
* `index.html` — Single-file 16-bit HTML5 Canvas office renderer, responsive hallway/bullpen layout engine, and Reception log modal.
* `antigravity_hook.py` — Hook bridge that parses `[Character: Name]` tags, `.agents/dispatch.json` overrides, and tool events into live dashboard updates.
* `AGENTS.md` — Workspace orchestration rules mapping natural-language character and department names to parallel sub-agents.
* `agents.json` — Persistent character metadata, department assignments, and signature desk prop definitions.

## Attribution
This is an unofficial, non-commercial fan project built for educational and portfolio purposes. *The Office*, Dunder Mifflin, and all related character names and references are trademarks and copyrights of NBCUniversal.