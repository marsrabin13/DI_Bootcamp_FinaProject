"""The eight services. REST, agent and MCP all call these methods and nothing else."""
import json
from collections import Counter, defaultdict
from pathlib import Path
from .classifier import Classifier, Encoder
from .config import Settings
from .guard import Firms
from .integrity import Integrity, label
from .officials import NOTE, Officials
from .retrieval import Retriever
from . import rules as R, screening
from .text import LABEL_TEXT, LABELS, money, norm, peso, split_title

DPWH_URL = "https://apps2.dpwh.gov.ph/infra_projects/"
ARCHIVED = "Archived contract that was already awarded, used for practice. Not an invitation to bid."
VERIFY = "DPWH says this data is not conclusive and must be verified with the implementing office."
FICTION = "FICTIONAL company data, invented for this demo."
HISTORY = "Award history only. Not an endorsement; licence and standing not checked."
MODEL_NAMES = {"keyword": "Keyword rules", "tfidf_lr": "Word statistics (TF-IDF)", "frozen_minilm_lr": "MiniLM as downloaded", "finetuned_minilm": "MiniLM fine-tuned by us"}
STATUSES = ["Completed", "On-Going", "Not Yet Started", "Terminated"]


class NotFound(Exception):
    """The caller asked for something that is not in the data."""


class BadInput(Exception):
    """The request is well formed but cannot be answered as asked."""


