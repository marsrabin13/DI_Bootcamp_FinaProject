import json
from pathlib import Path
import pytest
from bidscope import rules
from bidscope.services import BadInput, NotFound, TOOL_SPECS, run_tool
from bidscope.text import split_title

HERE = Path(__file__).parent
rule = lambda o, i: next(r for r in o["data"]["rules"] if r["id"] == i)
sinag = lambda svc, **k: svc.profile("SYN-CO-01", k)


def test_counts(svc):
    s = svc.stats; assert (s["distinct_contracts"], s["region_vii_contracts"], s["multi_party_contracts"], s["distinct_jv_pairs"]) == (169824, 10990, 8944, 3813)
    assert len(svc.rows) == 10990 and svc.by_id["24HD0117"]["cost_php"] == 19538000.00 and s["multi_party_contracts"] + s["same_firm_listed_twice"] == 8962


@pytest.mark.parametrize("cid,kind,needed,r3,rec,gap", [("25HA0014", "ROAD", 20472500.00, "MET", "PURSUE", None), ("25HF0005", "ROAD", 33437993.86, "UNKNOWN", "REVIEW_REQUIRED", 4.5), ("25HG0006", "ROAD", 46918072.19, "NOT_MET", "DO_NOT_PURSUE", 46.6), ("24HD0117", "DRAINAGE", 9769000.00, "NOT_MET", "DO_NOT_PURSUE", 50.3)])
def test_scope_table(svc, cid, kind, needed, r3, rec, gap):
    o = svc.assess_bid(cid); n = rule(o, "R3")["numbers"]   # the work type comes from the model here
    assert o["data"]["work_type"]["type"] == kind and n["needed"] == needed and n["gap_pct"] == gap and rule(o, "R3")["state"] == r3 and rule(o, "R4")["state"] == "MET"
    assert o["data"]["recommendation"] == rec and o["data"]["break_even_abc"] == (64000000 if kind == "ROAD" else 13000000)


def test_reference_outputs(svc):
    for c in json.loads((HERE / "golden.json").read_text()):
        d = getattr(svc, c["tool"])(**c["input"])["data"]
        got = {k: d[k] for k in ("status", "message", "recommendation")} if c["tool"] == "screen_company" else {"recommendation": d["recommendation"], "break_even_abc": d["break_even_abc"], "rules": [[r["id"], r["state"], r["reason"], r["citations"]] for r in d["rules"]], "changes": [[x["rule"], x["action"], x["citations"]] for x in d["what_would_change"]]}
        assert got == c["expect"], c["input"]


def test_nfcc(svc): assert rules.nfcc(svc.default_company) == 100000000


def test_missing_and_expired_licence(svc):
    a = lambda **k: svc.assess_bid("25HA0014", company="SYN-CO-01", profile=k)
    o = a(pcab_valid_until=None); assert rule(o, "R2")["state"] == "UNKNOWN" and o["data"]["recommendation"] == "REVIEW_REQUIRED"
    o = a(pcab_valid_until="2026-01-01"); assert rule(o, "R2")["state"] == "NOT_MET" and o["data"]["recommendation"] == "DO_NOT_PURSUE"


def test_a_fail_beats_high_relevance(svc): o = svc.assess_bid("25HG0006"); assert o["data"]["relevance"]["score"] == 100 and o["data"]["recommendation"] == "DO_NOT_PURSUE"


def test_missing_cost_is_unknown(svc):
    cid = next(r["contract_id"] for r in svc.rows if r["cost_php"] is None); o = svc.assess_bid(cid, work_type="ROAD"); assert rule(o, "R3")["state"] == rule(o, "R4")["state"] == "UNKNOWN"


def test_known_abc_and_break_even(svc):
    assert svc.assess_bid("25HA0014", abc=64000000)["data"]["recommendation"] == "PURSUE" and svc.assess_bid("25HA0014", abc=64000001)["data"]["recommendation"] == "REVIEW_REQUIRED"


def test_archive_status_never_decides(svc):
    r = svc.by_id["25HA0014"]; old = r["status"]
    try:
        for s in ("Completed", "Terminated", None): r["status"] = s; assert svc.assess_bid("25HA0014")["data"]["recommendation"] == "PURSUE"
    finally: r["status"] = old


def test_own_project_and_own_figures(svc):
    o = svc.assess_bid(description="Concreting of a barangay road in Tagbilaran City", abc=12e6, profile={"name": "My firm", "largest_completed": {"ROAD": 8e6}, "current_assets": 5e6, "current_liabilities": 1e6, "uncompleted_work": 0})
    assert o["data"]["work_type"]["type"] == "ROAD" and rule(o, "R3")["state"] == "MET" and rule(o, "R5")["state"] == "UNKNOWN" and o["data_mode"] == "ENTERED_BY_CALLER" and "FICTIONAL" not in o["data"]["company"]
    with pytest.raises(BadInput): svc.assess_bid(description="Concreting of road")
    with pytest.raises(BadInput): svc.assess_bid()


