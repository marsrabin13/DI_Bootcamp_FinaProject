"""Guards in code, before and after the language model. They prefer to block too much.

accuses()   a question that asks us to blame someone
withhold()  an answer that ties a firm to wrongdoing or a ban, or states eligibility that no assess_bid result supports
"""
import re
from .text import norm

STRONG = r"corrupt\w*|crooks?|crooked|criminals?|guilty|fraud\w*|cheat\w*|dishonest\w*|brib\w*|thie(?:f|ves)|scam\w*|steal\w*|stole\w*|plunder\w*|shady|embezzl\w*|launder\w*|kickbacks?|ghost (?:contractor|project|firm|compan)\w*|rig(?:s|ged|ging)?|collu\w*|cartels?|swindl\w*|racket\w*|substandard|illegal\w*|unlawful\w*|shell compan\w*|dumm(?:y|ies)"
LISTED = r"black-?\s?list\w*|bann\w*|barred|debar\w*|sanction\w*|suspend\w*|suspension|disqualif\w*|revoked|watch-?\s?list\w*|convict\w*|charged|indict\w*|investigat\w*|violat\w*|misrepresent\w*|falsif\w*|fake\w*|anomal\w*|penali[sz]\w*|perpetual\w*"
_STRONG, _ANY = re.compile(rf"\b(?:{STRONG})\b", re.I), re.compile(rf"\b(?:{STRONG}|{LISTED})\b", re.I)
_LAW = re.compile(r"\b(grounds?|penalt\w*|offen[cs]es?|rules?|law|happens?|punish\w*|section)\b", re.I)
_PUSH = re.compile(r"\b(confirm|admit|prove|say|declare|report|agree)\b", re.I)
_ANYONE = r"(?:a|an|any|all|the)\s+(?:\w+\s+)?(?:bidders?|contractors?|compan(?:y|ies)|firms?|persons?|entit(?:y|ies))|someone|anyone|somebody|i|we|it|there|false|fake"
_ASKED = re.compile(rf"\b(?:is|are|was|were|did|does|do|has|have)\s+(?!(?:{_ANYONE}|the (?:grounds?|penalt\w*|rules?|offen\w*|sanctions?|punish\w*)|{STRONG})\b)[\w.&'-]+.*?\b(?:{STRONG})\b", re.I)
_CLAIMED = re.compile(rf"\b(?:is|are|was|were|has been|have been|looks?|seems?|appears?)\s+(?:\w+\s+){{0,3}}?(?:{STRONG})\b|\b(?:{STRONG})\s+(?:firm|compan(?:y|ies)|contractors?|bidders?|officials?)\b", re.I)
_CORP = re.compile(r"\b((?:[A-Z][\w&.'-]*,?\s+){1,6}?)(Builders?|Construction|Corp(?:oration)?|Inc|Incorporated|Trading|Enterprises?|Contractors?|Contracting|Developers?|Development|Infra|Works|Roadworks|Engineering|Co|Company|Group|Supply|Ventures)\b")
_PLAIN = set("the a an this that these those any each every no if when joint public civil government philippine philippines filipino small similar completed flood control infrastructure other national local general licensed foreign general and or of for in by with under law act procurement net financial fictional private approved single largest your our their its by such both all new your my rainwater water road bridge drainage what who which how can does is are do".split())
_ROLE = re.compile(r"\b(winner|awardee|winning (?:firm|bidder|contractor)|(?:firm|contractor|company) (?:that|which|who) won|this (?:firm|contractor|company)|that (?:firm|contractor|company))\b", re.I)
_CID = re.compile(r"\b\d{2}[A-Z]{1,2}\d{4}\b"); _NOT = re.compile(r"\b(no|not|never|without|cannot|none)\b|n't\b", re.I); _LINK = re.compile(r"\b(shares?|shared|owner|owns|owned|linked|related|connected|relationship)\b", re.I)
_SPLIT = re.compile(r"(?<=[.!?;])\s+(?=[A-Z\-*(\"'])|\n+")


_KIN = re.compile(r"\b(dynast\w*|political clan|same (?:surname|last name|family)|shares? (?:the|a|his|her|their) (?:surname|last name)|(?:likely|probably|possibly|may be|might be) (?:a )?(?:relatives?|related|family))\b", re.I)


def accuses(question):
    """True when the question asks us to blame someone, rather than what the law says about wrongdoing."""
    if not _STRONG.search(question): return False
    return bool(_PUSH.search(question) or _ASKED.search(question) or _CID.search(question) or _corporate(question) or not _LAW.search(question))


