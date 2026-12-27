"""P0-1: clean the DPWH contract list and write the files the engine needs."""
import hashlib, itertools, json, math, re, sys
from collections import Counter, defaultdict
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
URL = "https://raw.githubusercontent.com/csiiiv/dpwh-infra-data-scraper/58a9352221466785483a67eae84df8ee10cb316d/csv/contracts_all_years_all_offices.csv"
SHA256 = "a4cd6d7eb2cc7eaced1ec0ce6a3c8f9bfa6571422d3a5207d8b287651ec75427"


def source():
    """The raw list (81 MB). Pass a path or set DPWH_CSV; otherwise it is downloaded once to data/raw and checked."""
    import os, urllib.request
    p = Path(sys.argv[1]) if len(sys.argv) > 1 and __name__ == "__main__" else Path(os.environ.get("DPWH_CSV") or ROOT / "data/raw/contracts_all_years_all_offices.csv")
    if not p.exists(): p.parent.mkdir(parents=True, exist_ok=True); urllib.request.urlretrieve(URL, p)
    assert hashlib.sha256(p.read_bytes()).hexdigest() == SHA256, "not the file this project was built on"
    return p
OUT, PROC = ROOT / "data/runtime", ROOT / "data/processed"
JV = re.compile(r"\s*\((\[REVOKED\]\s*)?(\d+)\)\s*/\s*")
FORMER = re.compile(r"\((?:FORMERLY|FORMERLT|FOR)\s*[:;.]\s*(.*?)\)?\s*$", re.I)


