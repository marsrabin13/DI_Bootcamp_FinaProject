"""Pre-screen of all bidders on one project, for the agency's bids and awards committee (BAC).

Each bidder goes through the same six rules as a bid assessment, then through cross-checks between bidders.
QUALIFIED means passed the automated pre-screen. The BAC decides. There is no corruption score, and no finding is proof of wrongdoing.
"""
from .integrity import distinctive, label
from .officials import NOTE, NeedFullName, degree, is_congress, is_top
from .text import norm

SUFFIX = set("INC INCORPORATED CORP CORPORATION CO COMPANY LTD LIMITED OPC".split())
REVIEW = "A person must check this; it is not proof of wrongdoing."
ORDER = ["BLACKLIST_RECORD", "RELATED_TO_AGENCY", "OWNER_OF_BLACKLISTED_FIRM", "SHARED_OWNER_AMONG_BIDDERS", "OWNER_HOLDS_OFFICE", "RELATIVE_IN_OFFICE", "POSSIBLE_OFFICIAL_NAME_MATCH", "SIMILAR_NAME", "MISSING_DOCUMENTS"]
TITLE = {"BLACKLIST_RECORD": "Active blacklist record", "RELATED_TO_AGENCY": "Declared relation to the agency", "OWNER_OF_BLACKLISTED_FIRM": "Shares an owner with a blacklisted firm", "SHARED_OWNER_AMONG_BIDDERS": "Shares an owner with another bidder", "OWNER_HOLDS_OFFICE": "An owner holds elective office", "RELATIVE_IN_OFFICE": "An owner has a relative in office", "POSSIBLE_OFFICIAL_NAME_MATCH": "Owner has the same name as an elected official", "SIMILAR_NAME": "Name similar to a blacklisted firm", "MISSING_DOCUMENTS": "Missing documents or figures"}
CITES = {"BLACKLIST_RECORD": ["RA-100", "RA-103"], "RELATED_TO_AGENCY": ["RA-81"], "OWNER_OF_BLACKLISTED_FIRM": ["RA-105"], "SHARED_OWNER_AMONG_BIDDERS": ["RA-100", "RA-82"], "OWNER_HOLDS_OFFICE": ["RA3019-3-h"], "RELATIVE_IN_OFFICE": ["RA-81", "RA-82"], "POSSIBLE_OFFICIAL_NAME_MATCH": ["RA-82"], "SIMILAR_NAME": ["RA-103"], "MISSING_DOCUMENTS": ["IRR-52.1"]}
NEXT = {"BLACKLIST_RECORD": "Confirm the record in the blacklist register before the BAC rules on this bidder.", "RELATED_TO_AGENCY": "Refer the declared relation to the BAC and record its decision.", "OWNER_OF_BLACKLISTED_FIRM": "Ask for ownership papers and legal advice on whether the sanction reaches this bidder.",
        "SHARED_OWNER_AMONG_BIDDERS": "Ask each bidder in the group for its beneficial ownership declaration and compare how the bids were prepared.", "OWNER_HOLDS_OFFICE": "Confirm the office and the ownership share, then refer the bidder to the BAC and legal office.", "RELATIVE_IN_OFFICE": "Check whether this official has a part in the project, and record the answer.", "POSSIBLE_OFFICIAL_NAME_MATCH": "Ask for identification to establish whether the owner is the same person.", "SIMILAR_NAME": "Compare registration numbers to establish whether it is the same company.", "MISSING_DOCUMENTS": "Ask for the missing documents and screen again."}


POLITICS = "Links to officials: only what bidders declare, and exact first and last names. A surname alone is never matched and no family tie is inferred. The list covers elected officials only, not appointed ones or party-list members."


def plain(name):
    w = norm(name).split()
    while w and w[-1] in SUFFIX: w.pop()
    return " ".join(w)


def flag(code, reason, citations=None): return {"code": code, "title": TITLE[code], "reason": reason, "citations": citations or CITES[code]}


