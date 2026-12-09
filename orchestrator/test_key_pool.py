from orchestrator.key_pool import KeyPool


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def pool(limits=None, n=2):
    c = Clock()
    p = KeyPool(keys=[f"key-{i}-" + "x" * 30 for i in range(n)], clock=c, wait_seconds=0,
                limits={"rpm": 3, "tpm": 100_000, "rpd": 100, "tpd": 1_000_000, "budget": 1_000_000, "est": 10,
                        **(limits or {})})
    return p, c


def test_most_headroom_spreads_calls():
    p, _ = pool()
    keys = [p.acquire() for _ in range(4)]
    assert keys.count(p.keys[0]) == 2 and keys.count(p.keys[1]) == 2


def test_per_minute_limit_then_window_frees():
    p, c = pool()
    for _ in range(6):
        assert p.acquire() is not None
    assert p.acquire() is None and p.refused == 1
    c.t += 61
    assert p.acquire() is not None


def test_cooldown_backoff_and_retry_after():
    p, c = pool(n=1)
    k = p.acquire()
    p.report_error(k)
    assert p.acquire() is None
    c.t += 61
    assert p.acquire() == k
    p.report_error(k)
    p.report_error(k)                    # streak 2 -> 120 s
    c.t += 61
    assert p.acquire() is None
    p.report_error(k, "Rate limit reached. Please try again in 2.5s")
    c.t += 3
    assert p.acquire() == k


def test_token_budget_refuses_when_spent():
    p, _ = pool(limits={"budget": 1000, "rpm": 100})
    k = p.acquire()
    p.record_usage(k, 995)
    assert p.acquire() is None
    p.reset_day()
    assert p.acquire() is not None
    assert p.stats()["per_key"]["key1"]["tokens"] == 995


def test_wait_for_a_free_window():
    c = Clock()
    p = KeyPool(keys=["k" * 30], clock=c, wait_seconds=60, sleep=lambda s: setattr(c, "t", c.t + 30),
                limits={"rpm": 1, "est": 1})
    assert p.acquire() is not None
    assert p.acquire() is not None          # waited ~60 s for the minute window