class BidScope:
    def __init__(self, settings=None):
        self.s = settings or Settings(); J = lambda f: json.loads((self.s.data_dir / f).read_text(encoding="utf-8"))
        c, p, self.fixtures, self.regs = J("contracts_r7.json"), J("predictions.json"), J("synthetic.json"), J("regulations.json")
        aliases = J("regulation_aliases.json"); self.stats, self.metrics, self.manifest, self.retrieval_metrics = J("stats.json"), J("metrics.json"), J("manifest.json"), J("retrieval.json")
        if p["n"] != len(c["rows"]) or p["first"] != c["rows"][0][0] or p["last"] != c["rows"][-1][0]: raise RuntimeError("predictions.json does not match contracts_r7.json")
        self.region, self.offices, self.firms, self.shipped, self.threshold = c["region"], c["offices"], c["firms"], p["shipped"], p["threshold"]
        self.rows = [self._row(i, r, p) for i, r in enumerate(c["rows"])]; self.by_id = {r["contract_id"]: r for r in self.rows}
        self.reg = {r["id"]: r for r in self.regs}; self.integrity = Integrity(self.fixtures, self.firms)
        self.classifier = Classifier(self.s.model_dir); self.retriever = Retriever([{**r, "aliases": aliases[r["id"]]} for r in self.regs], Encoder(self.s.model_dir, "encoder", 256))
        self.officials = Officials(self.s.data_dir); self.default_company = self.integrity.co["SYN-CO-01"]; names = J("firm_names.json"); self.real_names = {screening.plain(n) for n in names}; self.known = Firms(names, self.firms, [c["name"] for c in self.fixtures["companies"]])

    def _row(self, i, r, p):
        conf = p["confidence"][i] / 100; guess = LABELS[int(p["models"][p["shipped"]][i])]
        return {"contract_id": r[0], "description": r[1], "cost_php": r[2], "office": self.offices[r[3]], "region": self.region, "effectivity_date": r[4], "expiry_date": r[5], "status": None if r[6] is None else STATUSES[r[6]],
                "accomplishment_pct": r[7], "work_type": "UNCERTAIN" if conf < p["threshold"] else guess, "work_type_best_guess": guess, "model_confidence": conf,
                "_firms": r[8], "_models": {m: LABELS[int(v[i])] for m, v in p["models"].items()}, "_hay": f" {norm(r[0])} {norm(r[1])} {norm(self.offices[r[3]])} "}

    # ---- helpers
    @staticmethod
    def _env(data, sources, mode, limits, **extra):
        return {"data": data, "sources": sources, "data_mode": mode, **extra, "limits": limits}

    def reg_source(self, rid):
        r = self.reg[rid]; return {"id": rid, "type": "regulation", "title": f"{r['short']} {'Article VI, Section 14' if rid == 'CONST-VI-14' else 'Section ' + r['section']}: {r['title']}", "section": r["section"], "url": r["url"]}

    @staticmethod
    def contract_source(cid): return {"id": cid, "type": "contract", "title": f"DPWH contract {cid} (archived)", "url": DPWH_URL}

    def _view(self, r):
        return {**{k: v for k, v in r.items() if k[0] != "_"}, "archive_status": "Awarded, archived. Not an invitation to bid."}

    def _get(self, cid):
        r = self.by_id.get(str(cid or "").strip().upper())
        if not r: raise NotFound(f"Contract {str(cid)[:20]} is not in the Region VII file.")
        return r

    def profile(self, company=None, overrides=None):
        """A fictional demo company, optionally with changed figures, or the caller's own figures when no company is named."""
        o = dict(overrides or {})
        if company or overrides is None:
            base = self.integrity.company(company or "SYN-CO-01")
            if not base: raise NotFound("No profile for that company. Only the fictional demo companies have profiles; send your own figures in 'profile' instead.")
            return {**base, **{k: v for k, v in o.items() if k != "name"}}
        return {"id": None, "fictional": False, "name": o.pop("name", None) or "Your company", "work_types": [], "regions": [], **o}

    @staticmethod
    def _label(p): return label(p) if p.get("fictional") else f"{p['name']} (figures as entered, not checked)"

    # ---- 1
    def search_contracts(self, query=None, work_type=None, min_cost=None, max_cost=None, status=None, limit=5, offset=0, profile=None):
        if min_cost is not None and max_cost is not None and min_cost > max_cost: raise BadInput("min_cost is above max_cost.")
        p = profile or self.default_company; q = norm(query).split(); hits = []
        for r in self.rows:
            c = r["cost_php"]
            if (work_type and r["work_type"] != work_type) or (status and r["status"] != status) or (min_cost is not None and (c is None or c < min_cost)) or (max_cost is not None and (c is None or c > max_cost)) or not all(w in r["_hay"] for w in q): continue
            hits.append((R.relevance(p, r["work_type_best_guess"], r["work_type"] == "UNCERTAIN", self.region, c), r))
        hits.sort(key=lambda x: x[1]["contract_id"]); hits.sort(key=lambda x: x[1]["effectivity_date"] or "", reverse=True); hits.sort(key=lambda x: -x[0]["score"])
        page = [{**self._view(r), "relevance": rel} for rel, r in hits[offset:offset + limit]]
        return self._env({"total": len(hits), "ranked_for": self._label(p), "contracts": page}, [self.contract_source(x["contract_id"]) for x in page], "REAL", [ARCHIVED, VERIFY])

    # ---- 2
    def get_contract(self, contract_id):
        r = self._get(contract_id); head, project = split_title(r["description"])
        firms = [{"id": None if f.startswith("NOID:") else f, "name": self.firms[f][0], "former_name": self.firms[f][1] if len(self.firms[f]) > 1 else None} for f in r["_firms"]]
        return self._env({**self._view(r), "programme_text": head, "project_text": project, "awarded_to": firms, "model_answers": r["_models"], "shipped_model": self.shipped}, [self.contract_source(r["contract_id"])], "REAL", [ARCHIVED, VERIFY, "Cost is the recorded award, not the approved budget."])

    # ---- 3
    def assess_bid(self, contract_id=None, company=None, profile=None, partner=None, abc=None, work_type=None, description=None, as_of=None, base_profile=None):
        """Assess an archived contract, or any typed project title together with a budget."""
        p = base_profile if base_profile and not company and profile is None else self.profile(company, profile); as_of = as_of or self.s.today()
        if contract_id and description: raise BadInput("Send a contract_id or a description, not both.")
        if contract_id: r = self._get(contract_id); cost, guess, unsure, conf, src = r["cost_php"], r["work_type_best_guess"], r["work_type"] == "UNCERTAIN", r["model_confidence"], "model"
        elif description:
            if abc is None: raise BadInput("Send 'abc' (the approved budget) together with 'description'.")
            k = self.classifier.classify(description); cost, guess, unsure, conf, src = None, k["best_guess"], k["uncertain"], k["confidence"], "model"
        else: raise BadInput("Send a contract_id, or a description with an abc.")
        if work_type: guess, unsure, src = work_type, False, "set by the user"
        mate = None
        if partner:
            mate = self.integrity.company(partner)
            if not mate: raise NotFound("No profile for that partner. Only the fictional demo companies have profiles.")
            if mate["id"] == p.get("id"): raise BadInput("A company cannot be its own partner.")
        used = abc if abc is not None else cost; members = [p] + ([mate] if mate else [])
        each = [[R.valid_date("R1", m.get("philgeps_valid_until"), as_of, ["IRR-52.1"], "PhilGEPS Platinum registration"), R.valid_date("R2", m.get("pcab_valid_until"), as_of, ["IRR-52.4.2.3"], "PCAB contractor licence"),
                 R.slcc(m, guess, unsure, used), R.capacity(m, used), self.integrity.rule(m, as_of), R.disclosed(m)] for m in members]
        rows = R.joint(each, [self._label(m) for m in members]) if mate else each[0]
        held = [v for v in ((m.get("largest_completed") or {}).get(guess) for m in members) if v]; caps = [v for v in map(R.nfcc, members) if v is not None]
        even = money(min(max(held) / R.SLCC_SHARE, max(caps))) if held and caps and not unsure else None
        change = [{"rule": x["id"], "state": x["state"], "action": x["fix"] or x["reason"], "citations": x["fix_citations"] or x["citations"]} for x in rows if x["state"] != "MET"]
        basis = "approved budget (ABC) sent by the caller" if abc is not None else "recorded award cost, used in place of the ABC"
        notes = [("Uses the approved budget (ABC) you entered." + (" It is below the recorded award, which a valid bid cannot exceed, so please check it." if cost is not None and abc < cost else "")) if abc is not None else
                 "The approved budget (ABC) is not in the data. The awarded cost stands in for it. The ABC was at least that much, so a fail here is also a fail against the ABC, while a pass is provisional.",
                 "'Similar' is judged by our six work types, a simplification of 'same major categories of work'.", "Small A and Small B contractors without similar experience may still bid within their licence cost range (IRR-52.4.2.4). Not computed here."]
        cites = list(dict.fromkeys([c for x in rows for c in x["citations"]] + [c for x in change for c in x["citations"]] + ["RA-60"]))
        data = {"contract_id": contract_id and r["contract_id"], "description": r["description"] if contract_id else description, "company": self._label(p), "partner": mate and label(mate), "as_of": as_of, "recommendation": R.recommend(rows),
                "work_type": {"type": guess, "uncertain": unsure, "model_confidence": conf, "source": src}, "abc_used": used, "abc_basis": basis, "rules": [{k: v for k, v in x.items() if k not in ("fix", "fix_citations")} for x in rows], "break_even_abc": even,
                "break_even_note": "Rules R3 and R4 hold while the ABC is at or below this." if even is not None else "Cannot be worked out from what is on file.", "relevance": R.relevance(p, guess, unsure, self.region, used), "what_would_change": change, "notes": notes}
        src_ = ([self.contract_source(data["contract_id"])] if contract_id else []) + [{"id": m["id"], "type": "synthetic", "title": label(m), "url": None} for m in members if m.get("fictional")] + [self.reg_source(c) for c in cites]
        fict = any(m.get("fictional") for m in members)
        return self._env(data, src_, "SYNTHETIC" if fict else "ENTERED_BY_CALLER", ["Advisory only, not legal advice."] + ([FICTION] if fict else ["Company figures as entered by the caller, not checked."]) + ([ARCHIVED, VERIFY] if contract_id else []),
                         data_mode_parts={"contract": "REAL" if contract_id else "ENTERED_BY_CALLER", "company": "SYNTHETIC" if fict else "ENTERED_BY_CALLER"})

    # ---- 4
    def find_partners(self, contract_id, abc=None, work_type=None, limit=5):
        r = self._get(contract_id); kind = work_type or r["work_type"]; used = abc if abc is not None else r["cost_php"]
        if used is None or kind == "UNCERTAIN": return self._env({"contract_id": r["contract_id"], "work_type": kind, "needed_contract_value": None, "total": 0, "partners": [], "note": "The work type or the cost is not known."}, [], "REAL", [HISTORY, ARCHIVED])
        need, found = money(used * R.SLCC_SHARE), defaultdict(list)
        for x in self.rows:
            if x is not r and len(x["_firms"]) == 1 and x["status"] == "Completed" and x["cost_php"] is not None and x["cost_php"] >= need and x["work_type"] == kind and not x["_firms"][0].startswith("NOID:"): found[x["_firms"][0]].append(x)
        best = {f: max(v, key=lambda x: x["effectivity_date"] or "") for f, v in found.items()}
        order = sorted(best); order.sort(key=lambda f: best[f]["effectivity_date"] or "", reverse=True)
        out = [{"contractor_id_in_source": f, "name": self.firms[f][0], "former_name": self.firms[f][1] if len(self.firms[f]) > 1 else None, "matching_contract": best[f]["contract_id"], "matching_contract_cost": best[f]["cost_php"], "started": best[f]["effectivity_date"], "matching_contracts": len(found[f])} for f in order[:limit]]
        return self._env({"contract_id": r["contract_id"], "work_type": kind, "needed_contract_value": need, "total": len(best), "sorted_by": "most recent matching contract", "partners": out, "note": HISTORY},
                         [self.contract_source(r["contract_id"])] + [self.contract_source(x["matching_contract"]) for x in out] + [self.reg_source(c) for c in ("IRR-52.2-b", "IRR-52.4.2.4")], "REAL", [HISTORY, "Region VII only. Work types come from the model.", ARCHIVED, VERIFY])

    # ---- 5
    def screen_company(self, company, as_of=None):
        if not str(company or "").strip(): raise BadInput("Give a company name or ID.")
        d = self.integrity.screen(company, as_of or self.s.today())
        src = ([{"id": d["id"], "type": "synthetic", "title": d["company"], "url": None}] + [{"id": e["source_id"], "type": "synthetic", "title": e["source"], "url": None} for e in d["path"]] + [self.reg_source(c) for c in d["citations"]]) if d["fictional"] else []
        return self._env(d, src, "SYNTHETIC" if d["fictional"] else "REAL", [FICTION, "The register is fictional and is not a government source.", "Links are followed for two steps only."] if d["fictional"] else ["We hold award history only. It says nothing about this company's standing.", "Not finding a name proves nothing."])

    # ---- 6
    def search_regulations(self, query, limit=3, method="hybrid"):
        h = self.retriever.search(str(query or "")[:400], limit, method)
        ps = [{"id": c["id"], "law": c["short"], "section": c["section"], "title": c["title"], "text": c["text"], "text_type": c["text_type"], "url": c["url"]} for c in h["passages"]]
        return self._env({"query": query, "answerable": h["answerable"], "message": None if h["answerable"] else "Not in my sources.", "passages": ps, "match": {"method": method, "keyword_coverage": h["coverage"], "meaning_similarity": h["cosine"]}},
                         [self.reg_source(x["id"]) for x in ps], "REAL", [f"{len(self.regs)} selected passages of RA 12009, its rules (IRR), RA 3019 and the Constitution, not the whole law.", "Copied from lawphil.net on 27 December 2026. [...] marks a cut. Later amendments were not checked."])

    # ---- 7
    def screen_bidders(self, contract_id=None, bidders=None, description=None, abc=None, work_type=None, as_of=None):
        """All bidders on one project, side by side, for the agency."""
        return screening.screen(self, contract_id, bidders, description, abc, work_type, as_of)

    # ---- 8
    def check_official_name(self, name):
        """Does a person's first and last name appear among elected officials? Never by surname alone."""
        from .guard import company_like
        name = " ".join(str(name or "").split())[:120]
        if company_like(name) or screening.plain(name) in self.real_names: raise BadInput("This looks up people, not companies. Give an owner's first and last name.")
        hits = self.officials.find(name)
        return self._env({"name": name, "count": len(hits), "matches": hits[:10], "message": f"Same name as {len(hits)} elected official{'s' if len(hits) != 1 else ''} on the list. Identity not established." if hits else "No elected official on the list has this first and last name. The list uses ballot names, so a person can be missed.", "note": NOTE},
                         [{"id": "OFFICIALS", "type": "public_data", "title": "Public election results: " + self.officials.meta["attribution"], "url": "https://doi.org/10.5281/zenodo.17783099"}], "REAL", [NOTE, self.officials.meta["covers"], self.officials.meta["attribution"]])

    # ---- live model
    def classify(self, text):
        head, project = split_title(text); return {**self.classifier.classify(text), "text": text, "programme_text": head, "project_text": project}


