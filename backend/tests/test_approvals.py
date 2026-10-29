"""The compliance invariant: no client-facing output without adviser approval."""


def _make_plan(api, persona):
    c = api.post("/api/clients", json={"input": persona["input"], "persona_id": persona["id"]}).json()
    p = api.post("/api/plans", json={"client_id": c["id"]}).json()
    return c, p


def test_unapproved_plan_not_visible_to_client(api, personas):
    c, p = _make_plan(api, personas["pune_couple"])
    assert p["status"] == "PENDING_REVIEW"
    r = api.get(f"/api/client-preview/{c['id']}")
    assert r.status_code == 404


def test_copilot_cannot_approve(api, personas):
    _, p = _make_plan(api, personas["bengaluru_graduate"])
    r = api.post(f"/api/plans/{p['id']}/approve", json={"actor": "copilot", "acknowledge_flags": True})
    assert r.status_code == 409


def test_flags_must_be_acknowledged(api, personas):
    _, p = _make_plan(api, personas["mumbai_fno_trader"])
    r = api.post(f"/api/plans/{p['id']}/approve", json={"actor": "Adviser A"})
    assert r.status_code == 409 and "acknowledg" in r.json()["detail"]


def test_approve_then_visible_then_edit_hides(api, personas):
    c, p = _make_plan(api, personas["pune_couple"])
    r = api.post(f"/api/plans/{p['id']}/approve", json={"actor": "Adviser A", "acknowledge_flags": True})
    assert r.status_code == 200 and r.json()["status"] == "APPROVED"
    prev = api.get(f"/api/client-preview/{c['id']}")
    assert prev.status_code == 200 and prev.json()["version"] == 1
    # adviser edit after approval -> new version, back to review, client can no longer see it
    alt = api.get("/api/funds/shortlist").json()["equity_flexi"][1]["scheme_code"]
    e = api.post(f"/api/plans/{p['id']}/edit", json={"actor": "Adviser A", "fund_overrides": {"equity_flexi": alt}})
    assert e.status_code == 200 and e.json()["status"] == "PENDING_REVIEW" and e.json()["current_version"] == 2
    assert any(d["change"] == "fund" for d in e.json()["diff"])
    assert api.get(f"/api/client-preview/{c['id']}").status_code == 404


def test_rejected_plan_never_visible(api, personas):
    c, p = _make_plan(api, personas["surat_business_owner"])
    api.post(f"/api/plans/{p['id']}/reject", json={"actor": "Adviser A", "comment": "re-scope goals"})
    assert api.get(f"/api/client-preview/{c['id']}").status_code == 404


def test_audit_log_records_lifecycle(api, personas):
    _, p = _make_plan(api, personas["chennai_retiree"])
    actions = {a["action"] for a in api.get("/api/audit", params={"entity_id": str(p["id"])}).json()}
    assert {"plan.generate", "plan.submit", "guardrail.suitability_flag"} <= actions


def test_regular_plan_override_blocks_approval(api, personas):
    _, p = _make_plan(api, personas["patna_doctor"])
    # 133782 = Kotak Corporate Bond Fund - Regular Plan - Growth in the AMFI NAVAll snapshot
    e = api.post(f"/api/plans/{p['id']}/edit", json={"actor": "Adviser A", "fund_overrides": {"debt_core": 133782}}).json()
    assert any(f["code"] == "REGULAR_PLAN_SELECTED" for f in e["plan"]["suitability_flags"])
    r = api.post(f"/api/plans/{p['id']}/approve", json={"actor": "Adviser A", "acknowledge_flags": True})
    assert r.status_code == 409 and "REGULAR_PLAN_SELECTED" in r.json()["detail"]


def test_senior_small_cap_request_refused_in_plan(api, personas):
    _, p = _make_plan(api, personas["chennai_retiree"])
    reqs = [r for r in p["plan"]["requests"] if "small-cap" in r["request"]]
    assert reqs and all(r["blocked"] for r in reqs)
    assert not any(ln["sleeve"] in ("equity_small", "equity_mid") for ln in p["plan"]["portfolio"])
