"""
api/main.py - the dashboard's window into Mohalla (E13).

The dashboard is an observer: it reads everything, and the only things it may
ask for are "run the next day", play / pause, reset, and inject an event.
It never touches agents' decisions.

Run:  uvicorn api.main:app --reload --port 8000
"""
import asyncio
import json
import os
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from agents.personas import PERSONA_TRAITS
from contracts.schemas import MetricsSnapshot, TownSnapshot, WorldEvent
from orchestrator.day_runner import MODES, make_decider
from world.config import economy as e
from world.engine import EVENT_KINDS, World

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "scenarios"


# ---------------------------------------------------------------- API models
class HistoryPoint(BaseModel):
    day: int
    agent_id: int
    cash_cents: int
    food_days_left: int
    wellness: int
    patience: int
    status: str


class AgentDetail(BaseModel):
    agent_id: int
    role_key: str
    name: str
    tier: str
    income_type: str
    weekly_income_cents: int
    workplace: Optional[str]
    home: dict[str, Any]
    inventory: dict[str, int]
    illness: Optional[dict[str, Any]]
    missed_rent_weeks: int
    cause_of_exit: Optional[str]
    persona: dict[str, Any]
    history: list[HistoryPoint]
    events: list[WorldEvent]
    actions: list[dict[str, Any]]


class LedgerLine(BaseModel):
    id: int
    day: int
    from_account: str
    to_account: str
    amount_cents: int
    reason: str


class HelpRequest(BaseModel):
    request_id: int
    from_agent_id: int
    kind: str
    amount_cents: int
    claimed_severity: int
    reason: str
    day_posted: int
    status: str
    received_cents: int
    helpers: list[int]


class Building(BaseModel):
    id: str
    kind: str
    name: str
    x: int
    y: int
    w: int
    d: int
    floors: int
    owner: Optional[str]
    owner_id: Optional[int]
    units: list[int] = Field(default_factory=list)
    residents: list[int]
    workers: list[int]
    condition: Optional[float] = None


class TownLayout(BaseModel):
    grid_width: int
    grid_depth: int
    buildings: list[Building]


class RunInfo(BaseModel):
    day: int
    running: bool
    mode: str
    seed: int
    speed_seconds: float
    max_days: int
    scenario: Optional[str]
    ending_label: Optional[str]
    modes: list[str]
    event_kinds: list[str]
    scenarios: list[str]
    llm_keys: int


class DayResult(BaseModel):
    ok: bool
    message: str
    data: dict[str, Any] = Field(default_factory=dict)


class InjectRequest(BaseModel):
    kind: str = Field(description="earthquake, job_loss or outbreak")
    severity: int = Field(2, ge=1, le=3)


class ResetRequest(BaseModel):
    seed: int = e.DEFAULT_SEED
    mode: Optional[str] = None
    scenario: Optional[str] = None
    max_days: int = Field(e.DEFAULT_MAX_DAYS, ge=1, le=365)


class PlayRequest(BaseModel):
    speed_seconds: float = Field(1.5, ge=0.2, le=30)


# ---------------------------------------------------------------- controller
class Sim:
    """Holds the one running world and the play loop."""

    def __init__(self):
        self.mode = os.getenv("MOHALLA_AGENT_MODE", "rules")
        self.reset(e.DEFAULT_SEED, self.mode, os.getenv("MOHALLA_SCENARIO") or None, e.DEFAULT_MAX_DAYS)
        self.running = False
        self.speed = 1.5
        self.task: Optional[asyncio.Task] = None

    def reset(self, seed, mode, scenario, max_days):
        if mode not in MODES:
            raise HTTPException(400, f"mode must be one of {MODES}")
        world = World(seed=seed, max_days=max_days)
        world.persona_tags = {k: v["tag"] for k, v in PERSONA_TRAITS.items()}
        if scenario:
            path = SCENARIOS / Path(scenario).name
            if path.suffix != ".json":
                path = path.with_suffix(".json")
            if not path.exists():
                raise HTTPException(404, f"no scenario '{scenario}'")
            res = world.load_scenario(path)
            if not res.ok:
                raise HTTPException(400, res.message)
        self.world, self.mode, self.scenario = world, mode, scenario
        self.decide = make_decider(mode)

    def step(self):
        return self.world.step(self.decide)

    async def play_loop(self):
        try:
            while self.running and not self.world.is_over():
                await run_in_threadpool(self.step)
                await asyncio.sleep(self.speed)
        finally:
            self.running = False


sim = Sim()

