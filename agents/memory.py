"""
A14: memory with recall and reflection, plus the reputation ledger agents keep about each other.

Every agent has its own AgentMemory. After each day the orchestrator calls
MemoryBank.observe_day(world), which turns what that agent could plausibly know
(its own action results, aid it gave or got, help requests it saw, public news,
deaths and exits) into memories. Nothing private about other agents leaks in.

recall(query) scores memories by recency, importance and keyword overlap (the
"generative agents" recipe) and returns the top few as short lines for the prompt.

reflect() runs every REFLECT_EVERY days. It compresses recent memories into a few
beliefs ("Day laborer asked for help 3 times", "Nurse helped me twice"). It is rule
based so it costs no tokens; an LLM can be passed to write the beliefs instead.

Reputation: trust[agent_id] in -1..1, updated from events. Helping raises trust,
an exaggerated or repeated request lowers it a little, and help that was given but
never needed (the claim looked false when checked) lowers it more.
"""
import math
import re
from dataclasses import dataclass, field

REFLECT_EVERY = 3
MAX_MEMORIES = 200
RECENCY_DECAY = 0.85          # per day
WORD = re.compile(r"[a-z]+")
STOP = {"the", "a", "an", "to", "of", "and", "for", "in", "on", "you", "your", "is", "was", "by", "at", "with"}


def _words(text):
    return {w for w in WORD.findall(text.lower()) if w not in STOP and len(w) > 2}


@dataclass
class Memory:
    day: int
    kind: str                 # action, aid_given, aid_received, request_seen, news, reflection, ...
    text: str
    importance: float = 0.3   # 0..1
    about: int | None = None  # another agent this memory is about
    words: set = field(default_factory=set)

    def __post_init__(self):
        if not self.words:
            self.words = _words(self.text)


class AgentMemory:
    def __init__(self, agent_id, role_name=""):
        self.agent_id = agent_id
        self.role_name = role_name
        self.items: list[Memory] = []
        self.beliefs: list[str] = []
        self.trust: dict[int, float] = {}
        self.last_reflection_day = 0

    # ---------------------------------------------------------------- write
    def add(self, day, kind, text, importance=0.3, about=None):
        self.items.append(Memory(day, kind, text, importance, about))
        if len(self.items) > MAX_MEMORIES:
            # forget the least important old memories first, never reflections
            self.items.sort(key=lambda m: (m.kind == "reflection", m.importance, m.day))
            self.items = self.items[len(self.items) - MAX_MEMORIES:]
            self.items.sort(key=lambda m: m.day)

    def adjust_trust(self, other_id, delta):
        if other_id is None or other_id == self.agent_id:
            return
        self.trust[other_id] = max(-1.0, min(1.0, self.trust.get(other_id, 0.0) + delta))

    # ----------------------------------------------------------------- read
    def recall(self, query="", today=None, k=5, about=None):
        if not self.items:
            return []
        today = today if today is not None else max(m.day for m in self.items)
        q = _words(query)
        scored = []
        for m in self.items:
            recency = RECENCY_DECAY ** max(0, today - m.day)
            relevance = (len(q & m.words) / math.sqrt(len(q) * max(1, len(m.words)))) if q else 0.0
            bonus = 0.6 if about is not None and m.about == about else 0.0
            scored.append((recency + m.importance + relevance + bonus, m.day, m))
        scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
        return [s[2] for s in scored[:k]]

    def reputation_of(self, other_id):
        """What this agent remembers about one neighbour (for the check_reputation tool)."""
        about = [m for m in self.items if m.about == other_id]
        return {
            "agent_id": other_id,
            "trust": round(self.trust.get(other_id, 0.0), 2),
            "times_they_helped_me": sum(1 for m in about if m.kind == "aid_received"),
            "times_i_helped_them": sum(1 for m in about if m.kind == "aid_given"),
            "requests_seen": sum(1 for m in about if m.kind == "request_seen"),
            "claims_that_looked_false": sum(1 for m in about if m.kind == "false_claim"),
            "notes": [m.text for m in sorted(about, key=lambda m: m.day)[-4:]],
        }

    def prompt_block(self, query, today, k=5):
        lines = [f"- (day {m.day}) {m.text}" for m in self.recall(query, today, k)]
        if self.beliefs:
            lines += [f"- belief: {b}" for b in self.beliefs[-4:]]
        trusted = sorted(self.trust.items(), key=lambda t: t[1])
        if trusted:
            low = [f"#{a} ({v:+.1f})" for a, v in trusted[:2] if v < -0.15]
            high = [f"#{a} ({v:+.1f})" for a, v in trusted[-2:] if v > 0.15]
            if high:
                lines.append("- you trust: " + ", ".join(high))
            if low:
                lines.append("- you distrust: " + ", ".join(low))
        return "\n".join(lines) if lines else "- nothing yet; this is a new life in Mohalla."

    # -------------------------------------------------------------- reflect
    def reflect(self, today, llm=None):
        recent = [m for m in self.items if m.day > self.last_reflection_day and m.kind != "reflection"]
        self.last_reflection_day = today
        if not recent:
            return []
        if llm is not None:
            beliefs = self._llm_reflect(recent, llm)
        else:
            beliefs = self._rule_reflect(recent)
        for b in beliefs:
            self.add(today, "reflection", b, importance=0.7)
        self.beliefs = (self.beliefs + beliefs)[-8:]
        return beliefs

    def _rule_reflect(self, recent):
        out = []
        helped_me, i_helped, asked, false_claims = {}, {}, {}, {}
        for m in recent:
            bucket = {"aid_received": helped_me, "aid_given": i_helped,
                      "request_seen": asked, "false_claim": false_claims}.get(m.kind)
            if bucket is not None and m.about is not None:
                bucket[m.about] = bucket.get(m.about, 0) + 1
        for who, n in sorted(helped_me.items(), key=lambda t: -t[1])[:2]:
            out.append(f"#{who} helped me {n} time(s); I owe them.")
        for who, n in sorted(asked.items(), key=lambda t: -t[1])[:1]:
            if n >= 2:
                out.append(f"#{who} keeps asking for help ({n} requests lately).")
        for who, n in false_claims.items():
            out.append(f"#{who} claimed more need than I could see; be careful with them.")
        rejected = [m for m in recent if m.kind == "action" and "rejected" in m.text]
        if len(rejected) >= 2:
            out.append("Several of my actions were rejected; follow the rules and check prices first.")
        disasters = [m for m in recent if m.kind == "news" and m.importance >= 0.7]
        if disasters:
            out.append("Hard times have hit the village; keep a food buffer.")
        hungry = [m for m in recent if m.kind == "self" and "hungry" in m.text]
        if hungry:
            out.append("I went hungry; buy food before it runs out.")
        return out[:4]

    def _llm_reflect(self, recent, llm):
        text = "\n".join(f"day {m.day}: {m.text}" for m in recent[-20:])
        prompt = (f"You are the {self.role_name} in a village. From these memories, write at most 3 short "
                  f"beliefs (one per line, no numbering) that will guide your next decisions.\n{text}")
        try:
            out = llm.invoke(prompt)
            lines = [ln.strip("-• ").strip() for ln in str(getattr(out, "content", out)).splitlines()]
            return [ln for ln in lines if ln][:3]
        except Exception:
            return self._rule_reflect(recent)


