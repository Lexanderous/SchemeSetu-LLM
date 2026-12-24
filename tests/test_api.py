def test_health_and_catalogue(client):
    assert client.get("/healthz").json()["status"] == "ok"
    ready = client.get("/readyz").json()
    assert ready["active_rule_sets"] == 18
    schemes = client.get("/api/v1/schemes").json()
    assert len(schemes) == 18
    detail = client.get("/api/v1/schemes/pm_kisan").json()
    assert detail["active_rule"]["scheme_id"] == "pm_kisan"
    assert client.get("/").status_code == 200


def test_eligibility_and_certificate(client):
    profile = {"age": 67, "gender": "female", "marital_status": "widowed", "is_bpl": True, "residence": "rural"}
    out = client.post("/api/v1/eligibility", json={"profile": profile}).json()
    by_id = {r["scheme_id"]: r for r in out["results"]}
    assert by_id["ignoaps"]["verdict"] == "eligible"
    assert by_id["ignwps"]["verdict"] == "eligible"
    assert by_id["pm_jay"]["verdict"] == "eligible"
    assert by_id["atal_pension"]["verdict"] == "not_eligible"
    cert = by_id["ignoaps"]["certificate"]
    assert client.post("/api/v1/certificates/verify", json={"certificate": cert}).json()["valid"]
    forged = {**cert, "facts": {**cert["facts"], "age": 30}}
    assert not client.post("/api/v1/certificates/verify", json={"certificate": forged}).json()["valid"]


def test_invalid_profile_is_rejected(client):
    r = client.post("/api/v1/eligibility", json={"profile": {"gender": "robot"}})
    assert r.status_code == 422


def test_interview_flow(client):
    state = client.post("/api/v1/interview").json()
    sid = state["session_id"]
    answers = {
        "age": 30,
        "gender": "male",
        "residence": "urban",
        "annual_income": 400000,
        "social_category": "general",
        "occupation": "salaried",
        "land_holding_hectares": 0,
        "is_bpl": False,
        "disability_percent": 0,
        "marital_status": "married",
        "is_pregnant": False,
        "num_children": 1,
        "has_girl_child_under_10": True,
        "is_income_taxpayer": True,
        "is_govt_employee": False,
        "is_epfo_member": True,
        "has_bank_account": True,
        "has_pucca_house": True,
        "has_lpg_connection": True,
        "education_level": "graduate",
        "is_starting_new_enterprise": False,
    }
    steps = 0
    while not state["done"]:
        q = state["next_question"]["field"]
        state = client.post(f"/api/v1/interview/{sid}/answer", json={"field": q, "value": answers[q]}).json()
        steps += 1
        assert steps <= 21
    verdicts = {r["scheme_id"]: r["verdict"] for r in state["results"]}
    assert "needs_more_info" not in verdicts.values()
    assert verdicts["sukanya_samriddhi"] == "eligible"
    assert verdicts["atal_pension"] == "not_eligible"


def test_search(client):
    hits = client.get("/api/v1/search", params={"q": "pension for widows", "k": 3}).json()
    assert len(hits) == 3
    assert any(h["scheme_id"] == "ignwps" for h in hits)


def test_extract_and_review_workflow(client):
    r = client.post("/api/v1/extract", json={"scheme_id": "pmjjby", "extractor": "pattern"})
    assert r.status_code == 401
    headers = {"X-API-Key": "secret"}
    r = client.post("/api/v1/extract", json={"scheme_id": "pmjjby", "extractor": "pattern"}, headers=headers).json()
    assert r["status"] == "auto_approved"
    rid = r["rule_version_id"]
    assert client.get("/api/v1/review").status_code == 401  # unapproved rules are not public
    queue = client.get("/api/v1/review", headers=headers).json()
    assert any(item["id"] == rid for item in queue)
    out = client.post(f"/api/v1/review/{rid}", json={"action": "approve"}, headers=headers).json()
    assert out["status"] == "approved"
    assert client.post(f"/api/v1/review/{rid}", json={"action": "approve"}, headers=headers).status_code == 409
    r = client.post("/api/v1/extract", json={"scheme_id": "pmjjby", "extractor": "llm"}, headers=headers)
    assert r.status_code == 400  # no LLM backend configured in tests


def test_metrics(client):
    client.post("/api/v1/eligibility", json={"profile": {"age": 30}})
    body = client.get("/metrics").text
    assert "schemesetu_verdicts_total" in body
    assert "schemesetu_audited_decisions" in body