def owners_of(svc, company_id):
    """Declared owners of a fictional company, from the fictional ownership file."""
    p = svc.integrity.person; return [{"id": e["from"], "name": p[e["from"]]["name"], "fictional": True, "share_pct": e["share_pct"], "date": e["date"], "source": e["source"], "source_id": e["id"], "holds_office": p[e["from"]].get("holds_office"), "relatives_in_office": p[e["from"]].get("relatives_in_office") or []} for e in svc.fixtures["edges"] if e["to"] == company_id]


def declared(svc, items):
    """Owners sent by the caller. A known ID keeps the register's name."""
    out = []
    for o in items or []:
        known = svc.integrity.person.get(str(o.get("id") or "").upper())
        out.append({"id": known["id"] if known else o.get("id"), "name": known["name"] if known else o.get("name") or o["id"], "fictional": bool(known), "share_pct": o.get("share_pct"), "date": None, "source": "Declared by the caller, not checked", "source_id": None,
                    "holds_office": o.get("holds_office") or (known or {}).get("holds_office"), "relatives_in_office": o.get("relatives_in_office") or (known or {}).get("relatives_in_office") or []})
    return out


def same(a, b):
    """How two declared owners match: by ID, by name only, or not at all."""
    if a["id"] and b["id"]: return "same ID" if str(a["id"]).upper() == str(b["id"]).upper() else None
    return "same name only, identity not established" if norm(a["name"]) == norm(b["name"]) else None


def who(o): return o["name"] + (" (FICTIONAL)" if o["fictional"] else " (as declared, not checked)")


def real_firm(svc, name):
    """The ID or name of a contractor in the DPWH data, or None. Company endings such as Inc. are ignored."""
    ref = str(name).strip()
    if ref in svc.firms: return ref
    q = plain(ref); hit = next((k for k, v in svc.firms.items() if plain(v[0]) == q), None); return hit or (q if q in svc.real_names else None)


def award_facts(svc, key):
    rows = [r for r in svc.rows if key in r["_firms"]]; last = max((r for r in rows if r["effectivity_date"]), key=lambda r: r["effectivity_date"], default=None)
    return {"contracts_in_region_vii": len(rows), "latest_contract": last and last["contract_id"], "latest_started": last and last["effectivity_date"], "note": "Award history only. It says nothing about this company's standing." if rows else "In the national contractor list, with no Region VII contract in this app."}


def enter(svc, b):
    """Turn one entry of the request into a bidder record."""
    from .services import BadInput
    b = {"company": b} if isinstance(b, str) else dict(b); ref = str(b.get("company") or b.get("name") or "").strip()
    if not ref: raise BadInput("Every bidder needs a name or ID.")
    c = svc.integrity.company(ref)
    if c and not b.get("company"): raise BadInput(f"{label(c)} is a demo company. Name it as text, or give your own bidder another name.")
    if c: return {"kind": "FICTIONAL", "key": c["id"], "id": c["id"], "name": label(c), "raw": c["name"], "profile": c, "owners": owners_of(svc, c["id"])}
    fid = real_firm(svc, ref)
    if fid: return {"kind": "REAL", "key": fid, "id": fid if fid in svc.firms and not fid.startswith("NOID:") else None, "name": svc.firms[fid][0] if fid in svc.firms else ref[:80], "message": "Not checked: a real firm. No official blacklist, licence or ownership source is connected.", "facts": award_facts(svc, fid)}
    if b.get("company"): return {"kind": "UNKNOWN", "key": norm(ref), "id": None, "name": ref[:80], "message": "Not checked: this name is not in our files. Send the bidder's figures to screen it.", "facts": None}
    p = svc.profile(None, {k: v for k, v in (b.get("profile") or {}).items() if k != "name"}); p.update(name=ref[:80], related_to_procuring_entity=b.get("related_to_procuring_entity"))
    return {"kind": "ENTERED_BY_CALLER", "key": norm(ref), "id": None, "name": f"{ref[:80]} (as entered, not checked)", "raw": ref, "profile": p, "owners": declared(svc, b.get("owners"))}


