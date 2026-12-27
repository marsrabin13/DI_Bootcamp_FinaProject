import json
import re
import pytest
from fastapi.testclient import TestClient
from bidscope.agent import Agent
from bidscope.api.main import create_app
from bidscope.guard import blames
from bidscope.llm import LLM
from bidscope.officials import NeedFullName, Officials, degree, is_congress, is_top
from bidscope.services import BadInput
from conftest import settings
from test_agent import Stub
from test_screening import mine, run

ROW = lambda f, l, m="", s="", o="Mayor": ((*f.split(),), (*l.split(),), (*m.split(),), {s} - {""}, {"first": f, "last": l, "middle": m, "suffix_title": s, "office": o, "place": "Testville", "year_elected": "2025"})


@pytest.fixture()
def small():
    """A made-up list, so that tests do not depend on real people."""
    o = Officials.__new__(Officials); rows = [ROW("ANA MARIA", "TESTERO", "LUNA"), ROW("BEN", "DELA PRUEBA", "S", "JR"), ROW("CARLO", "MUESTRA")]
    o.by_last, o.surnames = {}, {" ".join(r[1]) for r in rows}
    for r in rows: o.by_last.setdefault(r[1][-1], []).append(r)
    return o


@pytest.fixture(scope="module")
def c():
    with TestClient(create_app(settings(), llm=None)) as x: yield x


@pytest.mark.parametrize("name,hits", [("Ana Maria Testero", 1), ("ana maría TESTERO", 1), ("Testero, Ana Maria", 1), ("Ana Maria Luna Testero", 1), ("Ana Maria L. Testero", 1), ("Ana Maria Reyes Testero", 0), ("Ana Maria R. Testero", 0), ("Ana Testero", 0), ("Maria Testero", 0), ("Ben dela Prueba", 1), ("Ben Santos dela Prueba Jr.", 1), ("Ben dela Prueba Sr.", 0), ("Ben Prueba", 0), ("Hon. Carlo Muestra", 1), ("Carlo Reyes Muestra", 1), ("Dela Prueba, Ben", 1), ("Prueba, Ben Dela", 0)])
def test_first_last_and_middle(small, name, hits): assert len(small.find(name)) == hits


@pytest.mark.parametrize("name", ["Testero", "dela Prueba", "Mayor Testero", "Testero Jr.", "Testero,", ", Ana", "", "Dela Prueba Jr."])
def test_surname_only_is_refused(small, name):
    with pytest.raises(NeedFullName): small.find(name)


def test_the_real_list(svc):
    m = svc.officials.meta; assert m["rows"] == 17858 == sum(m["by_office"].values()) and m["by_office"]["Senator"] == 24 and m["by_office"]["Member, House of Representatives"] == 252
    import csv, gzip
    with gzip.open(svc.s.data_dir / "officials.csv.gz", "rt", encoding="utf-8") as f: rows = list(csv.DictReader(f))
    assert len(rows) == 17858 and list(rows[0]) == ["first", "last", "middle", "suffix_title", "office", "place", "year_elected"]; notice = (svc.s.data_dir / "OFFICIALS_LICENCE.txt").read_text(); assert "ODbL" in notice and "10.5281/zenodo.17783099" in notice
    for r in rows[::900]:
        if r["first"] and re.search("[A-Z]", r["first"]): assert any(h["office"] == r["office"] for h in svc.officials.find(f"{r['last']}, {r['first']} {r['middle']}")), r
    for s in {r["last"] for r in rows[::50]}:
        with pytest.raises(NeedFullName): svc.officials.find(s)


def test_office_and_relation_words():
    assert all(map(is_top, ("President of the Philippines", "Vice President", "vice-president of the Philippines", "Senate President", "Speaker of the House of Representatives"))) and not any(map(is_top, ("Barangay president", "Senate President Pro Tempore", "Governor", "Vice Mayor")))
    assert all(map(is_congress, ("Senator", "Congresswoman", "Member, House of Representatives", "Senate President"))) and not any(map(is_congress, ("Mayor", "President", "Governor"))); assert [degree(x) for x in ("Spouse", "brother-in-law", "Aunt", "first cousin", "friend")] == [0, 2, 3, 4, None]


flags = lambda svc, **o: run(svc, mine(owners=[{"name": "Zzyx Qwerton", "share_pct": 50, **o}]))["bidders"][0]


@pytest.mark.parametrize("office,law", [("Senator", ["CONST-VI-14"]), ("Congressman", ["CONST-VI-14"]), ("Mayor", ["RA3019-3-h"]), ("Governor", ["RA3019-3-h"])])
def test_owner_holds_office(svc, office, law): b = flags(svc, holds_office=office); f = b["flags"][0]; assert b["outcome"] == "NEEDS_REVIEW" and f["code"] == "OWNER_HOLDS_OFFICE" and f["citations"] == law and "not proof" in f["reason"]


@pytest.mark.parametrize("relationship,office,law", [("spouse", "President", ["RA3019-5"]), ("nephew", "Speaker of the House", ["RA3019-5"]), ("cousin", "President", ["RA-81", "RA-82"]), ("friend of the family", "Vice President", ["RA-81", "RA-82"]), ("sibling", "Governor", ["RA-81", "RA-82"]), ("spouse", "Senator", ["RA-81", "RA-82"])])
def test_relative_in_office(svc, relationship, office, law):
    b = flags(svc, relatives_in_office=[{"relationship": relationship, "office": office}]); f = b["flags"][0]; assert b["outcome"] == "NEEDS_REVIEW" and f["code"] == "RELATIVE_IN_OFFICE" and f["citations"] == law; assert ("no general bar" in f["reason"]) == (law[0] == "RA-81")


