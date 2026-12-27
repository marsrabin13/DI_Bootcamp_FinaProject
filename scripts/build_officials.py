"""Real public election results -> data/runtime/officials.csv.gz: who was elected, to what, where and when.
Keeps only names, office, place and year. Sex, votes and party are dropped. Set OFFICIALS_DIR to a local clone to skip the download."""
import csv, gzip, hashlib, io, json, os, re, urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent; OUT = ROOT / "data/runtime"
COMMIT = "b87e8fdd1f9f213ec0eda0259933894559857935"; REPO = "bettergovph/officials-network-graph"
FILES = {"winners/2025.csv.gz": "53fdb2b9b39469a68fe2cc14e701d291da4c70412e7e7eec481f10d65fb5ef78", "national/2022.json.gz": "ec9ee8d0cc745af69bd2fc7d06187ab9663deceeed25a9be62d2ccba4baf90b7", "national/2025.json.gz": "3c7580a62ea7409987510005f10eaaab475b4ac38afb0d3f5d3a5bcfbb920d45"}
SUFFIX = re.compile(r"\s+(JR|SR|II|III|IV)\.?$")
CREDIT = "Leung, R. et al. (2026), OpenHalalan: The Philippine National and Local Election Dataset, Zenodo, https://doi.org/10.5281/zenodo.17783099, ODbL v1.0, via BetterGov.ph. Derived from COMELEC results."


def get(name):
    d = os.environ.get("OFFICIALS_DIR"); raw = (Path(d) / "public/data" / name).read_bytes() if d else urllib.request.urlopen(f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/public/data/{name}", timeout=120).read()
    assert hashlib.sha256(raw).hexdigest() == FILES[name], f"{name} is not the file this project was built on"
    return gzip.decompress(raw).decode("utf-8")


def tidy(s): return " ".join(str(s or "").split())
def proper(s): return re.sub(r"\b(Of|And|The)\b", lambda m: m[0].lower(), tidy(s).title())


rows = []
for r in csv.DictReader(io.StringIO(get("winners/2025.csv.gz"))):
    m = SUFFIX.search(tidy(r["candidate_name"])); where = [proper(r["city"])] if r["city"] else []
    if r["district"] and (not r["city"] or r["district"] != "LONE"): where.append(f"{proper(r['district'])} district")
    rows.append([tidy(r["first_name"]), tidy(r["last_name"]), tidy(r["middle_name"]), " ".join(x for x in (m[1] if m else "", tidy(r["title"])) if x), proper(r["position"]), ", ".join([*where, proper(r["province"])]), 2025])
for year in (2022, 2025):
    for office, people in json.loads(get(f"national/{year}.json.gz"))["races"].items():
        for name, _party, _votes, _rank, won in people:
            if not won or office == "PARTY LIST": continue
            last, first = [tidy(x) for x in name.split(",")[:2]]; m = SUFFIX.search(" " + tidy(name.split(",")[2])) if name.count(",") > 1 else None; i = re.search(r"\s([A-Z])\.$", first)
            rows.append([first[:i.start()] if i else first, last, i[1] if i else "", m[1] if m else "", proper(office), "Philippines", year])
rows.sort(key=lambda r: (r[1], r[0], r[2], r[4], r[5], r[6])); buf = io.StringIO(); w = csv.writer(buf, lineterminator="\n"); w.writerow(["first", "last", "middle", "suffix_title", "office", "place", "year_elected"]); w.writerows(rows)
(OUT / "officials.csv.gz").write_bytes(gzip.compress(buf.getvalue().encode("utf-8"), 9, mtime=0))
(OUT / "officials_meta.json").write_text(json.dumps({"rows": len(rows), "by_office": dict(Counter(r[4] for r in rows).most_common()), "years": [2022, 2025], "source": f"github.com/{REPO}", "commit": COMMIT[:7], "licence": "ODbL v1.0", "attribution": CREDIT,
    "covers": "Winners of the 2025 local and House district elections, senators elected in 2022 and 2025, and the President and Vice President elected in 2022. No party-list members and no appointed officials."}, indent=1))
(OUT / "OFFICIALS_LICENCE.txt").write_text(f"""officials.csv.gz is a database derived from real, public election results.

Credit: {CREDIT}
Taken from github.com/{REPO}, commit {COMMIT[:7]}.
Changes: only winners were kept; sex, votes and party were removed; office and place names were put in ordinary capitals.

This database is made available under the Open Database License (ODbL) v1.0:
https://opendatacommons.org/licenses/odbl/1-0/
If you share it, or a database made from it, keep this credit and the same licence.

A person on this list won an election. The list says nothing about their conduct, business or family.
""")
print(len(rows), "officials,", (OUT / "officials.csv.gz").stat().st_size, "bytes")