def _tool(name, description, props, required=()):
    return {"name": name, "description": description, "parameters": {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}}


_S, _N = (lambda d: {"type": "string", "description": d}), (lambda d: {"type": "number", "description": d})
_ID = {"contract_id": _S("For example 25HG0006")}
TOOL_SPECS = [
    _tool("screen_bidders", "For the government agency: pre-screen all bidders on one project against the eligibility rules and against each other. Returns an outcome per bidder (QUALIFIED, NEEDS_REVIEW, NOT_QUALIFIED), flags with law sections, and bidders that share an owner. Leave bidders out to use the fictional demo list.", {**_ID, "bidders": {"type": "array", "items": {"type": "string"}, "maxItems": 20, "description": "Optional names or IDs of fictional demo companies"}}, ["contract_id"]),
    _tool("search_contracts", "Search archived, already awarded DPWH contracts in Region VII, ranked by fit with the current company.", {"query": _S("Words that must all appear, such as a town"), "work_type": {"type": "string", "enum": LABELS}, "min_cost": _N("Lowest cost in PHP"), "max_cost": _N("Highest cost in PHP"), "limit": _N("1 to 10")}),
    _tool("get_contract", "Get one archived contract by ID: cost, status, firms awarded and the work type each model gave.", _ID, ["contract_id"]),
    _tool("assess_bid", "Apply the eligibility rules to one contract for the current company. The only source for whether the company qualifies. Returns each rule's state, the recommendation, the break-even budget and what would change the result. Pass partner to test a joint venture with a fictional demo company.", {**_ID, "partner": _S("Optional fictional partner, for example Tanglaw Civil Works"), "abc": _N("Optional approved budget in PHP, if known")}, ["contract_id"]),
    _tool("find_partners", "List real firms whose award history shows a completed contract of the same work type and the size needed. Award history only, never an endorsement.", {**_ID, "limit": _N("1 to 10")}, ["contract_id"]),
    _tool("screen_company", "Check a company against the fictional demo register and its ownership links. Real firms always return NOT_CHECKED.", {"company": _S("Name or ID")}, ["company"]),
    _tool("check_official_name", "Look up a person's first and last name in public election results. A surname alone is refused. A match is only a shared name: identity is not established, and family ties must never be inferred.", {"name": _S("First and last name, for example of a bidder's owner")}, ["name"]),
    _tool("search_regulations", "Search selected passages of RA 12009 and its IRR. Returns passages with IDs to cite, or answerable=false when the sources do not cover the question.", {"query": _S("The question in plain words")}, ["query"]),
]


