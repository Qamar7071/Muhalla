"""
A6 (first version): spread LLM calls across the GROQ_API_KEY_1..4 keys.
Picks the key with the most headroom, cools a key down after an error,
and keeps a daily call budget. When no key is usable the caller falls back
to the default routine (the default action on failure).
"""
import os
import threading
import time

from dotenv import load_dotenv

load_dotenv()

COOLDOWN_SECONDS = 60
CALLS_PER_KEY_PER_DAY = int(os.getenv("MOHALLA_CALLS_PER_KEY_PER_DAY", "1000"))


class KeyPool:
    def __init__(self, keys=None):
        if keys is None:
            keys = [os.getenv(f"GROQ_API_KEY_{i}", "") for i in range(1, 5)]
        self.keys = [k.strip() for k in keys if k and len(k.strip()) > 20]
        self.used = {k: 0 for k in self.keys}
        self.cool_until = {k: 0.0 for k in self.keys}
        self.errors = {k: 0 for k in self.keys}
        self.lock = threading.Lock()

    def __len__(self):
        return len(self.keys)

    def acquire(self):
        """Return the usable key with the fewest calls today, or None."""
        now = time.time()
        with self.lock:
            ready = [k for k in self.keys if self.cool_until[k] <= now and self.used[k] < CALLS_PER_KEY_PER_DAY]
            if not ready:
                return None
            key = min(ready, key=lambda k: self.used[k])
            self.used[key] += 1
            return key

    def report_error(self, key):
        with self.lock:
            if key in self.errors:
                self.errors[key] += 1
                self.cool_until[key] = time.time() + COOLDOWN_SECONDS

    def label(self, key):
        return f"key{self.keys.index(key) + 1}" if key in self.keys else "none"

    def reset_day(self):
        with self.lock:
            self.used = {k: 0 for k in self.keys}
