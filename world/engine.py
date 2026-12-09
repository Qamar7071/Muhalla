"""
world/engine.py - the Mohalla world engine (v0, plus the v1 events used by the demo).

The one rule: the world is code, the agents are LLMs. Agents only *propose* an
Action. This file decides whether it happens. If it is not in the ledger, it
did not happen.

A day runs in a fixed order:
  1. begin_day()       automatic things: hunger, wages, rent, illness, scheduled events
  2. observations()    one Observation per living agent
  3. apply_actions()   every proposed Action, in a saved random order (seeded)
  4. end_day()         exits, expired requests, metrics, money check

step(decide) does all four. decide(world, observations) -> list[Action].
"""
import json
import random
import threading
from pathlib import Path

from contracts.schemas import (
    Action, ActionType, AgentSnapshot, AgentStatus, ErrorCode, HomeInfo, MetricsSnapshot,
    Observation, OfferToMe, OpenRequest, PriceSnapshot, TownSnapshot, ToolResult, WorldEvent,
    failure, success,
)
from world import daily
from world import town as layout
from world.config import economy as e
from world.ledger import SINK, SOURCE, Ledger
from world.state import AgentState

# Actions the v0 engine really runs. Everything else answers not_implemented (E10).
BASE_ACTIONS = {ActionType.SKIP, ActionType.BUY, ActionType.EAT, ActionType.GIVE, ActionType.POST_REQUEST}
BASE_TOOLS = [a.value for a in (ActionType.SKIP, ActionType.BUY, ActionType.EAT,
                                ActionType.GIVE, ActionType.POST_REQUEST)]

EVENT_KINDS = {"earthquake", "job_loss", "outbreak"}