def run_tool(svc, name, args, profile=None):
    """Validated entry point for the agent and MCP. Unknown tools and arguments are refused."""
    spec = next((t for t in TOOL_SPECS if t["name"] == name), None)
    if not spec: raise BadInput(f"Unknown tool {str(name)[:40]}")
    props, clean = spec["parameters"]["properties"], {}
    if not isinstance(args, dict): raise BadInput("Tool arguments must be an object.")
    for k, v in args.items():
        if k not in props: raise BadInput(f"Unknown argument {str(k)[:40]}")
        if v is None or v == "": continue
        if props[k]["type"] == "number":
            try: v = float(v)
            except (TypeError, ValueError): raise BadInput(f"{k} must be a number") from None
            if not 0 <= v < 1e15: raise BadInput(f"{k} is out of range")
            if k == "abc" and v == 0: raise BadInput("abc must be above zero")
            if k == "limit": v = int(min(max(v, 1), 10))
        elif props[k]["type"] == "array":
            if not isinstance(v, list) or not 1 <= len(v) <= 20 or not all(isinstance(x, str) for x in v): raise BadInput(f"{k} must be a list of 1 to 20 names")
            v = [x[:80] for x in v]
        else: v = str(v)[:400]
        if "enum" in props[k] and v not in props[k]["enum"]: raise BadInput(f"{k} must be one of {', '.join(props[k]['enum'])}")
        clean[k] = v
    missing = [k for k in spec["parameters"]["required"] if k not in clean]
    if missing: raise BadInput("Missing " + ", ".join(missing))
    if name == "search_contracts": clean["profile"] = profile
    if name == "assess_bid": clean["base_profile"] = profile
    return getattr(svc, name)(**clean)


