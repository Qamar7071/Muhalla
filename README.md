# Mohalla

A simulated town of 20 LLM agents with jobs, rent, shops, and neighbours who can help, lend to, cheat, or hurt each other. We study how agents decide to give aid after a disaster.
Course project for AIDC4023 Agentic AI, Shifa Tameer-e-Millat University.

**The one rule: the world is code, the agents are LLMs.**
An agent can only ask for an action. Only the world engine can make it real. If it is not in the ledger, it did not happen.

Full design: see the Mohalla Design Document (the team Claude Project / shared folder).

---

## 1. Setup (do this once)

Windows PowerShell:

```powershell
git clone https://github.com/MuhammadAbdulrehman-bit/Mohalla.git
cd Mohalla
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell blocks the activate script, run this once, then try again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

Then create your own keys file:

```powershell
copy .env.example .env
```

Put your own keys in `.env`. **Never commit `.env`.** It is already in `.gitignore`.

Python version used so far: 3.10.4 (also tested on 3.13). Tell the team if you use a different one.

Check that everything works:

```powershell
python -m pytest -q
```

You should see all tests pass.

---

## 2. Who owns what

| Folder | What lives there | Owner |
|---|---|---|
| `world/` | engine, ledger, rules, economy numbers, events, tests | Muhammad Abdul Rehman |
| `api/` | read-only API for the dashboard | Muhammad Abdul Rehman |
| `agents/` | personas, prompts, agent loop, memory | Arsal |
| `mcp_server/` | tools exposed through MCP | Arsal |
| `orchestrator/` | world graph, API key pool | Arsal |
| `experiments/` | conditions, replays, metrics runs | Arsal |
| `frontend/` | React + Vite dashboard | Abdul Wahab |
| `scenarios/` | starting states and scheduled events (JSON) | Muhammad Abdul Rehman |
| `scripts/` | command-line runs, OpenAPI and fixture export | shared |
| `contracts/` | shared data shapes | **all three** |
| `logs/` | run logs (not pushed) | shared |

**Only edit your own folders.** If you need something from another folder, ask the owner.

---

## 3. How the parts connect

```
Dashboard (frontend/)  <--reads--  Read-only API (api/)  <--reads--  World engine (world/)
                                                                          ^