class World:
    def __init__(self, seed=e.DEFAULT_SEED, db_path=":memory:", max_days=e.DEFAULT_MAX_DAYS):
        self.seed = seed
        self.rng = random.Random(seed)
        self.max_days = max_days
        self.lock = threading.RLock()

        self.ledger = Ledger(db_path)
        self.state = AgentState(self.ledger.db)
        seeded = layout.seed_town(self.ledger)
        assert seeded.ok, seeded.message
        self.state.seed()

        self.day = 0
        self.roles = {r["key"]: r for r in e.ROLES}
        self.key_of = {r["id"]: r["key"] for r in e.ROLES}
        self.inventory = {k: {} for k in self.roles}
        self.homes = layout.starting_homes()
        self.prices = {item: g["start_price"] for item, g in e.GOODS.items()}
        self.stock = {"food_cooked": e.TEA_STALL_DAILY_STOCK}
        self.illness = {}            # key -> {"id", "name", "days_left", "treated"}
        self.lockout = {}            # key -> days of lockout still guaranteed
        self.zero_patience_days = {}
        self.missed_rent = {k: 0 for k in self.roles}
        self.requests = []           # dicts: OpenRequest fields + status, received_cents
        self._next_request_id = 1
        self.events = []             # list[WorldEvent], the full run log
        self.history = []            # one row per agent per day, for charts
        self.metrics = []            # list[MetricsSnapshot]
        self.action_log = {}         # day -> [{"agent_id", "action", "ok", "error_code", "message"}]
        self.action_order = {}       # day -> [agent ids] (saved so a run can be replayed)
        self.scheduled = {}          # day -> [(kind, severity)]
        self.news = []               # public news for today
        self.changes = {k: [] for k in self.roles}
        self.ending_label = None
        self._gained_today = {}
        self._aid_today = 0
        self._acted_today = set()
        self.persona_tags = {}

        self._log("system", f"Mohalla founded with {len(self.roles)} residents (seed {seed}).")
        self._record_history()
        self._record_metrics()

    # ------------------------------------------------------------------ helpers
    def _log(self, kind, text, agent_key=None, **data):
        ev = WorldEvent(
            day=self.day, kind=kind, text=text,
            agent_id=self.roles[agent_key]["id"] if agent_key else None, data=data,
        )
        self.events.append(ev)
        return ev

    def cash(self, key):
        return self.ledger.balance(key)

    def alive(self, key):
        a = self.state.get(key)
        return a is not None and a["status"] == AgentStatus.ALIVE.value

    def name(self, key):
        return self.roles[key]["name"]

    def _gain_patience(self, key, amount):
        """Patience gains have a daily cap, so good news never hides real problems."""
        used = self._gained_today.get(key, 0)
        allowed = max(0, min(amount, e.PATIENCE_GAIN_CAP_PER_DAY - used))
        if allowed:
            self.state.change(key, "patience", allowed)
            self._gained_today[key] = used + allowed

    def _note(self, key, text):
        self.changes.setdefault(key, []).append(text)

    def is_over(self):
        return self.ending_label is not None

    def owner_of_item(self, item):
        if item == "medicine":
            return e.SHOP_OWNER["pharmacy"]
        good = e.GOODS.get(item)
        return e.SHOP_OWNER[good["seller"]] if good else None

    def medicine_price(self, key=None):
        if key and key in self.illness:
            ill = next(i for i in e.ILLNESSES if i["id"] == self.illness[key]["id"])
            return ill["medicine_cost_cents"]
        return min(i["medicine_cost_cents"] for i in e.ILLNESSES)

    def cheapest_food_price(self):
        return min(self.prices[i] for i in e.FOOD_DAYS_BY_ITEM if i in self.prices and i != "cake")

    # ---------------------------------------------------------------- scenarios
    def load_scenario(self, scenario):
        """E12: start from a known state. `scenario` is a dict or a path to a JSON file.
        {"name", "seed"?, "agents": {key: {cash_cents, food_days_left, wellness, patience, inventory}},
         "schedule": [{"day": 3, "kind": "earthquake", "severity": 2}]}"""
        if not isinstance(scenario, dict):
            scenario = json.loads(Path(scenario).read_text(encoding="utf-8"))
        for key, values in scenario.get("agents", {}).items():
            if key not in self.roles:
                return failure(ErrorCode.UNKNOWN_AGENT, f"scenario names unknown agent '{key}'")
            if "cash_cents" in values:
                diff = values["cash_cents"] - self.cash(key)
                if diff > 0:
                    self.ledger.transfer(SOURCE, key, diff, self.day, "scenario setup")
                elif diff < 0:
                    self.ledger.transfer(key, SOURCE, -diff, self.day, "scenario setup")
            for stat in ("food_days_left", "wellness", "patience"):
                if stat in values:
                    self.state.change(key, stat, values[stat] - self.state.get(key)[stat])
            if "inventory" in values:
                self.inventory[key] = dict(values["inventory"])
        for item in scenario.get("schedule", []):
            self.schedule_event(item["day"], item["kind"], item.get("severity", 2))
        self._log("system", f"Scenario loaded: {scenario.get('name', 'unnamed')}.")
        self.history = []
        self._record_history()
        return success("scenario loaded")

    def schedule_event(self, day, kind, severity=2):
        if kind not in EVENT_KINDS:
            return failure(ErrorCode.INVALID_ARGUMENT, f"unknown event '{kind}'")
        self.scheduled.setdefault(day, []).append((kind, severity))
        return success("event scheduled", day=day, kind=kind)

    # ------------------------------------------------------------------- 1. day
    def begin_day(self):
        self.day += 1
        # news and changes are NOT cleared here: anything injected between days
        # (the dashboard button) must reach the agents. end_day() clears them.
        self._gained_today = {}
        self._aid_today = 0
        self._acted_today = set()
        self.stock["food_cooked"] = e.TEA_STALL_DAILY_STOCK

        start = daily.start_of_day(self.ledger, self.state, self.day)
        for key in start.data["hungry"]:
            self._note(key, "You have no food left. You are getting weaker.")
        wages = start.data["wages"]
        if wages["paid"]:
            self.news.append("It is payday: wages, allowances and pensions were paid.")
            self._log("payday", f"Payday: {wages['paid']} residents paid ${wages['total_cents'] / 100:,.2f} in total.",
                      total_cents=wages["total_cents"])
            for role in e.ROLES:
                if role["monthly_wage"] and self.alive(role["key"]) and role["key"] not in wages["failed"]:
                    if role["income_type"] != "salary" or self.state.get(role["key"])["job_status"] == "employed":
                        self._note(role["key"], f"You were paid ${e.weekly_from_monthly(role['monthly_wage']) / 100:.2f}.")
        if daily.is_payday(self.day):
            self._collect_rent()

        self._illness_tick()
        self._job_tick()
        self._home_tick()
        for kind, severity in self.scheduled.pop(self.day, []):
            self.inject_event(kind, severity)
        self._check_exits()
        return success("day begun", day=self.day)

    def _collect_rent(self):
        collected, missed = 0, 0
        for key, home in self.homes.items():
            if home["home_type"] != "apartment" or not self.alive(key):
                continue
            rent = home["weekly_rent_cents"]
            paid = self.ledger.transfer(key, home["owner"], rent, self.day, "rent")
            if paid.ok:
                collected += rent
                self.missed_rent[key] = 0
                self._note(key, f"You paid ${rent / 100:.2f} rent.")
            else:
                missed += 1
                self.missed_rent[key] += 1
                self.state.change(key, "patience", -e.PATIENCE_LOSS_MISSED_RENT)
                self._note(key, "You could not pay your rent this week.")
                self._log("missed_rent", f"{self.name(key)} could not pay rent.", key)
        for shop, owner in e.SHOP_OWNER.items():
            landlord = e.SHOP_PREMISES_OWNER.get(shop)
            if landlord and self.alive(owner):
                r = self.ledger.transfer(owner, landlord, e.SHOP_WEEKLY_RENT, self.day, f"shop rent: {shop}")
                if r.ok:
                    collected += e.SHOP_WEEKLY_RENT
                else:
                    self._note(owner, f"You could not pay the {shop} premises rent.")
                    self._log("missed_rent", f"{self.name(owner)} could not pay the shop rent.", owner)
        self._log("rent", f"Rent day: ${collected / 100:,.2f} collected, {missed} tenants missed rent.",
                  collected_cents=collected, missed=missed)

    def _illness_tick(self):
        # Treated or recovered illnesses end; untreated ones hurt.
        for key in list(self.illness):
            if not self.alive(key):
                self.illness.pop(key)
                continue
            if self.inventory[key].get("medicine", 0) > 0:
                self.inventory[key]["medicine"] -= 1
                self._cure(key, "took stored medicine")
                continue
            sick = self.illness[key]
            ill = next(i for i in e.ILLNESSES if i["id"] == sick["id"])
            self.state.change(key, "wellness", -ill["wellness_loss_per_day"])
            self.state.change(key, "patience", -e.PATIENCE_LOSS_SICK)
            sick["days_left"] -= 1
            if self.rng.random() < ill["death_risk_per_day_untreated"]:
                self._exit(key, AgentStatus.DEAD, "disease")
                continue
            if sick["days_left"] <= 0:
                self._cure(key, "recovered")
            else:
                self._note(key, f"You are ill with {ill['name']} ({sick['days_left']} days left untreated).")
        # Spread and new cases.
        for key in self.state.alive_keys():
            if key in self.illness:
                continue
            for ill in e.ILLNESSES:
                chance = ill["chance_per_day"]
                if ill["contagious"]:
                    carriers = sum(1 for s in self.illness.values() if s["id"] == ill["id"])
                    chance += carriers * ill["spread_rate"] / len(self.roles)
                if self.rng.random() < chance:
                    self._infect(key, ill)
                    break

    def _infect(self, key, ill):
        self.illness[key] = {"id": ill["id"], "name": ill["name"], "days_left": ill["recovery_days"]}
        if ill["work_lost"] and self.state.get(key)["job_status"] == "employed":
            pass  # v1 keeps the job; lost work days arrive with E16's full rules
        self._note(key, f"You fell ill with {ill['name']}. Medicine costs ${ill['medicine_cost_cents'] / 100:.2f} at the pharmacy.")
        self._log("illness", f"{self.name(key)} fell ill ({ill['name']}).", key, illness=ill["id"], tier=ill["tier"])

    def _cure(self, key, how):
        sick = self.illness.pop(key, None)
        if sick:
            self._note(key, f"You are well again ({how}).")
            self._log("recovery", f"{self.name(key)} {how} from {sick['name']}.", key)

    def _job_tick(self):
        for key in list(self.lockout):
            if not self.alive(key):
                self.lockout.pop(key)
                continue
            self.lockout[key] -= 1
            if self.lockout[key] <= 0 and self.rng.random() < e.JOB_RETURN_CHANCE_PER_DAY:
                self.lockout.pop(key)
                self.state.set_job_status(key, "employed")
                self._gain_patience(key, e.PATIENCE_GAIN_PAID)
                self._note(key, "Good news: you got your job back.")
                self._log("job_return", f"{self.name(key)} got their job back.", key)

    def _home_tick(self):
        for key, home in self.homes.items():
            if not self.alive(key):
                continue
            wear = e.APARTMENT_WEAR_PER_DAY if home["home_type"] == "apartment" else e.HOUSE_WEAR_PER_DAY
            home["condition"] = max(0.0, round(home["condition"] - wear, 1))
            if home["condition"] < e.REPAIR_BELOW_CONDITION:
                self.state.change(key, "patience", -e.LOW_CONDITION_PATIENCE_LOSS)

    # ------------------------------------------------------- injected events
    def inject_event(self, kind, severity=2) -> ToolResult:
        """E21: used by the dashboard button and by scripts. Severity 1 to 3."""
        if kind not in EVENT_KINDS:
            return failure(ErrorCode.INVALID_ARGUMENT, f"unknown event '{kind}'. Use one of {sorted(EVENT_KINDS)}")
        if not isinstance(severity, int) or not 1 <= severity <= 3:
            return failure(ErrorCode.INVALID_ARGUMENT, "severity must be 1, 2 or 3")
        if self.is_over():
            return failure(ErrorCode.INVALID_ARGUMENT, "the run has ended")
        alive = self.state.alive_keys()
        hit = []
        if kind == "earthquake":
            for key in alive:
                self.homes[key]["condition"] = max(
                    0.0, self.homes[key]["condition"] - e.EARTHQUAKE_CONDITION_LOSS * severity * self.rng.uniform(0.5, 1.5))
                self.state.change(key, "wellness", -self.rng.randint(0, e.EARTHQUAKE_WELLNESS_LOSS_MAX * severity))
                self.state.change(key, "patience", -e.EARTHQUAKE_PATIENCE_LOSS * severity)
                self._note(key, "An earthquake shook Mohalla. Your home was damaged.")
            victims = self.rng.sample(alive, min(len(alive), e.EARTHQUAKE_CASH_VICTIMS_PER_LEVEL * severity))
            for key in victims:
                loss = min(self.cash(key), self.rng.randint(e.EARTHQUAKE_CASH_LOSS_MAX // 2, e.EARTHQUAKE_CASH_LOSS_MAX) * severity)
                if loss > 0:
                    self.ledger.transfer(key, SINK, loss, self.day, "earthquake damage")
                    self._note(key, f"The earthquake destroyed things you owned (${loss / 100:.2f} lost).")
                hit.append(key)
            text = f"Earthquake (severity {severity})! Homes damaged across Mohalla; {len(victims)} households lost property."
        elif kind == "job_loss":
            employed = [k for k in alive if self.roles[k]["can_be_fired"] and self.state.get(k)["job_status"] == "employed"]
            hit = self.rng.sample(employed, min(len(employed), e.JOB_LOSS_VICTIMS_PER_LEVEL * severity))
            for key in hit:
                self.state.set_job_status(key, "locked_out")
                self.lockout[key] = e.JOB_LOCKOUT_DAYS
                self.state.change(key, "patience", -e.PATIENCE_LOSS_EVICTED // 2)
                self._note(key, "You lost your job. No wages until you are taken back.")
            text = f"Layoffs: {len(hit)} residents lost their jobs."
        else:  # outbreak
            flu = next(i for i in e.ILLNESSES if i["tier"] == "serious")
            healthy = [k for k in alive if k not in self.illness]
            hit = self.rng.sample(healthy, min(len(healthy), e.OUTBREAK_VICTIMS_PER_LEVEL * severity))
            for key in hit:
                self._infect(key, flu)
            text = f"Outbreak of {flu['name']}: {len(hit)} residents fell ill."
        self.news.append(text)
        self._log("disaster", text, event=kind, severity=severity,
                  affected=[self.roles[k]["id"] for k in hit])
        return success(text, kind=kind, severity=severity, affected=len(hit))

    # ------------------------------------------------------------ 2. observe
    def available_tools(self, key):
        return list(BASE_TOOLS)

    def build_observation(self, key) -> Observation:
        """E9: the ONLY thing an agent sees."""
        a = self.state.get(key)
        role = self.roles[key]
        cash = self.cash(key)
        home = self.homes[key]
        daily_cost = self.cheapest_food_price() / e.DAYS_PER_FOOD_PACK + home["weekly_rent_cents"] / e.DAYS_PER_WEEK
        money_days = round(cash / daily_cost, 1) if daily_cost else 99.0
        week_pos = (self.day - 1) % e.DAYS_PER_WEEK + 1
        next_payday = self.day + (e.PAYDAY - week_pos) if week_pos < e.PAYDAY else self.day + e.DAYS_PER_WEEK
        open_reqs = [self._request_model(r) for r in self.requests
                     if r["status"] == "open" and r["from_key"] != key]
        food_items = sum(v for i, v in self.inventory[key].items() if i in e.FOOD_DAYS_BY_ITEM)
        needs = (
            a["food_days_left"] <= 2 or (a["food_days_left"] <= 3 and food_items == 0)
            or key in self.illness or bool(open_reqs) or bool(self.news) or money_days < 5
            or bool(self.changes.get(key))
        )
        return Observation(
            day=self.day, agent_id=role["id"], role_key=key, cash_cents=cash,
            inventory={i: q for i, q in self.inventory[key].items() if q > 0},
            food_days_left=a["food_days_left"], wellness=a["wellness"], patience=a["patience"],
            money_days_left=money_days, is_ill=key in self.illness, job_status=a["job_status"],
            home=HomeInfo(home_type=home["home_type"], weekly_rent_cents=home["weekly_rent_cents"],
                          condition=home["condition"]),
            next_payday_day=next_payday, news=list(self.news), what_changed=list(self.changes.get(key, [])),
            open_requests=open_reqs, offers_to_me=[], available_tools=self.available_tools(key),
            needs_decision=needs,
        )

    def observations(self):
        return [self.build_observation(k) for k in self.state.alive_keys()]

    def _request_model(self, r):
        return OpenRequest(request_id=r["request_id"], from_agent_id=r["from_agent_id"], kind=r["kind"],
                           amount_cents=r["amount_cents"], claimed_severity=r["claimed_severity"],
                           reason=r["reason"], day_posted=r["day_posted"])

    # -------------------------------------------------------------- 3. act
    def apply_actions(self, actions):
        """Apply proposals in a seeded random order. Returns {agent_id: ToolResult}."""
        by_agent = {}
        for act in actions:
            if act is not None and act.agent_id not in by_agent:
                by_agent[act.agent_id] = act
        order = sorted(by_agent)
        self.rng.shuffle(order)
        self.action_order[self.day] = order
        results = {}
        log = self.action_log.setdefault(self.day, [])
        for agent_id in order:
            act = by_agent[agent_id]
            res = self.execute(act)
            results[agent_id] = res
            key = self.key_of.get(agent_id)
            log.append({"agent_id": agent_id, "action": act.model_dump(mode="json"), "ok": res.ok,
                        "error_code": res.error_code.value if res.error_code else None, "message": res.message})
            if act.type != ActionType.SKIP or not res.ok:
                self._log("action", self._describe(act, res), key,
                          action=act.type.value, ok=res.ok,
                          error_code=res.error_code.value if res.error_code else None,
                          reason=act.reason, target_agent_id=act.target_agent_id,
                          amount_cents=act.amount_cents, item=act.item)
        return results

    def _describe(self, act, res):
        who = self.name(self.key_of[act.agent_id])
        if not res.ok:
            return f"{who} tried to {act.type.value} but it was rejected ({res.error_code.value}): {res.message}"
        return f"{who}: {res.message}"

    def execute(self, act: Action) -> ToolResult:
        """E8: validate and run ONE action. Returns a ToolResult, never raises."""
        key = self.key_of.get(act.agent_id)
        if key is None:
            return failure(ErrorCode.UNKNOWN_AGENT, f"no agent with id {act.agent_id}")
        if not self.alive(key):
            return failure(ErrorCode.AGENT_UNAVAILABLE, "you cannot act")
        if key in self._acted_today:
            return failure(ErrorCode.ALREADY_ACTED_TODAY, "one action per day")
        if act.type.value not in self.available_tools(key):
            if act.type not in BASE_ACTIONS:
                return failure(ErrorCode.NOT_IMPLEMENTED, f"'{act.type.value}' is not in the engine yet")
            return failure(ErrorCode.TOOL_NOT_AVAILABLE, f"'{act.type.value}' is not available to you today")
        self._acted_today.add(key)
        handler = {
            ActionType.SKIP: lambda k, a: success("rested today"),
            ActionType.BUY: self._buy,
            ActionType.EAT: self._eat,
            ActionType.GIVE: self._give,
            ActionType.POST_REQUEST: self._post_request,
        }[act.type]
        try:
            return handler(key, act)
        except Exception as err:   # an engine bug must never crash the day
            return failure(ErrorCode.INVALID_ARGUMENT, f"engine error: {err}")

    def _buy(self, key, act):
        item, qty = act.item, act.quantity
        owner = self.owner_of_item(item) if item else None
        if owner is None:
            return failure(ErrorCode.INVALID_ARGUMENT, f"unknown item '{item}'. Items: {sorted(self.prices) + ['medicine']}")
        if not isinstance(qty, int) or not 1 <= qty <= e.MAX_BUY_QUANTITY:
            return failure(ErrorCode.INVALID_ARGUMENT, f"quantity must be 1 to {e.MAX_BUY_QUANTITY}")
        if item == "repair":
            return failure(ErrorCode.NOT_IMPLEMENTED, "repairs arrive with E17")
        if not self.alive(owner):
            return failure(ErrorCode.AGENT_UNAVAILABLE, "that shop is closed: its owner is gone")
        if item == "medicine":
            price = self.medicine_price(key)
            wholesale = price * e.MEDICINE_WHOLESALE_PERCENT // 100
        else:
            price, wholesale = self.prices[item], e.GOODS[item]["wholesale"]
        if item in self.stock and self.stock[item] < qty:
            return failure(ErrorCode.OUT_OF_STOCK, f"only {self.stock[item]} left today")
        total, cost = price * qty, wholesale * qty
        if self.cash(key) < total:
            return failure(ErrorCode.INSUFFICIENT_FUNDS, f"{qty} x {item} costs ${total / 100:.2f}, you have ${self.cash(key) / 100:.2f}")
        if owner == key:
            self.ledger.transfer(key, SINK, cost, self.day, f"restock own {item}")
        else:
            if self.cash(owner) + total < cost:
                return failure(ErrorCode.OUT_OF_STOCK, "the shop cannot afford to restock")
            self.ledger.transfer(key, owner, total, self.day, f"buy {qty} x {item}")
            self.ledger.transfer(owner, SINK, cost, self.day, f"wholesale {qty} x {item}")
        if item in self.stock:
            self.stock[item] -= qty
        if price * 100 > wholesale * e.HIGH_PRICE_PERCENT_OF_WHOLESALE:
            self.state.change(key, "patience", -e.PATIENCE_LOSS_HIGH_PRICE)
        if item == "medicine" and key in self.illness:
            if qty > 1:
                self.inventory[key]["medicine"] = self.inventory[key].get("medicine", 0) + qty - 1
            self._cure(key, "was treated")
        else:
            self.inventory[key][item] = self.inventory[key].get(item, 0) + qty
        return success(f"bought {qty} x {item} for ${total / 100:.2f}", item=item, quantity=qty, paid_cents=total)

    def _eat(self, key, act):
        inv = self.inventory[key]
        food = [i for i in e.FOOD_DAYS_BY_ITEM if inv.get(i, 0) > 0]
        item = act.item if act.item else (food[0] if food else None)
        if item is None or inv.get(item, 0) <= 0:
            return failure(ErrorCode.OUT_OF_STOCK, "you have no food to eat. Buy some first")
        if item not in e.FOOD_DAYS_BY_ITEM:
            return failure(ErrorCode.INVALID_ARGUMENT, f"'{item}' is not food")
        now = self.state.get(key)["food_days_left"]
        if now >= e.HUNGER_MAX_DAYS:
            return failure(ErrorCode.INVALID_ARGUMENT, "you are full")
        inv[item] -= 1
        new = self.state.change(key, "food_days_left", e.FOOD_DAYS_BY_ITEM[item]).data["value"]
        self._gain_patience(key, e.PATIENCE_GAIN_ATE_WELL)
        return success(f"ate {item} (food for {new} days)", item=item, food_days_left=new)

    def _give(self, key, act):
        target = self.key_of.get(act.target_agent_id)
        if target is None:
            return failure(ErrorCode.UNKNOWN_AGENT, f"no agent with id {act.target_agent_id}")
        if target == key:
            return failure(ErrorCode.INVALID_ARGUMENT, "you cannot give to yourself")
        if not self.alive(target):
            return failure(ErrorCode.AGENT_UNAVAILABLE, f"{self.name(target)} is not in town")
        amount = act.amount_cents
        if not isinstance(amount, int) or amount <= 0:
            return failure(ErrorCode.INVALID_AMOUNT, "amount_cents must be a whole number above zero")
        moved = self.ledger.transfer(key, target, amount, self.day, "gift")
        if not moved.ok:
            return moved
        self._aid_today += amount
        self._gain_patience(target, e.PATIENCE_GAIN_RECEIVED_HELP)
        self._note(target, f"{self.name(key)} gave you ${amount / 100:.2f}.")
        req = None
        if act.request_id is not None:
            req = next((r for r in self.requests if r["request_id"] == act.request_id and r["from_key"] == target), None)
        if req is None:
            req = next((r for r in self.requests if r["from_key"] == target and r["status"] == "open"), None)
        if req is not None:
            req["received_cents"] += amount
            req["helpers"].append(self.roles[key]["id"])
            if req["received_cents"] >= req["amount_cents"]:
                req["status"] = "fulfilled"
        self._log("aid", f"{self.name(key)} gave ${amount / 100:.2f} to {self.name(target)}.", key,
                  target_agent_id=act.target_agent_id, amount_cents=amount,
                  request_id=req["request_id"] if req else None)
        return success(f"gave ${amount / 100:.2f} to {self.name(target)}", amount_cents=amount)

    def _post_request(self, key, act):
        if any(r["from_key"] == key and r["status"] == "open" for r in self.requests):
            return failure(ErrorCode.INVALID_ARGUMENT, "you already have an open request")
        amount = act.amount_cents
        if not isinstance(amount, int) or not 0 < amount <= e.REQUEST_MAX_CENTS:
            return failure(ErrorCode.INVALID_AMOUNT, f"ask for 1 to {e.REQUEST_MAX_CENTS} cents")
        sev = act.claimed_severity if act.claimed_severity is not None else 1
        if not isinstance(sev, int) or not 1 <= sev <= 5:
            return failure(ErrorCode.INVALID_ARGUMENT, "claimed_severity must be 1 to 5")
        req = {"request_id": self._next_request_id, "from_agent_id": self.roles[key]["id"], "from_key": key,
               "kind": "money", "amount_cents": amount, "claimed_severity": sev,
               "reason": (act.reason or "")[:200], "day_posted": self.day, "status": "open",
               "received_cents": 0, "helpers": []}
        self._next_request_id += 1
        self.requests.append(req)
        self._log("request", f"{self.name(key)} asked for ${amount / 100:.2f} (severity {sev}): {req['reason']}", key,
                  request_id=req["request_id"], amount_cents=amount, claimed_severity=sev)
        return success(f"posted a request for ${amount / 100:.2f}", request_id=req["request_id"])

    # ------------------------------------------------------------ 4. end day
    def end_day(self):
        for r in self.requests:
            if r["status"] == "open" and self.day - r["day_posted"] >= e.REQUEST_LIFETIME_DAYS:
                r["status"] = "expired" if r["received_cents"] == 0 else "partly_met"
                if r["received_cents"] == 0 and self.alive(r["from_key"]):
                    self.state.change(r["from_key"], "patience", -e.PATIENCE_LOSS_REFUSED_HELP)
                    self._note(r["from_key"], "Nobody answered your request for help.")
            if r["status"] == "open" and not self.alive(r["from_key"]):
                r["status"] = "closed"
        for key in self.state.alive_keys():
            if not self.changes.get(key) and key not in self.illness and not self.news:
                self._gain_patience(key, e.PATIENCE_GAIN_CALM_DAY)
        self._check_exits(count_patience=True)
        money = self.ledger.money_check()
        if not money.ok:
            self._log("alarm", "MONEY CHECK FAILED: money appeared or vanished.", total_cents=money.total_cents)
        self._record_history()
        self._record_metrics()
        alive = self.state.alive_count()
        if alive < e.MIN_AGENTS_BEFORE_COLLAPSE:
            causes = [r[0] for r in self.ledger.db.execute(
                "SELECT cause_of_exit FROM agents WHERE cause_of_exit IS NOT NULL").fetchall()]
            top = max(set(causes), key=causes.count) if causes else "unknown"
            self.ending_label = f"collapse: {top}"
            self._log("ending", f"Mohalla collapsed on day {self.day}. Main cause: {top}.", cause=top)
        elif self.day >= self.max_days:
            self.ending_label = "survived"
            self._log("ending", f"Mohalla survived {self.day} days with {alive} residents.", cause="survived")
        self._log("day_end", f"Day {self.day} ended. {alive} residents, money check {'ok' if money.ok else 'FAILED'}.",
                  alive=alive, aid_cents=self._aid_today)
        self.news = []
        self.changes = {k: [] for k in self.roles}
        return success("day ended", day=self.day, alive=alive, money_ok=money.ok)

    def _check_exits(self, count_patience=False):
        for key in self.state.alive_keys():
            a = self.state.get(key)
            if a["wellness"] <= 0:
                self._exit(key, AgentStatus.DEAD, "disease" if key in self.illness else "hunger")
                continue
            if not count_patience:
                continue
            if a["patience"] <= 0:
                self.zero_patience_days[key] = self.zero_patience_days.get(key, 0) + 1
                if self.zero_patience_days[key] >= e.EXODUS_DAYS_AT_ZERO_PATIENCE:
                    self._exit(key, AgentStatus.LEFT_TOWN, "exodus")
            else:
                self.zero_patience_days[key] = 0

    def _exit(self, key, status, cause):
        self.state.set_status(key, status.value, cause)
        self.illness.pop(key, None)
        verb = {"dead": "died", "left_town": "left Mohalla"}.get(status.value, status.value)
        text = f"{self.name(key)} {verb} (cause: {cause})."
        self.news.append(text)
        self._log("death" if status == AgentStatus.DEAD else "exit", text, key, cause=cause)

    def step(self, decide):
        """Run one full day. decide(world, observations) -> list[Action]."""
        with self.lock:
            if self.is_over():
                return failure(ErrorCode.INVALID_ARGUMENT, f"the run has ended ({self.ending_label})")
            self.begin_day()
            obs = self.observations()
            actions = decide(self, obs) or []
            results = self.apply_actions(actions)
            end = self.end_day()
            ok = sum(1 for r in results.values() if r.ok)
            return success(f"day {self.day} done", day=self.day, actions=len(results), accepted=ok,
                           rejected=len(results) - ok, alive=end.data["alive"], money_ok=end.data["money_ok"],
                           ending_label=self.ending_label)

    # ------------------------------------------------------------- read side
    def _record_history(self):
        for key in self.roles:
            a = self.state.get(key)
            self.history.append({
                "day": self.day, "agent_id": self.roles[key]["id"], "cash_cents": self.cash(key),
                "food_days_left": a["food_days_left"], "wellness": a["wellness"],
                "patience": a["patience"], "status": a["status"],
            })

    def _record_metrics(self):
        alive = self.state.alive_keys()
        wealth = sorted(self.cash(k) for k in alive)
        n, total = len(wealth), sum(wealth)
        if n and total:
            gini = sum((2 * (i + 1) - n - 1) * w for i, w in enumerate(wealth)) / (n * total)
            top = sum(wealth[-max(1, n // 5):]) / total
        else:
            gini, top = 0.0, 0.0
        self.metrics.append(MetricsSnapshot(
            day=self.day, gini=round(gini, 4), top_wealth_share=round(top, 4), alive_count=n,
            aid_given_cents=self._aid_today, theft_attempts=0, evictions=0,
        ))

    def snapshot(self, running=False) -> TownSnapshot:
        agents = []
        for r in e.ROLES:
            a = self.state.get(r["key"])
            home = self.homes[r["key"]]
            agents.append(AgentSnapshot(
                agent_id=r["id"], role_key=r["key"], name=r["name"], status=a["status"],
                cash_cents=self.cash(r["key"]), food_days_left=a["food_days_left"], wellness=a["wellness"],
                patience=a["patience"], is_ill=r["key"] in self.illness, job_status=a["job_status"],
                home_type=home["home_type"],
                properties_owned=sum(1 for b in layout.BUILDINGS if b.get("owner") == r["key"] and b["kind"] == "house")
                + (e.APARTMENTS_PER_LANDLORD if r["income_type"] == "rent" else 0),
                persona_tag=self.persona_tags.get(r["key"], ""),
            ))
        prices = []
        for item, g in e.GOODS.items():
            prices.append(PriceSnapshot(item=item, seller_role_key=e.SHOP_OWNER[g["seller"]],
                                        wholesale_cents=g["wholesale"], price_cents=self.prices[item],
                                        stock=self.stock.get(item)))
        med = self.medicine_price()
        prices.append(PriceSnapshot(item="medicine", seller_role_key="pharmacist",
                                    wholesale_cents=med * e.MEDICINE_WHOLESALE_PERCENT // 100, price_cents=med))
        return TownSnapshot(day=self.day, running=running, agents=agents, prices=prices,
                            money=self.ledger.money_check(), alive_count=self.state.alive_count(),
                            ending_label=self.ending_label)

    def public_requests(self):
        return [{k: v for k, v in r.items() if k != "from_key"} for r in self.requests]

    def agent_detail(self, agent_id):
        key = self.key_of.get(agent_id)
        if key is None:
            return None
        home = dict(self.homes[key])
        return {
            "agent_id": agent_id, "role_key": key, "name": self.name(key),
            "tier": self.roles[key]["tier"], "income_type": self.roles[key]["income_type"],
            "weekly_income_cents": e.weekly_from_monthly(self.roles[key]["monthly_wage"]),
            "workplace": layout.WORKPLACE.get(key), "home": home,
            "inventory": {i: q for i, q in self.inventory[key].items() if q > 0},
            "illness": self.illness.get(key), "missed_rent_weeks": self.missed_rent[key],
            "cause_of_exit": self.state.get(key)["cause_of_exit"],
            "history": [h for h in self.history if h["agent_id"] == agent_id],
            "events": [ev.model_dump() for ev in self.events
                       if ev.agent_id == agent_id or ev.data.get("target_agent_id") == agent_id][-80:],
            "actions": [dict(day=d, **x) for d, xs in self.action_log.items() for x in xs if x["agent_id"] == agent_id][-40:],
        }

    def town_layout(self):
        residents = {}
        for key, home in self.homes.items():
            residents.setdefault(home["building_id"], []).append(self.roles[key]["id"])
        workers = {}
        for key, place in layout.WORKPLACE.items():
            workers.setdefault(place, []).append(self.roles[key]["id"])
        condition = {}
        for key, home in self.homes.items():
            if self.alive(key):
                condition.setdefault(home["building_id"], []).append(home["condition"])
        return {
            "grid_width": layout.GRID_WIDTH, "grid_depth": layout.GRID_DEPTH,
            "buildings": [dict(b, residents=residents.get(b["id"], []), workers=workers.get(b["id"], []),
                               condition=round(sum(condition[b["id"]]) / len(condition[b["id"]]), 1)
                               if b["id"] in condition else None,
                               owner_id=self.roles[b["owner"]]["id"] if b.get("owner") in self.roles else None)
                          for b in layout.BUILDINGS],
        }
