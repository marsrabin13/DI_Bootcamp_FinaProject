"""Company screening on the FICTIONAL register and ownership graph. Real firms are never judged."""
from .text import norm

CITES = ["RA-100", "RA-103", "RA-105"]
GENERIC = set("BUILDERS BUILDER CONSTRUCTION TRADING INFRA INFRASTRUCTURE CIVIL WORKS ROADWORKS CORP CORPORATION INC CO COMPANY AND THE OF SUPPLY DEVELOPMENT GENERAL CONTRACTOR ENTERPRISES SERVICES".split())


def label(c):
    return c["name"] + " (FICTIONAL)"


def distinctive(s):
    return {w for w in norm(s).split() if len(w) > 2 and w not in GENERIC}


class Integrity:
    def __init__(self, fixtures, firms):
        self.f, self.firms = fixtures, firms
        self.co, self.person = {c["id"]: c for c in fixtures["companies"]}, {p["id"]: p for p in fixtures["persons"]}
        self.by_name = {norm(v[0]): k for k, v in firms.items()}

    def company(self, ref):
        q = norm(ref); return next((c for c in self.f["companies"] if q and q in (norm(c["id"]), norm(c["name"]))), None)

    def active(self, cid, as_of):
        return next((b for b in self.f["blacklist"] if b["company_id"] == cid and b["from"] <= as_of <= b["to"]), None)

    def lookup(self, cid, as_of):
        rec = self.active(cid, as_of)
        if rec: return "RECORD_FOUND", rec, []
        for a in (e for e in self.f["edges"] if e["to"] == cid):
            for b in (e for e in self.f["edges"] if e["from"] == a["from"] and e["to"] != cid):
                rec = self.active(b["to"], as_of)
                if rec: return "DOCUMENTED_RELATIONSHIP_REVIEW", rec, [{"from": self.person[e["from"]]["name"] + " (FICTIONAL)", "relation": e["relation"], "to": label(self.co[e["to"]]), "share_pct": e["share_pct"], "date": e["date"], "source_id": e["id"], "source": e["source"]} for e in (a, b)]
        return "NO_MATCH", None, []

    def rule(self, company, as_of):
        from .rules import row
        if company.get("id") not in self.co: return row("R5", "UNKNOWN", "Not checked: no official blacklist source connected.", CITES, "Check the official blacklist.")
        status, rec, _ = self.lookup(company["id"], as_of)
        if status == "RECORD_FOUND": return row("R5", "NOT_MET", f"Active record in the fictional register from {rec['from']} to {rec['to']}.", CITES, "Wait until the record ends, or choose another company.")
        if status == "DOCUMENTED_RELATIONSHIP_REVIEW": return row("R5", "UNKNOWN", "No record for this company, but it shares an owner with a company that has one in the fictional register. A person must review it.", CITES, "Ask for ownership papers and get legal advice on whether the sanction reaches this company.")
        return row("R5", "MET", "No record in the fictional demo register.", CITES)

    def screen(self, ref, as_of):
        ref = str(ref or "").strip(); c = self.company(ref); out = dict(company=ref[:80], id=None, fictional=False, hops=0, path=[], record=None, as_of=as_of, citations=[])
        if c:
            status, rec, path = self.lookup(c["id"], as_of)
            similar = [self.co[b["company_id"]] for b in self.f["blacklist"] if b["company_id"] != c["id"] and b["from"] <= as_of <= b["to"] and distinctive(self.co[b["company_id"]]["name"]) & distinctive(c["name"])]
            if status == "RECORD_FOUND": msg, rec_ = f"Exact ID match: an active record in the fictional register, {rec['from']} to {rec['to']}.", "DO_NOT_PURSUE"
            elif path: msg, rec_ = "This company has no record of its own. It shares an owner with a company that has an active record in the fictional register. The law can extend a sanction to related entities, so a person must review it. This does not mean the company is blacklisted.", "REVIEW_REQUIRED"
            elif similar: status, msg, rec_ = "POSSIBLE_NAME_MATCH", f"Possible match on name only with {', '.join(map(label, similar))}. Identity not established, and no ownership link is on file.", "REVIEW_REQUIRED"
            else: status, msg, rec_ = "NO_MATCH_IN_FICTIONAL_REGISTER", "No match in the fictional register.", "NO_FINDING"
            record = rec and {"id": rec["id"], "company": label(self.co[rec["company_id"]]), "from": rec["from"], "to": rec["to"], "source": rec["source"]}
            return {**out, "company": label(c), "id": c["id"], "fictional": True, "status": status, "recommendation": rec_, "message": msg, "hops": len(path), "path": path, "record": record, "citations": CITES}
        out.update(status="NOT_CHECKED", recommendation="NOT_CHECKED")
        fid = ref if ref in self.firms else self.by_name.get(norm(ref))
        if fid: return {**out, "company": self.firms[fid][0], "id": None if fid.startswith("NOID:") else fid, "message": "Not checked: no official blacklist source connected."}
        near = [label(x) for x in self.f["companies"] if distinctive(x["name"]) & distinctive(ref)]
        return {**out, "message": "Not checked: this name is not in our files, and no official blacklist source is connected." + (f" Fictional demo companies with a similar name: {', '.join(near)}." if near else "")}
