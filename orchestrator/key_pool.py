"""
A6: spread LLM calls across the GROQ_API_KEY_1..4 keys without hitting limits.

- Most-headroom selection: every key has per-minute request and token windows and
  a daily request and token count. acquire() picks the key with the largest share
  of its limits still free.
- Cooldown on errors with exponential backoff (60 s, 120 s, ... capped at 10 min);
  a 429 that names a retry time uses that instead.
- Per-key limits and a pool-wide daily token budget (the token budget). When the
  budget is spent, or no key is free, acquire() returns None and the caller uses
  the default routine for that agent (the default action on failure).
- Timeouts are set on the client (MOHALLA_LLM_TIMEOUT, see agents/llm.py).

Limits are PLACEHOLDERS until the real Groq limits for the 4 keys are measured
(open decision). Override them with environment variables.
"""
import os
import re
import threading
import time
from collections import deque

from dotenv import load_dotenv

load_dotenv()


def _env_int(name, default):
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


COOLDOWN_SECONDS = 60
MAX_COOLDOWN_SECONDS = 600
CALLS_PER_KEY_PER_DAY = _env_int("MOHALLA_CALLS_PER_KEY_PER_DAY", 1000)
CALLS_PER_KEY_PER_MINUTE = _env_int("MOHALLA_CALLS_PER_KEY_PER_MINUTE", 30)
TOKENS_PER_KEY_PER_MINUTE = _env_int("MOHALLA_TOKENS_PER_KEY_PER_MINUTE", 8000)
TOKENS_PER_KEY_PER_DAY = _env_int("MOHALLA_TOKENS_PER_KEY_PER_DAY", 200_000)
DAILY_TOKEN_BUDGET = _env_int("MOHALLA_DAILY_TOKEN_BUDGET", 600_000)   # whole pool, one simulated day
EST_TOKENS_PER_CALL = 2500
WAIT_SECONDS = float(os.getenv("MOHALLA_KEY_WAIT_SECONDS", "20"))   # wait this long for a per-minute window
RETRY_AFTER = re.compile(r"try again in ([0-9.]+)\s*(ms|s|m)", re.I)