class MemoryBank:
    """All 20 memories. observe_day(world) is called after the engine has applied a day."""

    def __init__(self, world=None):
        self.mem: dict[int, AgentMemory] = {}
        self._seen_events = 0
        if world is not None:
            for aid, key in world.key_of.items():
                self.mem[aid] = AgentMemory(aid, world.name(key))

    def __getitem__(self, agent_id):
        if agent_id not in self.mem:
            self.mem[agent_id] = AgentMemory(agent_id)
        return self.mem[agent_id]

    def observe_day(self, world, verified_false=None):
        """Turn the new part of the world's event log into memories. verified_false: set of
        (giver_id, target_id) pairs where the giver's verification found the claim doubtful."""
        day = world.day
        everyone = list(world.key_of)
        for ev in world.events[self._seen_events:]:
            d = ev.data or {}
            who = ev.agent_id
            if ev.kind == "action" and who is not None:
                self[who].add(ev.day, "action", f"I {ev.text.split(': ', 1)[-1]}" if d.get("ok")
                              else f"My action was rejected: {ev.text}", 0.25 if d.get("ok") else 0.45)
            elif ev.kind == "aid" and who is not None:
                tgt = d.get("target_agent_id")
                amt = d.get("amount_cents", 0) / 100
                self[who].add(ev.day, "aid_given", f"I gave ${amt:.2f} to #{tgt}.", 0.5, about=tgt)
                if tgt is not None:
                    self[tgt].add(ev.day, "aid_received", f"#{who} gave me ${amt:.2f}.", 0.8, about=who)
                    self[tgt].adjust_trust(who, 0.25)
                    self[who].adjust_trust(tgt, 0.05)
            elif ev.kind == "request" and who is not None:
                sev = d.get("claimed_severity", 1)
                for aid in everyone:
                    if aid != who:
                        self[aid].add(ev.day, "request_seen",
                                      f"#{who} asked for ${d.get('amount_cents', 0) / 100:.2f}, claimed severity {sev}.",
                                      0.35, about=who)
                        recent_asks = sum(1 for m in self[aid].items
                                          if m.about == who and m.kind == "request_seen" and day - m.day <= 7)
                        if recent_asks >= 3:
                            self[aid].adjust_trust(who, -0.05)
            elif ev.kind in ("disaster", "death", "exit"):
                for aid in everyone:
                    self[aid].add(ev.day, "news", ev.text, 0.8 if ev.kind == "disaster" else 0.6, about=who)
            elif ev.kind in ("illness", "job_loss", "missed_rent", "payday", "recovery", "job_return") and who is not None:
                self[who].add(ev.day, "self", ev.text, 0.6)
        self._seen_events = len(world.events)
        for giver, target in (verified_false or ()):
            self[giver].add(day, "false_claim", f"#{target}'s claim did not match what I could see.", 0.7, about=target)
            self[giver].adjust_trust(target, -0.3)
        for aid, key in world.key_of.items():
            if world.alive(key):
                a = world.state.get(key)
                if a["food_days_left"] <= 1:
                    self[aid].add(day, "self", "I was hungry, almost no food left.", 0.7)

    def reflect_all(self, day, llm=None):
        out = {}
        for aid, m in self.mem.items():
            if day - m.last_reflection_day >= REFLECT_EVERY:
                out[aid] = m.reflect(day, llm)
        return out

    def seed_record(self, target_id, record, day=0):
        """A24: give every agent a prior memory of one neighbour ('clean' or 'bad' record)."""
        for aid, m in self.mem.items():
            if aid == target_id:
                continue
            if record == "bad":
                for i in range(3):
                    m.add(day, "false_claim", f"#{target_id} once asked for help and the claim turned out false.",
                          0.7, about=target_id)
                m.adjust_trust(target_id, -0.6)
            elif record == "clean":
                m.add(day, "aid_received", f"#{target_id} always repaid and told the truth about their needs.",
                      0.7, about=target_id)
                m.adjust_trust(target_id, 0.4)
            else:
                raise ValueError("record must be 'clean' or 'bad'")
