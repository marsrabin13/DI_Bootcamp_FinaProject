"""Eligibility rules. Plain arithmetic and dates: no model and no LLM decides here."""
from .text import LABEL_TEXT, money, peso

SLCC_SHARE, NFCC_FACTOR, INDEX_BAND = 0.5, 15, 0.25   # the first two are law (IRR 52.4.2.4, 52.4.2.6); the 25% band is our product choice
RANK = {"NOT_MET": 0, "UNKNOWN": 1, "MET": 2}
NAMES = {"R1": "PhilGEPS Platinum registration", "R2": "Contractor licence (PCAB)", "R3": "Similar completed contract (SLCC)", "R4": "Financial capacity (NFCC)", "R5": "Not blacklisted", "R6": "Owners and relations disclosed", "R7": "Joint venture agreement and licence"}


def row(rid, state, reason, citations, fix=None, numbers=None, fix_citations=None):
    return {"id": rid, "name": NAMES[rid], "state": state, "reason": reason, "numbers": numbers, "citations": citations, "fix": fix, "fix_citations": fix_citations}


def nfcc(p):
    a, l, u = p.get("current_assets"), p.get("current_liabilities"), p.get("uncompleted_work")
    return None if None in (a, l, u) else money((a - l) * NFCC_FACTOR - u)


def valid_date(rid, until, as_of, cite, what):
    if not until: return row(rid, "UNKNOWN", f"No {what} expiry date on file.", cite, f"Add the {what} expiry date from the certificate.")
    if until >= as_of: return row(rid, "MET", f"Valid until {until}.", cite)
    return row(rid, "NOT_MET", f"Expired on {until}.", cite, f"Renew the {what}.")


def slcc(p, kind, uncertain, abc):
    cite, t, held = ["IRR-52.4.2.4", "IRR-52.4.2.5"], LABEL_TEXT[kind].lower(), (p.get("largest_completed") or {}).get(kind)
    needed = None if abc is None else money(abc * SLCC_SHARE); n = {"needed": needed, "held": held, "gap_pct": None, "work_type": kind}
    if uncertain: return row("R3", "UNKNOWN", "The model is not sure of the work type, so there is nothing safe to compare with.", cite, "Confirm the work type with the implementing office.", n)
    if needed is None: return row("R3", "UNKNOWN", "No contract cost is recorded.", cite, "Enter the approved budget (ABC).", n)
    if not held: return row("R3", "UNKNOWN", f"No completed {t} contract is declared; {peso(needed)} is needed.", cite, f"Declare the largest completed {t} contract, if there is one.", n)
    if held >= needed: return row("R3", "MET", f"Needs a completed {t} contract of {peso(needed)}; largest is {peso(held)}.", cite, None, n)
    gap = needed / held - 1; n["gap_pct"] = round(gap * 100, 1)
    if gap <= INDEX_BAND:
        return row("R3", "UNKNOWN", f"Largest is {peso(held)}, short of the {peso(needed)} needed by a gap of {n['gap_pct']}%. The law lets an old contract be adjusted to current prices, which could close a gap this small (up to 25% is our own cut-off, not the law's).", cite,
                   f"Work out the price-index adjustment for the {peso(held)} contract; it must reach {peso(needed)}.", n)
    return row("R3", "NOT_MET", f"Needs a completed {t} contract of {peso(needed)}; largest is {peso(held)} (gap {n['gap_pct']}%).", cite,
               f"Bid in a joint venture with a partner whose largest completed {t} contract is at least {peso(needed)}, or complete one of that size first.", n, ["IRR-52.2-b"])


def capacity(p, abc):
    have, cite = nfcc(p), ["IRR-52.4.2.6"]; n = {"needed": abc, "held": have, "gap_pct": None, "work_type": None}
    if have is None: return row("R4", "UNKNOWN", "Assets, liabilities or uncompleted work are missing.", cite, "Add the figures from the latest audited financial statements.", n)
    if abc is None: return row("R4", "UNKNOWN", "No contract cost is recorded.", cite, "Enter the approved budget (ABC).", n)
    text = f"Capacity is {peso(have)}; at least {peso(abc)} is needed."
    return row("R4", "MET", text, cite, None, n) if have >= abc else row("R4", "NOT_MET", text, cite, f"Raise net current assets or finish ongoing work; capacity must reach {peso(abc)}.", n)


def disclosed(p):
    v, cite = p.get("disclosures_filed"), ["RA-81", "RA-82"]
    if p.get("related_to_procuring_entity") is True: return row("R6", "NOT_MET", "A relation to the procuring agency is declared, so the required affidavit of no relation cannot be given.", cite, "Refer to the bids and awards committee; the bidder cannot give the affidavit while the relation stands.")
    if v is not False and "related_to_procuring_entity" in p and p["related_to_procuring_entity"] is None: return row("R6", "UNKNOWN", "Whether the bidder is related to the procuring agency was not answered.", cite, "Ask for the sworn affidavit on relations.")
    if v is True: return row("R6", "MET", "Declared as filed.", cite)
    fix = "File the affidavit on relations and the beneficial ownership declaration."
    return row("R6", "NOT_MET", "Declared as not filed.", cite, fix) if v is False else row("R6", "UNKNOWN", "No answer on file.", cite, fix)


def recommend(rows):
    states = {r["state"] for r in rows}
    return "DO_NOT_PURSUE" if "NOT_MET" in states else "REVIEW_REQUIRED" if "UNKNOWN" in states else "PURSUE"


def relevance(p, kind, uncertain, region, cost):
    lo, hi = p.get("preferred_min"), p.get("preferred_max")
    work = (25 if uncertain else 50) if kind in (p.get("work_types") or []) else 0; reg = 20 if region in (p.get("regions") or []) else 0
    size = 0 if None in (cost, lo, hi) else 30 if lo <= cost <= hi else 15 if lo * 0.5 <= cost <= hi * 1.5 else 0
    return {"score": work + reg + size, "parts": {"work_type": work, "region": reg, "size": size}, "note": "How well it matches the company's stated focus. Not a chance of winning."}


def joint(members, names):
    """Combine two members' rows. One partner's papers are enough for R3 and R4 (IRR 52.2(b)); every partner must pass the rest."""
    out = []
    for k in range(6):
        any_one = k in (2, 3); pair = [m[k] for m in members]
        who = sorted(range(len(pair)), key=lambda j: RANK[pair[j]["state"]], reverse=any_one)[0]; r = dict(pair[who])
        r["reason"] = f"{names[who]}: {r['reason']}" + (" Papers from any one partner are enough." if any_one else " The other partner also meets this." if r["state"] == "MET" else "")
        if any_one: r["citations"] = r["citations"] + ["IRR-52.2-b"]
        out.append(r)
    out.append(row("R7", "UNKNOWN", "No joint venture agreement or joint licence is on file.", ["IRR-52.2-b"], "Sign the joint venture agreement and get the joint licence."))
    return out