class KeyPool:
    def __init__(self, keys=None, clock=time.time, limits=None, wait_seconds=None, sleep=time.sleep):
        if keys is None:
            keys = [os.getenv(f"GROQ_API_KEY_{i}", "") for i in range(1, 5)]
        self.keys = [k.strip() for k in keys if k and len(k.strip()) > 20]
        self.clock = clock
        self.sleep = sleep
        self.wait_seconds = WAIT_SECONDS if wait_seconds is None else wait_seconds
        lim = {"rpm": CALLS_PER_KEY_PER_MINUTE, "tpm": TOKENS_PER_KEY_PER_MINUTE, "rpd": CALLS_PER_KEY_PER_DAY,
               "tpd": TOKENS_PER_KEY_PER_DAY, "budget": DAILY_TOKEN_BUDGET, "est": EST_TOKENS_PER_CALL}
        lim.update(limits or {})
        self.limits = lim
        self._real_day = time.strftime("%Y-%m-%d", time.gmtime(clock()))
        self.used = {k: 0 for k in self.keys}                 # requests today
        self.tokens = {k: 0 for k in self.keys}               # tokens today
        self.minute_calls = {k: deque() for k in self.keys}   # timestamps
        self.minute_tokens = {k: deque() for k in self.keys}  # (timestamp, tokens)
        self.cool_until = {k: 0.0 for k in self.keys}
        self.errors = {k: 0 for k in self.keys}
        self.streak = {k: 0 for k in self.keys}
        self.budget_used = 0
        self.refused = 0
        self.lock = threading.Lock()

    def __len__(self):
        return len(self.keys)

    # ------------------------------------------------------------- choose
    def _prune(self, k, now):
        while self.minute_calls[k] and now - self.minute_calls[k][0] >= 60:
            self.minute_calls[k].popleft()
        while self.minute_tokens[k] and now - self.minute_tokens[k][0][0] >= 60:
            self.minute_tokens[k].popleft()

    def headroom(self, k, now=None):
        """0..1: the tightest of the four limits, as a share still free."""
        now = now or self.clock()
        self._prune(k, now)
        minute_tok = sum(t for _, t in self.minute_tokens[k])
        L = self.limits
        shares = [
            1 - len(self.minute_calls[k]) / L["rpm"],
            1 - (minute_tok + L["est"]) / L["tpm"],
            1 - self.used[k] / L["rpd"],
            1 - (self.tokens[k] + L["est"]) / L["tpd"],
        ]
        return min(shares)

    def _try_acquire(self):
        now = self.clock()
        with self.lock:
            self._roll_real_day()
            if self.budget_used + self.limits["est"] > self.limits["budget"]:
                return None, False                  # budget spent: waiting will not help
            ready = [(self.headroom(k, now), k) for k in self.keys if self.cool_until[k] <= now]
            ready = [(h, k) for h, k in ready if h > 0]
            if not ready:
                return None, True
            _, key = max(ready, key=lambda t: (t[0], -self.used[t[1]]))
            self.used[key] += 1
            self.minute_calls[key].append(now)
            return key, False

    def acquire(self, wait_seconds=None):
        """Return the usable key with the most headroom. When every key is at a per-minute limit
        or cooling down, wait up to wait_seconds for one to free up; otherwise None."""
        wait = self.wait_seconds if wait_seconds is None else wait_seconds
        deadline = self.clock() + wait
        while True:
            key, retry = self._try_acquire()
            if key is not None:
                return key
            if not retry or self.clock() >= deadline or not self.keys:
                with self.lock:
                    self.refused += 1
                return None
            self.sleep(0.5)

    # ------------------------------------------------------------- report
    def record_usage(self, key, tokens):
        if key not in self.tokens:
            return
        now = self.clock()
        with self.lock:
            self.tokens[key] += tokens
            self.minute_tokens[key].append((now, tokens))
            self.budget_used += tokens
            self.streak[key] = 0

    def report_error(self, key, error=None):
        with self.lock:
            if key not in self.errors:
                return
            self.errors[key] += 1
            self.streak[key] += 1
            wait = min(MAX_COOLDOWN_SECONDS, COOLDOWN_SECONDS * 2 ** (self.streak[key] - 1))
            m = RETRY_AFTER.search(str(error or ""))
            if m:
                n, unit = float(m.group(1)), m.group(2).lower()
                wait = n / 1000 if unit == "ms" else n * 60 if unit == "m" else n
                wait = max(1.0, wait)
            self.cool_until[key] = self.clock() + wait

    @classmethod
    def unlimited(cls, keys):
        """A pool without rate limits, for the fake model in tests and dry runs."""
        big = 10 ** 12
        return cls(keys=keys, limits={"rpm": big, "tpm": big, "rpd": big, "tpd": big, "budget": big}, wait_seconds=0)

    def label(self, key):
        return f"key{self.keys.index(key) + 1}" if key in self.keys else "none"

    def reset_day(self):
        """A new SIMULATED day: the simulation's own token budget starts again.
        Groq's per-key daily counters follow the real calendar day (see _roll_real_day)."""
        with self.lock:
            self.budget_used = 0

    def _roll_real_day(self):
        today = time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        if today != self._real_day:
            self._real_day = today
            self.used = {k: 0 for k in self.keys}
            self.tokens = {k: 0 for k in self.keys}

    def stats(self):
        with self.lock:
            return {
                "keys": len(self.keys), "budget_used": self.budget_used, "budget": self.limits["budget"],
                "refused": self.refused,
                "per_key": {self.label(k): {"calls": self.used[k], "tokens": self.tokens[k], "errors": self.errors[k],
                                            "cooling": self.cool_until[k] > self.clock()} for k in self.keys},
            }