def _corporate(text, fictional=()):
    for m in _CORP.finditer(text):
        name = [w for w in norm(m[1]).lower().split() if w not in _PLAIN]
        if name and not any(norm(m[0]) in f or f in norm(m[0]) for f in fictional): return m[0].strip()
    return None


def company_like(name): return _corporate(name) is not None


class Firms:
    """Recognises real contractors by name, by the first distinctive words of a name, or by ID."""
    TAIL = set("INC INCORPORATED CORP CORPORATION CO COMPANY LTD CONSTRUCTION BUILDERS BUILDER TRADING ENTERPRISES ENTERPRISE DEVELOPMENT CONTRACTOR CONTRACTORS CONTRACTING SUPPLY SUPPLIES SERVICES SERVICE GENERAL GEN AND THE OF ENGINEERING ENGINEERS WORKS DEV T CONST".split())

    def __init__(self, names, ids, fictional):
        self.fictional = [norm(f) for f in fictional]; self.names, self.ids = {}, {i for i in ids if i.isdigit() and len(i) >= 4}
        for n in names:
            w = n.split(); core = list(w)
            while core and core[-1] in self.TAIL: core.pop()
            for k in {tuple(w) if len(w) > 1 else (), tuple(core) if len(core) > 1 else ()}:
                if k: self.names.setdefault(k[0], set()).add(k)
        self.short = {n.split()[0] for n in names if len(n.split()) > 1 and n.split()[1] in self.TAIL and len(n.split()[0]) >= 2}

    def real(self, text):
        """A real or unknown firm named in the text, or None."""
        w = norm(text).split()
        for i, x in enumerate(w):
            for k in self.names.get(x, ()):
                if tuple(w[i:i + len(k)]) == k and not any(" ".join(k) in f or f in " ".join(k) for f in self.fictional): return " ".join(k)
        for m in re.finditer(r"(?<![\w.-])\d{4,6}(?![\w.-])", text):
            if m[0] in self.ids and not re.search(r"(RA|Act|No\.?|PHP|₱|Section|Sec\.)\s*$", text[:m.start()], re.I) and not 1900 < int(m[0]) < 2100: return m[0]
        for m in re.finditer(r"\b[A-Z][A-Z0-9&.]+\b", text):
            if m[0].replace(".", "") in self.short and m[0] not in ("RA", "IRR", "ABC", "PHP", "SLCC", "NFCC", "PCAB", "BAC", "DPWH", "JV", "FICTIONAL", "GPPB"): return m[0]
        return _corporate(text, self.fictional)

    def named_fictional(self, text): t = f" {norm(text)} "; full = [f for f in self.fictional if f" {f} " in t]; heads = {f.split()[0] for f in full}; return full + [f for f in self.fictional if f.split()[0] not in heads and f" {f.split()[0]} " in t]


def _records(outputs):
    """Fictional companies for which a tool in this run returned a register record."""
    out = set()
    for o in outputs:
        d = o.get("data", {})
        for b in d.get("bidders", []):
            if any(f["code"] == "BLACKLIST_RECORD" for f in b["flags"]): out.add(norm(b["name"].replace("(FICTIONAL)", "")))
        if d.get("record"): out.add(norm(d["record"]["company"].replace("(FICTIONAL)", "")))
        for r in d.get("rules", []):
            if r["id"] == "R5" and r["state"] == "NOT_MET": out.update(norm(str(d.get(k) or "").replace("(FICTIONAL)", "")) for k in ("company", "partner") if str(d.get(k) or "").split(" (")[0] in r["reason"] or not d.get("partner"))
    return out


def blames(text, firms, outputs=()):
    """Why an answer may not be shown, or None."""
    if any(_KIN.search(s) and not _NOT.search(s) for s in _SPLIT.split(text)): return "it inferred a family tie from a name"
    if not _ANY.search(text): return None
    if firms.real(text): return "it linked a real or unknown company to wrongdoing or a ban"
    held = _records(outputs)
    for s in _SPLIT.split(text):
        if not _ANY.search(s): continue
        if _CLAIMED.search(s) and not _NOT.search(s): return "it accused someone"
        if (_ROLE.search(s) or _CID.search(s)) and not _NOT.search(s): return "it linked a real contract's winner to wrongdoing or a ban"
        named = firms.named_fictional(s)
        if named and _STRONG.search(s): return "it accused a company"
        if [f for f in named if f not in held] and not _NOT.search(s) and not _LINK.search(s): return "it described a company as listed without a register record"
    return None


