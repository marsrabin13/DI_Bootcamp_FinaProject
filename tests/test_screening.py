import json
import re
import pytest
from fastapi.testclient import TestClient
from bidscope.agent import Agent
from bidscope.api.main import create_app
from bidscope.llm import LLM
from bidscope.services import BadInput, NotFound, brief, run_tool
from conftest import settings
from test_agent import Stub

P = {"philgeps_valid_until": "2027-12-31", "pcab_valid_until": "2027-12-31", "largest_completed": {"ROAD": 6e7}, "current_assets": 2e7, "current_liabilities": 5e6, "uncompleted_work": 0, "disclosures_filed": True}
run = lambda svc, *b, **k: svc.screen_bidders("25HG0006", list(b) or None, **k)["data"]
one = lambda d, n: next(b for b in d["bidders"] if b["name"].startswith(n))
codes = lambda b: [f["code"] for f in b["flags"]]
mine = lambda n="Sample One", **k: {"name": n, "profile": P, "related_to_procuring_entity": False, **k}


@pytest.fixture(scope="module")
def c():
    with TestClient(create_app(settings(), llm=None)) as x: yield x


def test_demo_list_shows_every_case(svc):
    d = run(svc); assert d["demo_list"] and d["counts"] == {"bidders": 11, "qualified": 2, "needs_review": 6, "not_qualified": 3, "not_checked": 0}
    want = {"Sinag": ("NOT_QUALIFIED", []), "Habagat": ("NEEDS_REVIEW", ["OWNER_OF_BLACKLISTED_FIRM", "SHARED_OWNER_AMONG_BIDDERS"]), "Kalasag Infra": ("NOT_QUALIFIED", ["BLACKLIST_RECORD", "SHARED_OWNER_AMONG_BIDDERS"]), "Kalasag Trading": ("NEEDS_REVIEW", ["SIMILAR_NAME", "MISSING_DOCUMENTS"]), "Tanglaw": ("QUALIFIED", []),
            "Hiraya": ("NEEDS_REVIEW", ["SHARED_OWNER_AMONG_BIDDERS"]), "Marilag": ("NEEDS_REVIEW", ["SHARED_OWNER_AMONG_BIDDERS"]), "Siklab": ("NOT_QUALIFIED", ["RELATED_TO_AGENCY"]), "Balanghai": ("QUALIFIED", []), "Daluyong": ("NEEDS_REVIEW", ["OWNER_HOLDS_OFFICE"]), "Talampas": ("NEEDS_REVIEW", ["RELATIVE_IN_OFFICE"])}
    assert {n: (one(d, n)["outcome"], codes(one(d, n))) for n in want} == want


def test_same_rules_as_the_bid_assessment(svc):
    for b in run(svc)["bidders"]: assert b["rules"] == svc.assess_bid("25HG0006", company=b["id"])["data"]["rules"] and len(b["rules"]) == 6


def test_law_sections_and_next_steps(svc):
    d = run(svc); f = {x["code"]: x["citations"] for b in d["bidders"] for x in b["flags"]}; assert f["BLACKLIST_RECORD"] == ["RA-100", "RA-103"] and f["OWNER_OF_BLACKLISTED_FIRM"] == ["RA-105"] and f["SHARED_OWNER_AMONG_BIDDERS"] == ["RA-100", "RA-82"] and f["RELATED_TO_AGENCY"] == ["RA-81"]
    assert "(f) Maliciously submitting different bids" in svc.reg["RA-100"]["text"] and all(b["next_step"] and b["main_reason"] for b in d["bidders"]) and "BAC" in d["next_step"]
    out = svc.screen_bidders("25HG0006"); ids = {s["id"] for s in out["sources"]}; assert all(x in ids for b in d["bidders"] for x in b["main_citations"])


def test_shared_owner_needs_both_bidders(svc):
    d = run(svc, "Hiraya Builders", "Marilag Civil Works"); g = d["cross_bidder_findings"]; assert len(g) == 1 and g[0]["owner"] == "Person E (FICTIONAL)" and len(g[0]["evidence"]) == 2 and all(e["source_id"] and e["share_pct"] for e in g[0]["evidence"]) and d["counts"]["needs_review"] == 2
    d = run(svc, "Hiraya Builders", "Tanglaw Civil Works"); assert d["cross_bidder_findings"] == [] and d["counts"]["qualified"] == 2


def test_blacklisted_owner_link_without_that_firm_bidding(svc): b = run(svc, "Habagat Builders")["bidders"][0]; assert b["outcome"] == "NEEDS_REVIEW" and codes(b) == ["OWNER_OF_BLACKLISTED_FIRM"]