app = FastAPI(title="Mohalla API", version="0.2.0",
              description="Read-only window into the Mohalla world, plus day controls.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("MOHALLA_CORS", "*").split(","),
    allow_methods=["*"], allow_headers=["*"],
)


def _info() -> RunInfo:
    from orchestrator.key_pool import KeyPool
    return RunInfo(
        day=sim.world.day, running=sim.running, mode=sim.mode, seed=sim.world.seed,
        speed_seconds=sim.speed, max_days=sim.world.max_days, scenario=sim.scenario,
        ending_label=sim.world.ending_label, modes=list(MODES), event_kinds=sorted(EVENT_KINDS),
        scenarios=sorted(p.stem for p in SCENARIOS.glob("*.json")), llm_keys=len(KeyPool()),
    )


# ---------------------------------------------------------------- read
@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "day": sim.world.day, "money_ok": sim.world.ledger.money_check().ok}


@app.get("/run", response_model=RunInfo)
def run_info():
    return _info()


@app.get("/state", response_model=TownSnapshot)
def state():
    with sim.world.lock:
        return sim.world.snapshot(running=sim.running)


@app.get("/agents/{agent_id}", response_model=AgentDetail)
def agent(agent_id: int):
    with sim.world.lock:
        detail = sim.world.agent_detail(agent_id)
    if detail is None:
        raise HTTPException(404, "no such agent")
    detail["persona"] = PERSONA_TRAITS.get(detail["role_key"], {})
    return detail


@app.get("/history", response_model=list[HistoryPoint])
def history():
    return sim.world.history


@app.get("/ledger", response_model=list[LedgerLine])
def ledger(day: Optional[int] = None, limit: int = Query(300, ge=1, le=5000)):
    with sim.world.lock:
        return sim.world.ledger.transactions(day=day, limit=limit)


@app.get("/events", response_model=list[WorldEvent])
def events(day: Optional[int] = None, kind: Optional[str] = None, limit: int = Query(300, ge=1, le=5000)):
    out = [ev for ev in sim.world.events
           if (day is None or ev.day == day) and (kind is None or ev.kind == kind)]
    return out[-limit:]


@app.get("/requests", response_model=list[HelpRequest])
def requests():
    return sim.world.public_requests()


@app.get("/metrics", response_model=list[MetricsSnapshot])
def metrics():
    return sim.world.metrics


@app.get("/town", response_model=TownLayout)
def town():
    return sim.world.town_layout()


@app.get("/stream")
async def stream(since: int = 0):
    """Server-sent events: every WorldEvent as it happens (tool calls included).
    On connect the run so far is replayed, then a 'ready' message marks the live part.
    A reset starts a new world, which the client sees as a 'reset' message."""
    async def gen():
        world, sent = sim.world, max(0, since)
        yield "retry: 2000\n\n"
        evs = world.events
        while sent < len(evs):              # replay the run so far, then say we are live
            yield f"data: {json.dumps(evs[sent].model_dump(mode='json'))}\n\n"
            sent += 1
        yield "event: ready\ndata: {}\n\n"
        while True:
            if sim.world is not world:
                world, sent = sim.world, 0
                yield "event: reset\ndata: {}\n\n"
            evs = world.events
            while sent < len(evs):
                yield f"data: {json.dumps(evs[sent].model_dump(mode='json'))}\n\n"
                sent += 1
            yield ": ping\n\n"
            await asyncio.sleep(0.4)
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------- control
@app.post("/day/next", response_model=DayResult)
async def next_day():
    if sim.running:
        raise HTTPException(409, "pause the run first")
    res = await run_in_threadpool(sim.step)
    return DayResult(ok=res.ok, message=res.message, data=res.data)


@app.post("/run/play", response_model=RunInfo)
async def play(body: PlayRequest = PlayRequest()):
    sim.speed = body.speed_seconds
    if not sim.running and not sim.world.is_over():
        sim.running = True
        sim.task = asyncio.create_task(sim.play_loop())
    return _info()


@app.post("/run/pause", response_model=RunInfo)
async def pause():
    sim.running = False
    return _info()


@app.post("/run/reset", response_model=RunInfo)
async def reset(body: ResetRequest = ResetRequest()):
    sim.running = False
    if sim.task:
        await asyncio.wait([sim.task], timeout=60)
    await run_in_threadpool(sim.reset, body.seed, body.mode or sim.mode, body.scenario, body.max_days)
    return _info()


@app.post("/events/inject", response_model=DayResult)
def inject(body: InjectRequest):
    with sim.world.lock:
        res = sim.world.inject_event(body.kind, body.severity)
    if not res.ok:
        raise HTTPException(400, res.message)
    return DayResult(ok=True, message=res.message, data=res.data)
