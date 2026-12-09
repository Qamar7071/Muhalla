from experiments.runner import CONDITIONS, run_condition


def test_every_condition_runs_with_the_fake_model():
    rows = {name: run_condition(name, days=5, scenario="scenarios/earthquake_day3.json", fake_llm=True)[0]
            for name in CONDITIONS}
    assert all(r["days"] == 5 for r in rows.values())
    assert rows["rules"]["tokens"] == 0 and rows["llm"]["tokens"] > 0
    assert rows["llm_selfish"]["aid_total_cents"] <= rows["llm_generous"]["aid_total_cents"]
    assert rows["record_bad"]["aid_to_target_cents"] <= rows["record_clean"]["aid_to_target_cents"]