def test_political_links_never_disqualify(svc):
    good = {**svc.integrity.co["SYN-CO-05"]}; assert good; d = run(svc, "Daluyong Builders", "Talampas Civil Works"); assert [b["outcome"] for b in d["bidders"]] == ["NEEDS_REVIEW"] * 2 and all(r["state"] == "MET" for b in d["bidders"] for r in b["rules"])


def test_possible_name_match(svc, small, monkeypatch):
    monkeypatch.setattr(svc.officials, "by_last", small.by_last); monkeypatch.setattr(svc.officials, "surnames", small.surnames); see = lambda n: [f["code"] for f in flags(svc, name=n)["flags"]]
    b = flags(svc, name="Carlo Muestra"); f = b["flags"][0]; assert b["outcome"] == "NEEDS_REVIEW" and f["code"] == "POSSIBLE_OFFICIAL_NAME_MATCH" and "same name as an elected official" in f["reason"] and "Identity not established." in f["reason"]
    assert see("Muestra") == [] and see("Lina Muestra") == [] and see("Ana Maria Reyes Testero") == [] and see("Ana Maria Testero") == ["POSSIBLE_OFFICIAL_NAME_MATCH"]
    assert [f["code"] for f in flags(svc, name="Carlo Muestra", holds_office="Mayor")["flags"]] == ["OWNER_HOLDS_OFFICE"]


def test_real_firms_are_never_compared(svc, monkeypatch):
    def boom(*a): raise AssertionError("the list was used")
    monkeypatch.setattr(svc.officials, "find", boom)
    for f in list(svc.firms.values())[:40]: assert run(svc, f[0])["bidders"][0]["outcome"] == "NOT_CHECKED"
    b = run(svc, mine("Rovilla Construction", owners=[{"name": "Carlo Muestra", "holds_office": "Mayor"}]))["bidders"][0]; assert b["outcome"] == "NOT_CHECKED" and not b["flags"] and not b["owners"]
    for n in ("Rovilla Construction", "Some New Builders Inc."):
        with pytest.raises(BadInput): svc.check_official_name(n)
    assert run(svc)["counts"]["bidders"] == 11   # fictional owners are not compared either


def test_limits_and_attribution(svc):
    o = svc.screen_bidders("25HG0006", [mine(owners=[{"name": "Zzyx Qwerton"}])]); t = " ".join(o["limits"]); assert "10.5281/zenodo.17783099" in t and "surname alone is never matched" in t and "no family tie is inferred" in t and "does not prove identity" in t; assert "zenodo" not in " ".join(svc.screen_bidders("25HG0006")["limits"])


def test_lookup_endpoint(c):
    g = lambda n: c.get("/v1/officials/search", params={"name": n}); r = g("Zzyx Qwerton"); assert r.status_code == 200 and r.json()["data"]["count"] == 0 and "ballot names" in r.json()["data"]["message"] and "ODbL" in r.text
    r = g("Dela Cruz"); assert r.status_code == 422 and r.json()["error"]["code"] == "full_name_required" and "surname alone" in r.json()["error"]["message"]; assert g("Rovilla Construction").status_code == 400
    import csv, gzip
    from bidscope.config import Settings
    with gzip.open(Settings().data_dir / "officials.csv.gz", "rt", encoding="utf-8") as f: x = next(r for r in csv.DictReader(f) if r["office"] == "Mayor" and r["first"].isalpha())
    d = g(f"{x['first']} {x['last']}").json()["data"]; assert d["count"] >= 1 and "Identity not established" in d["message"] and "does not prove identity" in d["note"]; assert c.get("/v1/metadata").json()["officials"]["rows"] == 17858


def test_agent(svc):
    a = lambda q: Agent(svc).ask(q, svc.default_company); r = a("Is Dela Cruz an elected official?"); assert r["trace"][0]["tool"] == "check_official_name" and r["trace"][0]["status"] == "error" and "surname alone" in r["answer"]
    r = a("Is Zzyx Qwerton a politician?"); assert r["trace"][0]["output"]["data"]["count"] == 0 and r["grounding"]["ok"]; r = a("Which bidders are linked to politicians?"); assert "Daluyong" in r["answer"] and "Talampas" in r["answer"] and "Tanglaw" not in r["answer"] and "No family tie is inferred" in r["answer"] and r["grounding"]["ok"]
    assert a("What happens if a senator owns a contractor?")["trace"][0]["tool"] == "search_regulations"


@pytest.mark.parametrize("text", ["Person K shares a surname with the governor, so they are likely related.", "The owner is probably related to the mayor.", "This bidder belongs to a political dynasty."])
def test_family_guesses_are_withheld(svc, text): assert blames(text, svc.known); r = Agent(svc, LLM(Stub([("screen_bidders", {"contract_id": "25HG0006"})], text), "stub")).ask("Screen the bidders for 25HG0006", svc.default_company); assert r["mode"] == "rules" and "family tie" in r["notice"]