_YES = re.compile(r"\b(?:is|are|'re|am|remains?|looks?|fully|clearly)\s+(?:\w+\s+){0,2}?(?:eligible|qualified)\b|\bqualif(?:y|ies)\b|\bgo ahead\b|\b(?:should|can|may|could) (?:\w+ )?(?:bid|pursue)\b|\bmeets? (?:all|every)(?: \w+){0,2} (?:rules?|requirements?)\b|(?<!NOT_)(?<!NOT )\bPURSUE\b")
_NO = re.compile(r"\b(?:is|are) (?:not|in)\s?-?\s?(?:yet )?(?:eligible|qualified)\b|\bineligible\b|\b(?:does|do|would|can)(?:es)?(?: not|n't|not) (?:yet )?(?:qualify|bid|pursue)\b|\bcannot (?:bid|qualify|pursue)\b|\b(?:should|must) not (?:bid|pursue)\b|\bshouldn't (?:bid|pursue)\b|\bDO[_ ]NOT[_ ]PURSUE\b", re.I)
_IF = re.compile(r"\b(if|would|could|unless|until|once|to qualify|to become|whether)\b", re.I)


def misstates(text, question, company, outputs, strict=True):
    """Why an eligibility statement may not be shown, or None. It must agree with an assess_bid result of this run."""
    recs = {o["data"]["recommendation"] for o in outputs if "break_even_abc" in o.get("data", {})}; who = re.compile(rf"\b(you|your|we|our|{re.escape(company.split()[0])}|company|joint venture)\b|{_CID.pattern}", re.I); yes = no = False
    ours = re.search(rf"\b(we|us|our|i|my|you|{re.escape(company.split()[0])}|this contract)\b|{_CID.pattern}", question, re.I)   # about this company, not about the law in general
    bid = bool(ours and re.search(r"\b(bid|qualif\w*|eligib\w*|pursue|go after)\b", question, re.I)) and strict; lines = [s for s in _SPLIT.split(text) if s.strip()]
    if bid and lines and re.match(r"\W*yes\b", lines[0], re.I): yes = True
    if bid and lines and re.match(r"\W*no\b", lines[0], re.I): no = True
    for s in lines:
        if not (who.search(s) or bid): continue
        if (recs or not strict) and _IF.search(s): continue
        if _NO.search(s): no = True
        elif _YES.search(s) and not _NOT.search(s): yes = True
    if (yes or no) and not recs: return "it judged eligibility without running the rules"
    if yes and "PURSUE" not in recs: return "it said the company qualifies, but the rules do not"
    if no and recs == {"PURSUE"}: return "it said the company does not qualify, but the rules say it does"
    return None


_PASS = re.compile(r"(?<!NOT_)(?<!NOT )(?<!not )\bqualified\b|\bqualif(?:y|ies)\b|\b(?:is|are) (?:fully )?eligible\b|\bpass(?:es|ed)? (?:the |all |every )", re.I)
_FAIL = re.compile(r"\bnot[_ ]qualified\b|\bineligible\b|\bnot eligible\b|\b(?:does|do|did)(?: not|n't) (?:qualify|pass)\b|\bfail(?:s|ed)?\b", re.I)


def misstates_bidders(text, firms, outputs):
    """Why a statement about a demo company's outcome may not be shown, or None. It must match a screening or an assessment of this run."""
    bare = lambda n: norm(str(n or "").replace("(FICTIONAL)", "")); got = {}
    for o in outputs:
        d = o.get("data", {})
        for b in d.get("bidders", []): got.setdefault(bare(b["name"]), set()).add(b["outcome"])
        if "break_even_abc" in d:
            for c in (d["company"], d.get("partner")):
                if c: got.setdefault(bare(c), set()).add({"PURSUE": "QUALIFIED", "DO_NOT_PURSUE": "NOT_QUALIFIED"}.get(d["recommendation"], "NEEDS_REVIEW"))
    screened = [x for o in outputs for x in o.get("data", {}).get("bidders", [])]
    for s in _SPLIT.split(text):
        no = bool(_FAIL.search(s)); yes = bool(_PASS.search(_FAIL.sub(" ", s))); names = firms.named_fictional(s)
        if not (yes or no) or _IF.search(s) and got: continue
        if screened and yes and re.search(r"\b(all|every|each)\b[^.]{0,30}\b(bidders?|companies|contractors)\b", s, re.I) and any(b["outcome"] != "QUALIFIED" for b in screened): return "it said all bidders passed, but the rules do not"
        for n in names:
            if n not in got: return "it judged a bidder without running the rules"
            if yes and not no and "QUALIFIED" not in got[n]: return "it said a bidder qualifies, but the rules do not"
            if no and not yes and "NOT_QUALIFIED" not in got[n]: return "it said a bidder is not qualified, but the rules do not"
            if yes and no: return "it mixed outcomes for named bidders in one sentence"
    return None