def groups(bidders):
    """Owners declared by two or more bidders, with the evidence for each."""
    seen, out = [], []
    for b in bidders:
        for o in b["owners"]:
            if any(same(o, x) for x in seen): continue
            seen.append(o); hits = [(b2, o2, same(o, o2)) for b2 in bidders for o2 in b2["owners"] if same(o, o2)]
            if len({b2["key"] for b2, _, _ in hits}) > 1:
                basis = "same name only, identity not established" if any(m != "same ID" for _, _, m in hits) else "same ID"
                out.append({"owner": who(o), "owner_id": o["id"], "basis": basis, "bidders": list(dict.fromkeys(b2["name"] for b2, _, _ in hits)), "keys": {b2["key"] for b2, _, _ in hits},
                            "evidence": [{"bidder": b2["name"], "share_pct": o2["share_pct"], "date": o2["date"], "source": o2["source"], "source_id": o2["source_id"]} for b2, o2, _ in hits]})
    return out


def blacklist_links(svc, b, as_of):
    """Active-record companies that share an owner with this bidder."""
    out = []
    for o in b["owners"]:
        for e in svc.fixtures["edges"]:
            p = svc.integrity.person[e["from"]]; how = same(o, {"id": p["id"], "name": p["name"]})
            if how and e["to"] != b["id"] and svc.integrity.active(e["to"], as_of): out.append({"owner": who(o), "basis": how, "company": label(svc.integrity.co[e["to"]]), "share_pct": e["share_pct"], "date": e["date"], "source": e["source"], "source_id": e["id"]})
    return out


def political(svc, owners):
    """Flags for links to elected officials. Each asks for a check; none disqualifies, because no general rule bars every official's relative."""
    out = []
    for o in owners:
        office = o["holds_office"]
        if office:
            law = "The Constitution bars members of Congress from a financial interest in government contracts during their term" if is_congress(office) else "The law bars an official from a financial interest in a contract he or she acts on"
            out.append(flag("OWNER_HOLDS_OFFICE", f"{who(o)} is declared to hold elective office: {office}. {law}. {REVIEW}", ["CONST-VI-14"] if is_congress(office) else None))
        for r in o["relatives_in_office"]:
            d = degree(r["relationship"]); say = f"{who(o)} declares a relative in elective office ({r['relationship']}, {r['office']})."
            if is_top(r["office"]) and d is not None and d <= 3: out.append(flag("RELATIVE_IN_OFFICE", f"{say} The law bars relatives of this official within the third degree from intervening in government contracts, with exceptions. {REVIEW}", ["RA3019-5"]))
            else: out.append(flag("RELATIVE_IN_OFFICE", f"{say} There is no general bar; check whether this official has a part in the project."))
        if not o["fictional"] and not office and o["name"]:
            try: hits = svc.officials.find(o["name"])
            except NeedFullName: hits = []   # an ID or a single name is never matched
            if hits: out.append(flag("POSSIBLE_OFFICIAL_NAME_MATCH", f"{who(o)}: same name as an elected official ({'; '.join(f'{h['office']}, {h['place']}, elected {h['year_elected']}' for h in hits[:3])}{f', and {len(hits) - 3} more' if len(hits) > 3 else ''}). Identity not established."))
    return out


def missing(rows, p):
    n = {r["id"]: r for r in rows}; out = [t for k, t in (("philgeps_valid_until", "PhilGEPS registration"), ("pcab_valid_until", "contractor licence")) if not p.get(k)]
    if n["R3"]["state"] == "UNKNOWN" and n["R3"]["numbers"]["needed"] and not n["R3"]["numbers"]["held"]: out.append("similar completed contract")
    if n["R4"]["numbers"]["held"] is None: out.append("financial figures")
    if n["R6"]["state"] == "UNKNOWN": out.append("affidavit on relations and owners")
    return out


