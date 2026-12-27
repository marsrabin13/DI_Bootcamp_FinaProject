import json
import pytest
from fastapi.testclient import TestClient
from bidscope.api.main import create_app
from conftest import settings


@pytest.fixture(scope="module")
def c():
    with TestClient(create_app(settings(), llm=None)) as x: yield x


def ok(r): assert r.status_code == 200, r.text; return r.json()


def test_service(c): assert ok(c.get("/health"))["status"] == "ok"; r = ok(c.get("/ready")); assert r["contracts"] == 10990 and r["llm"] is None; assert c.get("/", follow_redirects=False).headers["location"] == "/docs"


def test_every_documented_example_runs(c):
    spec = ok(c.get("/openapi.json")); ran = 0
    for path, ops in spec["paths"].items():
        for op in ops.values(): assert op.get("summary") and op.get("tags"), path
        if "post" in ops:
            name = ops["post"]["requestBody"]["content"]["application/json"]["schema"]["$ref"].split("/")[-1]
            for e in spec["components"]["schemas"][name]["examples"]: ok(c.post(path, json=e)); ran += 1
    assert ran >= 14


def test_classify(c): r = ok(c.post("/v1/tenders/classify", json={"text": "Construction of a covered court in Barangay Lahug"})); assert r["work_type"] == "BUILDING" and r["inference_ms"] < 1000


def test_archived_wording_everywhere(c):
    for r in (c.post("/v1/tenders/search", json={"limit": 2}), c.get("/v1/tenders/25HG0006"), c.post("/v1/assessments/bid", json={"contract_id": "25HG0006"}), c.get("/v1/partners", params={"contract_id": "25HG0006"}), c.get("/v1/metadata"), c.post("/v1/agent/ask", json={"question": "Should Sinag bid on 25HG0006?"})): assert "already awarded" in json.dumps(ok(r))


def test_assess_overrides_and_null(c):
    a = lambda p: ok(c.post("/v1/assessments/bid", json={"contract_id": "25HA0014", "company": "SYN-CO-01", "profile": p}))["data"]
    assert a({"pcab_valid_until": None})["recommendation"] == "REVIEW_REQUIRED" and a({"pcab_valid_until": "2020-01-01"})["recommendation"] == "DO_NOT_PURSUE" and a({"disclosures_filed": True})["recommendation"] == "PURSUE"


def test_screen_and_partners(c):
    d = ok(c.post("/v1/integrity/screen", json={"company": "Habagat Builders"})); assert d["data"]["path"][0]["from"] == "Person A (FICTIONAL)" and d["data_mode"] == "SYNTHETIC"
    assert len(ok(c.get("/v1/partners", params={"contract_id": "25HG0006", "limit": 3}))["data"]["partners"]) == 3


@pytest.mark.parametrize("m,p,k,code,name", [("get", "/v1/tenders/99ZZ9999", {}, 404, "not_found"), ("get", "/nope", {}, 404, "not_found"), ("get", "/v1/tenders/classify", {}, 404, "not_found"), ("post", "/v1/tenders/classify", {"json": {}}, 422, "invalid_request"), ("post", "/v1/tenders/classify", {"json": {"text": "x" * 2001}}, 422, "invalid_request"),
    ("post", "/v1/tenders/search", {"json": {"typo": 1}}, 422, "invalid_request"), ("post", "/v1/assessments/bid", {"json": {}}, 400, "bad_request"), ("post", "/v1/assessments/bid", {"json": {"contract_id": "25HG0006", "partner": "Nobody"}}, 404, "not_found"), ("post", "/v1/assessments/bid", {"json": {"contract_id": "25HG0006", "abc": -1}}, 422, "invalid_request"), ("post", "/v1/tenders/search", {"content": "{bad"}, 422, "invalid_request"), ("delete", "/v1/metadata", {}, 405, "method_not_allowed")])
def test_errors(c, m, p, k, code, name): r = getattr(c, m)(p, **k); assert r.status_code == code; e = r.json()["error"]; assert e["code"] == name and e["message"] and e["request_id"] == r.headers["X-Request-ID"]


def test_request_id(c): assert c.get("/health", headers={"X-Request-ID": "my-request-1"}).headers["X-Request-ID"] == "my-request-1"; assert c.get("/health", headers={"X-Request-ID": "bad id!"}).headers["X-Request-ID"] != "bad id!"


def test_api_key():
    with TestClient(create_app(settings(api_key="s3cret"), llm=None)) as c:
        assert c.get("/health").status_code == 200 and c.get("/v1/metadata").status_code == 401 and c.get("/v1/metadata", headers={"X-API-Key": "no"}).status_code == 401 and c.get("/v1/metadata", headers={"X-API-Key": "s3cret"}).status_code == 200


def test_llm_rate_limit():
    from langchain_core.messages import AIMessage
    from bidscope.llm import LLM
    class Chat:
        def bind_tools(self, *a, **k): return self
        def invoke(self, m): return AIMessage("Hello.")
    with TestClient(create_app(settings(), llm=LLM(Chat(), "stub"), llm_per_minute=2)) as c: s = [c.post("/v1/agent/ask", json={"question": "hello there"}).status_code for _ in range(3)]; assert s == [200, 200, 429]


def test_agent_graph(c): r = ok(c.get("/v1/agent/graph")); assert "graph" in r["mermaid"] and any(e["to"] == "check" for e in r["edges"])


def test_empty_profile_is_not_sinag(c):
    for body in ({"contract_id": "25HA0014", "profile": {}}, {"contract_id": "25HA0014", "profile": {"name": "Mine"}}): d = ok(c.post("/v1/assessments/bid", json=body)); assert d["data"]["recommendation"] == "REVIEW_REQUIRED" and all(r["state"] == "UNKNOWN" for r in d["data"]["rules"]) and "Sinag" not in json.dumps(d)
    r = ok(c.post("/v1/agent/ask", json={"question": "Should we bid on 25HA0014?", "profile": {}})); assert "REVIEW_REQUIRED" in r["answer"] and "Sinag" not in json.dumps(r)


def test_conflicts_and_broken_json(c):
    assert c.post("/v1/assessments/bid", json={"contract_id": "25HA0014", "description": "A road", "abc": 1e6}).status_code == 400 and c.post("/v1/tenders/search", json={"min_cost": 5, "max_cost": 1}).status_code == 400
    assert c.post("/v1/tenders/search", content="{bad").json()["error"]["details"][0]["field"] == "body"
