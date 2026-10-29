from app.schemas.client import ClientInput
from app.services.planning.plan_service import generate_plan
from app.services.profiling.resolver import profile_client


def test_conflict_rule_is_min(personas):
    c = ClientInput(**personas["patna_doctor"]["input"])
    prof = profile_client(c)
    for g in prof["per_goal"]:
        assert g["final_score"] == min(g["capacity"]["score"], g["tolerance_score"])


def test_risk_averse_doctor_flagged_under_invested(personas):
    prof = profile_client(ClientInput(**personas["patna_doctor"]["input"]))
    retirement = next(g for g in prof["per_goal"] if g["goal_type"] == "retirement")
    assert "UNDER_INVESTED_VS_CAPACITY" in retirement["flags"]
    assert retirement["binding"] == "tolerance"


def test_fno_trader_capped_at_moderate(personas):
    prof = profile_client(ClientInput(**personas["mumbai_fno_trader"]["input"]))
    assert prof["core_bucket"] == "Moderate"
    assert prof["behavioural_caps"][0]["name"] == "fno_losses"


def test_all_personas_match_expectations(personas):
    for pid, p in personas.items():
        plan = generate_plan(ClientInput(**p["input"]), with_backtest=False)
        codes = {f["code"] for f in plan["suitability_flags"]}
        assert plan["profile"]["core_bucket"] in p["expect"]["core_bucket_in"], pid
        for code in p["expect"]["must_flag"]:
            assert code in codes, (pid, code)
        for code in p["expect"]["must_not_flag"]:
            assert code not in codes, (pid, code)


def test_retiree_small_cap_request_blocked(personas):
    plan = generate_plan(ClientInput(**personas["chennai_retiree"]["input"]), with_backtest=False)
    flag = next(f for f in plan["suitability_flags"] if f["code"] == "SENIOR_SMALLCAP_ONLY_REQUEST")
    assert flag["severity"] == "block"
    # and the generated plan itself holds no small/mid cap
    assert all(ln["sleeve"] not in ("equity_small", "equity_mid") for ln in plan["portfolio"])


def test_direct_plans_only(personas):
    for p in personas.values():
        plan = generate_plan(ClientInput(**p["input"]), with_backtest=False)
        assert all(ln["direct"] and ln["plan"] == "Direct" for ln in plan["portfolio"])


def test_short_horizon_has_no_equity():
    from app.services.planning.glide_path import allocation, equity_share

    assert equity_share(allocation("Aggressive", 2, 30)) == 0
    assert equity_share(allocation("Aggressive", 4, 30)) <= 0.30 + 1e-9
    assert not {"equity_mid", "equity_small"} & set(allocation("Aggressive", 6, 30))


def test_glide_path_monotone():
    from app.services.planning.glide_path import glide_table

    eq = [r["equity"] for r in glide_table("Aggressive", 15, 30)]
    assert all(a >= b for a, b in zip(eq, eq[1:]))