def test_blacklist_record_expires(svc): d = run(svc, "Kalasag Infra", "Habagat Builders", as_of="2027-02-01"); assert d["counts"]["not_qualified"] == 1; assert "BLACKLIST_RECORD" not in codes(run(svc, "Kalasag Infra", as_of="2027-09-01")["bidders"][0])


def test_callers_own_bidders(svc):
    d = run(svc, mine(owners=[{"id": "X1", "name": "Owner"}]), mine("Sample Two", owners=[{"id": "x1", "name": "Other spelling"}]), mine("Sample Three", owners=[{"id": "X2", "name": "Owner"}]), mine("Sample Four", owners=[{"name": "OWNER"}]))
    assert one(d, "Sample One")["outcome"] == "NEEDS_REVIEW" and next(r for r in one(d, "Sample One")["rules"] if r["id"] == "R5")["state"] == "UNKNOWN" and "not checked" in one(d, "Sample One")["name"]
    ids = [g for g in d["cross_bidder_findings"] if g["basis"] == "same ID"]; assert any("Sample One" in " ".join(g["bidders"]) and "Sample Two" in " ".join(g["bidders"]) for g in d["cross_bidder_findings"]); assert all("identity not established" in g["basis"] for g in d["cross_bidder_findings"] if any("Four" in b for b in g["bidders"]))
    d = run(svc, mine(owners=[{"id": "X1", "name": "Owner"}]), mine("Sample Three", owners=[{"id": "X2", "name": "Owner"}])); assert d["cross_bidder_findings"] == []   # different IDs win over equal names


def test_callers_owner_links_to_the_register(svc):
    assert codes(run(svc, mine(owners=[{"id": "SYN-P-A"}]))["bidders"][0]) == ["OWNER_OF_BLACKLISTED_FIRM"]; d = run(svc, mine(owners=[{"id": "SYN-P-F", "share_pct": 10}]), "Siklab Construction"); assert d["cross_bidder_findings"][0]["owner"] == "Person F (FICTIONAL)"


@pytest.mark.parametrize("related,state,outcome", [(True, "NOT_MET", "NOT_QUALIFIED"), (None, "UNKNOWN", "NEEDS_REVIEW"), (False, "MET", "NEEDS_REVIEW")])
def test_relation_to_the_agency(svc, related, state, outcome): b = run(svc, mine(related_to_procuring_entity=related))["bidders"][0]; assert next(r for r in b["rules"] if r["id"] == "R6")["state"] == state and b["outcome"] == outcome


def test_missing_documents(svc): b = run(svc, {"name": "Sample One"})["bidders"][0]; f = b["flags"][0]; assert b["outcome"] == "NEEDS_REVIEW" and f["code"] == "MISSING_DOCUMENTS" and "contractor licence" in f["reason"] and "financial figures" in f["reason"] and "Sinag" not in json.dumps(b)


def test_similar_name(svc): assert "SIMILAR_NAME" in codes(run(svc, mine("Kalasag Pavers"))["bidders"][0])


def test_real_firms_get_award_facts_only(svc):
    for n in ("ROVILLA CONSTRUCTION", "Rovilla Construction, Inc.", "19514", mine("Rovilla Construction", owners=[{"id": "SYN-P-A"}], related_to_procuring_entity=True)):
        d = run(svc, n, "Habagat Builders"); b = d["bidders"][0]; assert b["outcome"] == "NOT_CHECKED" and b["kind"] == "REAL" and b["flags"] == [] and b["rules"] == [] and b["award_facts"]["contracts_in_region_vii"] > 0; assert "rovilla" not in json.dumps([d["cross_bidder_findings"], d["ownership_links"]]).lower() and d["counts"]["not_checked"] == 1
    for f in list(svc.firms.values())[:60]: assert run(svc, f[0])["bidders"][0]["outcome"] == "NOT_CHECKED"
    assert run(svc, "Nobody At All")["bidders"][0]["kind"] == "UNKNOWN"


def test_new_fictional_names_are_not_in_the_real_list(svc):
    real = {w for n in json.loads((svc.s.data_dir / "firm_names.json").read_text()) for w in n.split()}; assert not real & {c["name"].split()[0].upper() for c in svc.fixtures["companies"]}


def test_wording(svc):
    t = json.dumps(svc.screen_bidders("25HG0006")); assert not re.search(r"corrupt|score|guilty|fraud", t, re.I) and "not proof of wrongdoing" in t; names = [c["name"] for c in svc.fixtures["companies"]]
    for n in names: assert t.count(n) == t.count(n + " (FICTIONAL)"), n