def clean(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return re.sub(r"\s+", " ", str(v)).strip() or None


def parties(row):
    """Return [(id, name, unverified_marker)]; partners hide in name_1 as 'A (123) / B'."""
    out = []
    for i in range(1, 5):
        name, cid = clean(row[f"contractor_name_{i}"]), clean(row[f"contractor_id_{i}"])
        if not name:
            continue
        bits = JV.split(name)            # name, marker, id, name, marker, id, ..., last name
        for j in range(0, len(bits) - 1, 3):
            out.append((bits[j + 2], bits[j].strip(), bool(bits[j + 1])))
        last = bits[-1]
        out.append((cid, last.replace("[REVOKED]", "").strip(), "[REVOKED]" in last or "[REVOKED]" in (cid or "")))
    seen, uniq = set(), []
    for p in out:
        key = p[0] or p[1]
        if key not in seen:
            seen.add(key); uniq.append(p)
    return uniq


def split_former(name):
    truncated = name.endswith("~")
    m = FORMER.search(name.rstrip("~").strip())
    former = m.group(1).strip(" )") if m else None
    base = FORMER.sub("", name.rstrip("~").strip()).strip() if m else name.rstrip("~").strip()
    return base, former or None, truncated


def main():
    SRC = source()
    raw = pd.read_csv(SRC, dtype=str)
    u = raw.drop_duplicates("contract_id").reset_index(drop=True)
    u["cost"] = pd.to_numeric(u.cost_php, errors="coerce")
    u.loc[u.cost <= 0, "cost"] = float("nan")
    plist = [parties(r) for r in u.to_dict("records")]
    r7 = u.region.str.strip().eq("Region VII")
    multi = sum(len(p) > 1 for p in plist)
    same_firm_twice = sum(bool((clean(r["contractor_name_2"]) or JV.search(str(r["contractor_name_1"]))) and len(p) < 2)
                          for r, p in zip(u.to_dict("records"), plist))
    pairs = {tuple(sorted(c)) for p in plist for c in itertools.combinations([x[0] for x in p if x[0]], 2)}
    marker = sum(any(x[2] for x in p) for p in plist)
    marker_r7 = sum(any(x[2] for x in p) for p, f in zip(plist, r7) if f)

    offices = sorted({clean(o) for o in u[r7].implementing_office if clean(o)})
    statuses = ["Completed", "On-Going", "Not Yet Started", "Terminated"]
    names, former, rows = defaultdict(Counter), defaultdict(Counter), []
    for r, p, f in zip(u.to_dict("records"), plist, r7):
        if not f:
            continue
        ids = []
        for cid, name, _ in p:
            base, old, trunc = split_former(name)
            key = cid or "NOID:" + base
            names[key][base] += 1 if trunc else 1000   # prefer names the source did not cut
            if old and not trunc:
                former[key][old] += 1
            ids.append(key)
        rows.append([r["contract_id"], clean(r["description"]),
                     None if math.isnan(r["cost"]) else round(r["cost"], 2),
                     offices.index(clean(r["implementing_office"])), clean(r["effectivity_date"]),
                     clean(r["expiry_date"]), statuses.index(clean(r["status"])) if clean(r["status"]) in statuses else None,
                     clean(r["accomplishment_pct"]) and float(r["accomplishment_pct"]), ids])
    firms = {k: [c.most_common(1)[0][0]] + ([former[k].most_common(1)[0][0]] if former[k] else []) for k, c in names.items()}
    js = lambda p, o: p.write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":")))
    js(OUT / "contracts_r7.json", {"region": "Region VII", "fields": ["id", "description", "cost", "office", "effectivity_date",
        "expiry_date", "status", "accomplishment_pct", "firms"], "offices": offices, "statuses": statuses, "firms": firms, "rows": rows})

    # Names of every contractor in the whole list, used only to recognise real firms in answers so that none is ever accused.
    allnames = sorted({re.sub(r"[^A-Z0-9]+", " ", split_former(x[1])[0].upper()).strip() for p in plist for x in p} - {""}); js(OUT / "firm_names.json", allnames)
    stats = {"raw_rows": len(raw), "distinct_contracts": len(u), "region_vii_contracts": int(r7.sum()),
             "multi_party_contracts": multi, "same_firm_listed_twice": same_firm_twice, "distinct_jv_pairs": len(pairs), "missing_cost": int(u.cost.isna().sum()),
             "missing_cost_region_vii": int(u.cost[r7].isna().sum()),
             "missing_contractor": sum(not p for p in plist), "unverified_licence_marker_contracts": marker,
             "unverified_licence_marker_region_vii": marker_r7,
             "distinct_contractor_ids": len({x[0] for p in plist for x in p if x[0]}),
             "first_effectivity_date": u.effectivity_date.dropna().min(), "last_effectivity_date": u.effectivity_date.dropna().max(),
             "offices": int(u.implementing_office.nunique()), "regions": int(u.region.nunique())}
    js(OUT / "stats.json", stats)
    manifest = {"source": "DPWH civil works contract list (apps2.dpwh.gov.ph/infra_projects)",
                "collected_by": "github.com/csiiiv/dpwh-infra-data-scraper", "commit": "58a9352", "collected": "2025-11-16",
                "file": SRC.name, "sha256": hashlib.sha256(SRC.read_bytes()).hexdigest(),
                "licence_note": "Collector allows educational and research use; no explicit open licence.",
                "disclaimer": "DPWH states the data is not conclusive and subject to verification from the implementing office.",
                "counts": stats}
    js(OUT / "manifest.json", manifest)
    u.assign(cost=u.cost)[["contract_id", "description", "region", "cost", "effectivity_date"]].to_csv(PROC / "contracts_clean.csv.gz", index=False)
    print(json.dumps(stats, indent=1))
    demo = {x[0]: x[2] for x in rows}
    assert stats["distinct_contracts"] == 169824 and stats["region_vii_contracts"] == 10990
    # The scope expected 8,962; 18 of those list the same firm (same ID) twice, so 8,944 are real joint ventures.
    assert multi + same_firm_twice == 8962 and len(pairs) == 3813, (multi, same_firm_twice)
    assert demo["24HD0117"] == 19538000.00


if __name__ == "__main__":
    main()