def screen(svc, contract_id=None, bidders=None, description=None, abc=None, work_type=None, as_of=None):
    from .services import ARCHIVED, FICTION, BadInput
    as_of = as_of or svc.s.today(); demo = bidders is None; items = svc.fixtures["demo_screening"]["bidders"] if demo else bidders
    if not 1 <= len(items) <= 20: raise BadInput("Send 1 to 20 bidders.")
    book = [enter(svc, b) for b in items]; keys = [b["key"] for b in book]
    if len(set(keys)) < len(keys): raise BadInput("The same bidder is listed twice.")
    ask = {"contract_id": contract_id, "description": description, "abc": abc, "work_type": work_type, "as_of": as_of}; first = svc.assess_bid(**ask)["data"]
    known = [b for b in book if b["kind"] in ("FICTIONAL", "ENTERED_BY_CALLER")]; shared, out, cites = groups(known), [], ["RA-60"]
    for b in book:
        if b not in known:
            out.append({"name": b["name"], "id": b["id"], "kind": b["kind"], "outcome": "NOT_CHECKED", "main_reason": b["message"], "main_citations": [], "flags": [], "rules": [], "owners": [], "next_step": "Check this firm in the official registers.", "award_facts": b["facts"]}); continue
        p, rows, flags = b["profile"], svc.assess_bid(**ask, base_profile=b["profile"])["data"]["rules"], []; rec = svc.integrity.active(b["id"], as_of) if b["id"] else None
        if rec: flags.append(flag("BLACKLIST_RECORD", f"Exact ID match with an active record in the fictional register, {rec['from']} to {rec['to']}."))
        if p.get("related_to_procuring_entity") is True: flags.append(flag("RELATED_TO_AGENCY", "The bidder declared a relation to the procuring agency."))
        b["links"] = blacklist_links(svc, b, as_of)
        for l in b["links"]: flags.append(flag("OWNER_OF_BLACKLISTED_FIRM", f"{l['owner']} also owns {l['share_pct']:g}% of {l['company']}, which has an active record in the fictional register ({l['basis']}). The law can extend a sanction to related entities. {REVIEW}"))
        for g in shared:
            if b["key"] in g["keys"]: flags.append(flag("SHARED_OWNER_AMONG_BIDDERS", f"Shares declared owner {g['owner']} with {', '.join(n for n in g['bidders'] if n != b['name'])}, also bidding on this project ({g['basis']}). Item (f) of the blacklisting grounds covers bids through several companies that only appear to compete. {REVIEW}"))
        flags += political(svc, b["owners"])
        if not rec:
            near = [label(svc.integrity.co[x["company_id"]]) for x in svc.fixtures["blacklist"] if x["from"] <= as_of <= x["to"] and x["company_id"] != b["id"] and distinctive(svc.integrity.co[x["company_id"]]["name"]) & distinctive(b["raw"])]
            if near: flags.append(flag("SIMILAR_NAME", f"Possible match on name only with {', '.join(near)}. Identity not established."))
        gone = missing(rows, p)
        if gone: flags.append(flag("MISSING_DOCUMENTS", "Not on file: " + ", ".join(gone) + "."))
        flags.sort(key=lambda f: ORDER.index(f["code"])); bad, open_ = [r for r in rows if r["state"] == "NOT_MET"], [r for r in rows if r["state"] == "UNKNOWN"]
        outcome = "NOT_QUALIFIED" if bad else "NEEDS_REVIEW" if open_ or flags else "QUALIFIED"
        top = next((r for k in ("R5", "R6", "R3", "R4", "R1", "R2") for r in bad if r["id"] == k), None); lead = {"R5": "BLACKLIST_RECORD", "R6": "RELATED_TO_AGENCY"}.get(top["id"]) if top else None; ff = next((f for f in flags if f["code"] == lead), None) if lead else None
        if ff: why, law, step = ff["reason"], ff["citations"], NEXT[ff["code"]]
        elif top: why, law, step = f"{top['name']}: {top['reason']}", top["citations"], "Confirm the figures against the submitted documents, then the BAC rules on this bidder."
        elif flags: why, law, step = flags[0]["reason"], flags[0]["citations"], NEXT[flags[0]["code"]]
        elif open_: why, law, step = f"{open_[0]['name']}: {open_[0]['reason']}", open_[0]["citations"], "Settle the open point with the bidder's documents and screen again."
        else: why, law, step = "Met all six rules and raised no flag.", ["IRR-52.1"], "Passed the automated pre-screen. Verify the original documents; the BAC decides."
        cites += [c for r in rows for c in r["citations"]] + [c for f in flags for c in f["citations"]]
        out.append({"name": b["name"], "id": b["id"], "kind": b["kind"], "outcome": outcome, "main_reason": why, "main_citations": law, "flags": flags, "rules": rows, "owners": [{"name": who(o), "share_pct": o["share_pct"], "source": o["source"], "holds_office": o["holds_office"], "relatives_in_office": o["relatives_in_office"]} for o in b["owners"]], "next_step": step, "award_facts": None})
    count = lambda k: sum(x["outcome"] == k for x in out); fict = any(b["kind"] == "FICTIONAL" for b in book)
    findings = [{"type": "SHARED_OWNER_AMONG_BIDDERS", **{k: v for k, v in g.items() if k != "keys"}, "reason": f"{len(g['bidders'])} bidders on this project declare the same owner. {REVIEW}", "citations": CITES["SHARED_OWNER_AMONG_BIDDERS"], "next_step": NEXT["SHARED_OWNER_AMONG_BIDDERS"]} for g in shared]
    links = [{"owner": who(o), "company": b["name"], "share_pct": o["share_pct"], "bidder": True, "active_record": bool(b["id"] and svc.integrity.active(b["id"], as_of))} for b in known for o in b["owners"]]
    links += [x for x in ({"owner": l["owner"], "company": l["company"], "share_pct": l["share_pct"], "bidder": False, "active_record": True} for b in known for l in b["links"]) if not any(x["owner"] == y["owner"] and x["company"] == y["company"] for y in links)]
    step = "Start with the shared-owner groups, then the other bidders that need review. The BAC makes every decision." if findings else "Look at the bidders that need review first. The BAC makes every decision."
    data = {"project": {k: first[k] for k in ("contract_id", "description", "work_type", "abc_used", "abc_basis")}, "as_of": as_of, "demo_list": demo, "counts": {"bidders": len(out), "qualified": count("QUALIFIED"), "needs_review": count("NEEDS_REVIEW"), "not_qualified": count("NOT_QUALIFIED"), "not_checked": count("NOT_CHECKED")},
            "bidders": out, "cross_bidder_findings": findings, "ownership_links": links, "next_step": step, "meaning": "QUALIFIED means passed the automated pre-screen. A flag asks for a human check and is not proof of wrongdoing."}
    real = [svc.contract_source(first["contract_id"])] if first["contract_id"] else []
    src = real + [{"id": b["id"], "type": "synthetic", "title": b["name"], "url": None} for b in book if b["kind"] == "FICTIONAL"] + [{"id": e["source_id"], "type": "synthetic", "title": e["source"], "url": None} for g in shared for e in g["evidence"] if e["source_id"]] + [svc.reg_source(c) for c in dict.fromkeys(cites)]
    names = any(o for b in known for o in b["owners"] if not o["fictional"])
    return svc._env(data, src, "SYNTHETIC" if fict else "ENTERED_BY_CALLER" if known else "REAL", ["Automated pre-screen to support the BAC, not a decision or legal advice."] + ([FICTION, "The register is fictional. With official blacklist and ownership data the same check would run on real bidders."] if fict else []) + (["Bidder details as entered by the caller, not checked. Without an official blacklist source they cannot reach QUALIFIED."] if any(b["kind"] == "ENTERED_BY_CALLER" for b in book) else []) + [POLITICS] + ([f"Owner names were compared with {svc.officials.meta['rows']:,} elected officials. {NOTE} {svc.officials.meta['attribution']}"] if names else []) + ([ARCHIVED] if real else []))
