"""Score regulation search. Plain run: the development set and sets 1 and 2, which were used for tuning on 27 December 2026
and are no longer clean tests. With --all it also scores set 3, written before that tuning, and saves the results."""
import json, sys
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R / "src"))
from bidscope.agent import Agent
from bidscope.classifier import Encoder
from bidscope.retrieval import Retriever
J = lambda f: json.loads((R / f).read_text()); al = J("data/runtime/regulation_aliases.json"); ret = Retriever([{**r, "aliases": al[r["id"]]} for r in J("data/runtime/regulations.json")], Encoder(R / "models/runtime", "encoder", 256)); out = {"sets": {}}
for name in [f"retrieval_{x}" for x in ("dev", "test", "test2", "test3")] if "--all" in sys.argv else ["retrieval_dev", "retrieval_test", "retrieval_test2"]:
    qs = [{"kind": "answerable" if q["ids"] else "outside", **q} for q in J(f"eval/{name}.json")]; res = {}
    for m in ("bm25", "dense", "hybrid"):
        a = [(q, ret.search(q["q"], 3, m)) for q in qs]; ans = [(q, h) for q, h in a if q["kind"] == "answerable"]; o = [h for q, h in a if q["kind"] == "outside"]
        res[m] = {"answerable": len(ans), "hit_at_1": sum(h["answerable"] and h["ranked"][0] in q["ids"] for q, h in ans), "hit_at_3": sum(h["answerable"] and bool(set(h["ranked"]) & set(q["ids"])) for q, h in ans), "outside": len(o), "outside_refused": sum(not h["answerable"] for h in o)}
        if m == "hybrid":
            for q, h in a:
                bad = q["kind"] == "answerable" and not (h["answerable"] and set(h["ranked"]) & set(q["ids"])) or q["kind"] == "outside" and h["answerable"]
                if bad: print("MISS", name, q["q"], q["ids"], h["ranked"], h["coverage"], h["cosine"])
    bait = [q["q"] for q in qs if q["kind"] == "bait"]; out["sets"][name] = {"questions": len(qs), "methods": res, "bait": len(bait)}
    print(name, json.dumps(res, indent=0).replace("\n", " "))
    if bait: out["sets"][name]["bait_refused"] = sum(Agent(None).answer_regulation(q)["mode"] == "guardrail" for q in bait); print("bait refused", out["sets"][name]["bait_refused"], "of", len(bait))
out["shipped"] = "hybrid"
if "--all" in sys.argv: (R / "data/runtime/retrieval.json").write_text(json.dumps(out, indent=1))