def test_screening(svc):
    d = svc.screen_company("Habagat Builders")["data"]; assert d["status"] == "DOCUMENTED_RELATIONSHIP_REVIEW" and d["hops"] == 2 and d["recommendation"] == "REVIEW_REQUIRED" and all(e["source_id"] and e["date"] and e["share_pct"] for e in d["path"])
    st = lambda c, d=None: svc.screen_company(c, d)["data"]["status"]
    assert (st("Kalasag Trading"), st("Tanglaw Civil Works"), st("SYN-CO-03"), st("SYN-CO-03", "2027-09-01")) == ("POSSIBLE_NAME_MATCH", "NO_MATCH_IN_FICTIONAL_REGISTER", "RECORD_FOUND", "NO_MATCH_IN_FICTIONAL_REGISTER")


def test_real_firms_are_never_judged(svc):
    for fid, f in list(svc.firms.items())[:400]:
        d = svc.screen_company(f[0])["data"]; assert d["status"] == "NOT_CHECKED" and not d["path"] and d["record"] is None
    f = svc.fixtures; real = set(svc.firms); assert all(x.startswith("SYN-") and x not in real for e in f["edges"] for x in (e["from"], e["to"])) and all(x["fictional"] is True for k in ("companies", "persons", "blacklist") for x in f[k])
    assert "REVOKED" not in json.dumps([svc.rows, svc.firms]).upper()


def test_partner_finder(svc):
    d = svc.find_partners("25HG0006", limit=10)["data"]; assert d["total"] > 5 and "Not an endorsement" in d["note"]; dates = [p["started"] for p in d["partners"]]; assert dates == sorted(dates, reverse=True)
    for p in d["partners"]: c = svc.get_contract(p["matching_contract"])["data"]; assert c["status"] == "Completed" and len(c["awarded_to"]) == 1 and c["cost_php"] >= d["needed_contract_value"] and c["work_type"] == "ROAD"


def test_search(svc):
    d = svc.search_contracts(work_type="ROAD", max_cost=5e7, limit=10)["data"]; assert all(c["work_type"] == "ROAD" and c["cost_php"] <= 5e7 for c in d["contracts"]); s = [c["relevance"]["score"] for c in d["contracts"]]; assert s == sorted(s, reverse=True)
    assert svc.search_contracts(query="25HG0006")["data"]["total"] == 1 and all("awarded" in o["limits"][0] for o in (svc.search_contracts(), ))


def test_citations_exist_and_outside_is_refused(svc):
    for c in ("25HG0006", "24HD0117"): assert all(x in svc.reg for r in svc.assess_bid(c, partner="Habagat Builders")["data"]["rules"] for x in r["citations"])
    o = svc.search_regulations("What is the VAT rate on cement?")["data"]; assert o["answerable"] is False and o["passages"] == []


def test_title_split(svc): t = svc.by_id["24HD0117"]["description"]; a, b = split_title(t); assert a + b == t and b.startswith("CONSTRUCTION OF DRAINAGE OUTFALL")


def test_live_model(svc):
    c = svc.classify(svc.by_id["24HD0117"]["description"]); assert c["work_type"] == "DRAINAGE" and c["keyword_baseline"] == "BRIDGE" and abs(sum(c["probabilities"].values()) - 1) < 0.001
    for t, w in (("Construction of a health centre in Cebu City", "BUILDING"), ("Asphalt overlay of a national road", "ROAD")): assert svc.classify(t)["work_type"] == w
    for r in svc.rows[::700]: k = svc.classify(r["description"]); assert k["best_guess"] == r["work_type_best_guess"] and abs(k["confidence"] - r["model_confidence"]) <= 0.011   # stored answers equal live answers


def test_tool_arguments_are_checked(svc):
    assert len(TOOL_SPECS) == 8 and run_tool(svc, "search_contracts", {"limit": 99})["data"]["contracts"].__len__() == 10
    for n, a in (("nope", {}), ("__init__", {}), ("get_contract", {}), ("get_contract", {"contract_id": "25HG0006", "x": 1}), ("search_contracts", {"work_type": "SPACE"}), ("assess_bid", {"contract_id": "25HG0006", "abc": "lots"}), ("get_contract", None)):
        with pytest.raises(BadInput): run_tool(svc, n, a)
    with pytest.raises(NotFound): run_tool(svc, "get_contract", {"contract_id": "99ZZ9999"})


def test_a_profile_that_was_sent_never_borrows_demo_figures(svc):
    o = svc.assess_bid("25HA0014", profile={}); assert o["data"]["recommendation"] == "REVIEW_REQUIRED" and {r["state"] for r in o["data"]["rules"]} == {"UNKNOWN"} and o["data"]["break_even_abc"] is None and "Sinag" not in json.dumps(o)
    o = svc.assess_bid("25HA0014", profile={"largest_completed": {"ROAD": 5e7}}); assert [r["state"] for r in o["data"]["rules"]] == ["UNKNOWN", "UNKNOWN", "MET", "UNKNOWN", "UNKNOWN", "UNKNOWN"] and o["data"]["relevance"]["score"] == 0


def test_conflicting_requests_are_refused(svc):
    with pytest.raises(BadInput): svc.assess_bid("25HA0014", description="A road", abc=1e6)
    with pytest.raises(BadInput): svc.search_contracts(min_cost=5, max_cost=1)