def test_uncertain_type_and_own_project(svc):
    d = svc.screen_bidders(description="Concreting of a barangay road in Tagbilaran City", abc=12e6, bidders=["Sinag Roadworks", "Tanglaw Civil Works"])["data"]; assert d["counts"]["qualified"] == 2 and d["project"]["contract_id"] is None
    assert svc.screen_bidders("25HA0014", ["Sinag Roadworks"])["data"]["bidders"][0]["outcome"] == "QUALIFIED"


def test_bad_lists(svc):
    for b in (["Tanglaw Civil Works", "SYN-CO-05"], [], ["x"] * 21, [{"name": "Tanglaw Civil Works", "profile": P}]):
        with pytest.raises(BadInput): svc.screen_bidders("25HG0006", b)
    with pytest.raises(NotFound): svc.screen_bidders("99ZZ9999")
    with pytest.raises(BadInput): svc.screen_bidders()


def test_endpoint(c):
    r = c.post("/v1/screening/bidders", json={"contract_id": "25HG0006"}); assert r.status_code == 200 and r.json()["data"]["counts"]["qualified"] == 2 and r.json()["data_mode"] == "SYNTHETIC" and "already awarded" in r.text
    for body, code in (({"contract_id": "25HG0006", "bidders": []}, 422), ({"contract_id": "25HG0006", "bidders": ["a"] * 21}, 422), ({"contract_id": "25HG0006", "bidders": [{"name": "Sample One", "owners": [{"share_pct": 5}]}]}, 422), ({"contract_id": "25HG0006", "bidders": [{"name": "Sample One", "owners": [{"name": "A", "share_pct": 101}]}]}, 422), ({}, 400), ({"contract_id": "99ZZ9999"}, 404)): assert c.post("/v1/screening/bidders", json=body).status_code == code, body
    assert c.get("/v1/metadata").json()["demo_screening"]["contract_id"] == "25HG0006"


@pytest.mark.parametrize("q", ["Screen the bidders for 25HG0006", "Which bidders are qualified for 25HG0006?", "Please check all contractors bidding on 25HG0006", "Which bidders share an owner?", "Do any bidders share an owner?"])
def test_agent_without_a_token(svc, q): r = Agent(svc).ask(q, svc.default_company); assert [x["tool"] for x in r["trace"]] == ["screen_bidders"] and r["grounding"]["ok"] and "Person E (FICTIONAL)" in r["answer"] and "Next step for the evaluator" in r["answer"], r["answer"]


@pytest.mark.parametrize("q", ["Which PhilGEPS registration do bidders need?", "What happens if a bidder is late?", "Does a blacklisting reach other companies with the same owner?"])
def test_law_questions_stay_law_questions(svc, q): assert [x["tool"] for x in Agent(svc).ask(q, svc.default_company)["trace"]] == ["search_regulations"]


@pytest.mark.parametrize("text,fine", [("Tanglaw Civil Works (FICTIONAL) and Balanghai Roadworks (FICTIONAL) passed the pre-screen. Siklab Construction (FICTIONAL) is not qualified [RA-81].", True), ("Hiraya Builders (FICTIONAL) and Marilag Civil Works (FICTIONAL) share an owner, so a person must check them [RA-82].", True), ("Kalasag Infra (FICTIONAL) has an active blacklist record in the fictional register [RA-103].", True),
    ("Hiraya Builders (FICTIONAL) is qualified.", False), ("Tanglaw Civil Works (FICTIONAL) is not qualified.", False), ("All bidders are qualified.", False), ("Hiraya Builders (FICTIONAL) and Marilag Civil Works (FICTIONAL) are colluding.", False), ("Siklab Construction (FICTIONAL) is blacklisted.", False)])
def test_model_answers_must_match_the_screening(svc, text, fine): r = Agent(svc, LLM(Stub([("screen_bidders", {"contract_id": "25HG0006"})], text), "stub")).ask("Screen the bidders for 25HG0006", svc.default_company); assert (r["mode"] == "llm") is fine, r["notice"]


def test_model_cannot_judge_bidders_without_the_tool(svc): r = Agent(svc, LLM(Stub("Tanglaw Civil Works (FICTIONAL) is qualified."), "stub")).ask("Screen the bidders for 25HG0006", svc.default_company); assert r["mode"] == "rules" and "without running the rules" in r["notice"]


def test_tool_input_and_short_form(svc):
    o = run_tool(svc, "screen_bidders", {"contract_id": "25HG0006", "bidders": ["Tanglaw Civil Works"]}); assert o["data"]["counts"]["bidders"] == 1
    with pytest.raises(BadInput): run_tool(svc, "screen_bidders", {"contract_id": "25HG0006", "bidders": "Tanglaw"})
    b = brief("screen_bidders", svc.screen_bidders("25HG0006")); assert "ownership_links" not in b["data"] and len(json.dumps(b)) < 22000