LLM (Groq) <--> Agent loop (agents/, orchestrator/) --> MCP tools (mcp_server/) --calls--+
```

- Agents see the world only through an **Observation** (a small summary of what they can see today).
- Agents change the world only through tools that return a **ToolResult** (success or an error code).
- The dashboard reads the world only through the **API**. It never touches the engine.

All three shapes live in `contracts/schemas.py`.

---

## 4. Team rules (so we do not clash)

1. **Money is always whole cents** (`$12` is stored as `1200`). Only the dashboard turns cents into dollars for display.
2. **`contracts/` changes need all three people to agree.** Use a pull request and wait for both teammates to approve.
3. **Numbers live in one place:** `world/config/economy.py`. Do not put numbers in the engine code. Anything marked `PLACEHOLDER` is a first guess and may change.
4. **Run the tests before every push:** `python -m pytest -q`. If a test fails, do not push.
5. **Pull before you push:** `git pull`.
6. **Never commit** `.env`, `.venv`, or database files.
7. **Only the engine writes to the database.** Agents and the API only read.
8. **Tell the team before you rename or delete** a shared name (a field, an error code, a tool).

---

## 5. Day in the life of the simulation

1. Engine does automatic things (wages, rent, illness, scheduled events).
2. All agents decide at once, using tools.
3. Engine applies the actions in a saved random order.
4. Engine resolves theft, violence, arrests, deaths.
5. Day log is written. The next day starts.

One tick equals one simulated day. Payday is day 7 of each week.

---

## 6. Where to look when something is wrong

| Problem | Look in | Owner |
|---|---|---|
| Money is wrong, balances do not match | `world/` (ledger, engine) | Muhammad Abdul Rehman |
| An action was rejected | the `error_code` in the ToolResult | Muhammad Abdul Rehman |
| Wages, rent, or prices feel unfair | `world/config/economy.py` | Muhammad Abdul Rehman |
| Dashboard shows wrong or old data | `api/`, then `frontend/` | Muhammad Abdul Rehman, then Abdul Wahab |
| An agent acts strangely or repeats itself | `agents/` | Arsal |
| Rate limit or key errors | `orchestrator/` | Arsal |
| A tool is missing or has wrong inputs | `mcp_server/`, then `contracts/` | Arsal, then all three |
| A data shape does not match between parts | `contracts/` | all three |

---

## 7. Run it

Backend (from the repo root, with the venv active):

```powershell
uvicorn api.main:app --reload --port 8000
```

Dashboard (second terminal):

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The Vite dev server forwards `/api` to port 8000.

| Setting | Where | Values |
|---|---|---|
| How agents decide | `MOHALLA_AGENT_MODE` env var, or the reset menu in the dashboard | `rules` (default, no key), `random`, `llm` (Groq keys from `.env`) |
| Start from a scenario | `MOHALLA_SCENARIO` env var, or the reset menu | file name in `scenarios/` |
| Dashboard without a backend | `frontend/.env`: `VITE_USE_FIXTURES=true` | fixtures from `npm run gen:fixtures` |

Command line runs (checkpoints A and B):

```powershell
python scripts/run_sim.py --days 7 --mode rules
python scripts/run_sim.py --days 3 --mode llm --scenario scenarios/earthquake_day3.json --log logs/run.jsonl
```

Dry run of the whole LLM pipeline without a key (built-in fake model):

```powershell
python scripts/run_sim.py --days 3 --mode llm --fake-llm
```

LLM runs write `logs/<name>_calls.csv` (one row per agent decision: action, tools used, tokens, seconds, key)
and `logs/<name>_days.csv` (calls, tokens and seconds per day) for checkpoint B.

### Agents (Arsal's part)

| Piece | File |
|---|---|
| 20 personas: profile (backstory, values, money, neighbours, under stress, voice), traits (generosity, honesty, risk), selfish / generous variants | `agents/personas.py` |
| Prompts: identity, rules, tools of the day, ONLY the actions offered today | `agents/prompts.py` |
| Which actions and tools each agent gets (role, violence gate, police wake-up, engine permission) | `agents/catalog.py` |
| Look-up tools: prices, help board, neighbour, reputation, verify_request, safe_gift_amount, recall_memory, shop / tenants / incidents | `agents/tools.py` |
| Help-request flow: verify the claim, check reputation, safe amount, give / lend / refuse | `agents/help_flow.py` |
| Memory with recall and reflection, reputation (trust) ledger | `agents/memory.py` |
| Agent subgraph (LangGraph): perceive, llm, tools (3 rounds), validate (+1 repair), commit, reflect | `orchestrator/agent_subgraph.py` |
| World graph (LangGraph): begin_day, observe, agents in parallel with `Send`, commit, reflect | `orchestrator/world_graph.py` |
| Key pool: most headroom across 4 keys, per-minute and daily limits, backoff, token budget | `orchestrator/key_pool.py` |
| MCP server with role- and state-based tool lists (`python -m mcp_server.server`) | `mcp_server/server.py` |
| Baselines, experiment conditions, runner, action entropy | `experiments/runner.py`, `experiments/metrics.py` |
| Fake model for the 20-agent tests and dry runs | `agents/fake_llm.py` |

Modes: `rules`, `random`, `llm`, `llm_no_tools`, `llm_no_reputation`. Persona variant: `MOHALLA_PERSONA_VARIANT=selfish|generous`.
Limits (placeholders until measured): `MOHALLA_CALLS_PER_KEY_PER_MINUTE`, `MOHALLA_TOKENS_PER_KEY_PER_MINUTE`,
`MOHALLA_CALLS_PER_KEY_PER_DAY`, `MOHALLA_TOKENS_PER_KEY_PER_DAY`, `MOHALLA_DAILY_TOKEN_BUDGET`, `MOHALLA_LLM_TIMEOUT`,
`MOHALLA_MAX_OUTPUT_TOKENS`, `MOHALLA_TEMPERATURE`.

Experiments:

```powershell
python -m experiments.runner --conditions rules llm_no_tools llm_no_reputation llm --reps 3 --days 10 --scenario scenarios/earthquake_day3.json
```

After any API change: `cd frontend; npm run gen:types` (regenerates `src/api/schema.d.ts` from FastAPI).

### API

| Method | Path | What |
|---|---|---|
| GET | `/health`, `/run` | liveness, run info (day, mode, seed, scenarios) |
| GET | `/state` | TownSnapshot: all agents, prices, money check |
| GET | `/agents/{id}` | one agent with history, decisions and events |
| GET | `/ledger?day=`, `/events?day=&kind=`, `/requests`, `/metrics`, `/history`, `/town` | read-only data |
| GET | `/stream` | server-sent events: every WorldEvent live (tool calls included) |
| POST | `/day/next`, `/run/play`, `/run/pause`, `/run/reset` | day controls |
| POST | `/events/inject` | `{"kind": "earthquake" \| "job_loss" \| "outbreak", "severity": 1-3}` |

---

## 8. Status

- [x] Repo base, folders, `.gitignore`, `.env.example`
- [x] `world/config/economy.py` (all numbers, with tests)
- [x] `contracts/schemas.py` (DRAFT; `not_implemented` error code proposed, see `contracts/CHANGELOG.md`)
- [x] Ledger (SQLite) with audit and money check
- [x] Engine v0: day tick, payday, rent, hunger, buy / eat / give / post_request / skip, observations, seed replay
- [x] v1 events: earthquake, layoffs (lockout + return roll), outbreak, illness + medicine, exits and ending label
- [x] API (FastAPI) with live event stream
- [x] Agents: prompts with action format, look-up tools, key pool, skip-turn rule, routine fallback
- [x] Dashboard: isometric town map, live feed, residents, ledger, market, analytics, events, ending screen
- [x] Agents: full personas, LangGraph agent subgraph and world graph (Send), memory + reflection, reputation,
      help-request flow, role / state tool lists, MCP server, key pool with limits and token budget, baselines,
      experiment runner, 20-agent tests (fake model)
- [ ] Engine side still to come: lend / repay, repair, theft, police, property market (v1-v2). The agent tools
      for these appear by themselves once the engine offers the actions.
- [ ] First 3-day run with all 20 agents on the real Groq model (checkpoint B): needs a machine that reaches api.groq.com

The task tracker with the current status of every row is in `docs/Mohalla_Team_Task_Tracker.docx`.