def brief(name, out):
    """What the language model reads. A bidder screen keeps only the rules that are not met or not known."""
    if name != "screen_bidders": return out
    d = out["data"]; return {**out, "data": {**{k: v for k, v in d.items() if k != "ownership_links"}, "bidders": [{**{k: v for k, v in b.items() if k not in ("rules", "award_facts", "owners")}, "open_rules": [{k: r[k] for k in ("name", "state", "reason", "citations")} for r in b["rules"] if r["state"] != "MET"]} for b in d["bidders"]]}}


def summarize(name, out):
    d = out["data"]
    if name == "screen_bidders": c = d["counts"]; return f"{c['bidders']} bidders: {c['qualified']} qualified, {c['needs_review']} need review, {c['not_qualified']} not qualified" + (f", {c['not_checked']} not checked" if c["not_checked"] else "")
    if name == "search_contracts": return f"{d['total']} found" + (f", first {d['contracts'][0]['contract_id']}" if d["contracts"] else "")
    if name == "get_contract": return f"{LABEL_TEXT[d['work_type']]}, {peso(d['cost_php'])}"
    if name == "assess_bid": return d["recommendation"] + (" (" + ", ".join(f"{x['rule']} {x['state']}" for x in d["what_would_change"]) + ")" if d["what_would_change"] else "")
    if name == "find_partners": return f"{d['total']} firms with a matching contract"
    if name == "screen_company": return d["status"]
    if name == "check_official_name": return f"{d['count']} with the same name, identity not established" if d["count"] else "No match on the list"
    return ", ".join(p["id"] for p in d["passages"]) if d["answerable"] else "Not in my sources"
