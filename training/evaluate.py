"""Score the saved models on the held-out test slices. Re-running gives the same metrics.json. Nothing here is tuned."""
import json, sys
from pathlib import Path
import joblib, numpy as np, pandas as pd
from sklearn.metrics import cohen_kappa_score, confusion_matrix, precision_recall_fscore_support
sys.path.insert(0, str(Path(__file__).parent)); sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
from common import *
from keyword_rules import keyword, keyword_clean

D = ROOT / "data"
MODELS = ["keyword", "keyword_clean", "tfidf_lr", "frozen_minilm_lr", "finetuned_minilm"]
LIVE = ROOT / "models/runtime"
SLICES = {"random": "Random contracts (as the data really looks)", "hard": "Titles with programme text (hard cases)", "rare": "Rare types (picked by keyword, so it favours the keyword baseline)"}


def predict_all(texts):
    texts = np.asarray(list(texts), dtype=object); set_seed(); tok = tokenizer(); log = json.loads((ROOT / "models/train_log.json").read_text())
    p = {n: np.array([LABELS.index(f(t)) for t in texts]) for n, f in [("keyword", keyword), ("keyword_clean", keyword_clean)]}
    p["tfidf_lr"] = joblib.load(ROOT / "models/tfidf_lr.joblib").predict(texts)
    p["frozen_minilm_lr"] = joblib.load(ROOT / "models/frozen_minilm_lr.joblib").predict(run(Classifier().load_base(), tok, texts, "embed"))
    pr = softmax(run(load_tuned(), tok, texts), log["temperature"]); p["finetuned_minilm"] = pr.argmax(1)
    return p, pr.max(1), log


def macro(y, p):
    """Macro-F1 over the work types that occur in y."""
    present = np.unique(y); f = precision_recall_fscore_support(y, p, labels=present, zero_division=0)[2]
    return float(f.mean())


def score(y, p, reps=2000):
    g = np.random.default_rng(SEED); b = []
    for _ in range(reps):
        i = g.integers(0, len(y), len(y)); b.append(macro(y[i], p[i]))
    lo, hi = np.percentile(b, [2.5, 97.5])
    return {"macro_f1": round(macro(y, p), 6), "macro_f1_ci95": [round(float(lo), 4), round(float(hi), 4)], "accuracy": round(float((y == p).mean()), 4), "errors": int((y != p).sum()), "n": int(len(y))}


def main():
    blind = pd.read_csv(D / "labels_test_blind.csv"); a, b = (pd.read_csv(D / f"labels_test_pass{x}.csv").set_index("item_no").label for x in "AB")
    a, b = a.loc[blind.item_no], b.loc[blind.item_no]; assert set(a) | set(b) <= set(LABELS) | {"UNCLEAR"}
    kappa = float(cohen_kappa_score(a, b)); dis = blind.assign(passA=a.values, passB=b.values); dis = dis[dis.passA != dis.passB]
    dis.to_csv(D / "label_disagreements.csv", index=False); fin = D / "labels_test_final.csv"
    if not len(dis): pd.DataFrame({"item_no": blind.item_no, "label": a.values}).to_csv(fin, index=False)
    main300 = blind.merge(pd.read_csv(D / "labels_test_key.csv")).merge(pd.read_csv(fin))
    rare = pd.read_csv(D / "labels_test_rare_blind.csv").merge(pd.read_csv(D / "labels_test_rare_key.csv")).merge(pd.read_csv(D / "labels_test_rare.csv"))
    assert len(main300) == 300 and len(rare) == 60
    t = pd.concat([main300, rare], ignore_index=True); pred, conf, log = predict_all(t.description); thr = log["abstain_threshold"]
    ok = (t.label != "UNCLEAR").to_numpy(); y = np.array([LABELS.index(l) if l in LABELS else -1 for l in t.label]); sl = t.slice.to_numpy()
    out = {"labels": LABELS, "label_source": "Claude-annotated labels. No human or expert has checked them yet.", "n_train": log["n_train"], "n_validation": log["n_validation"], "seed": SEED,
           "agreement": {"cohens_kappa": round(kappa, 4), "disagreements": int(len(dis)), "items": 300, "caveat": "Both passes come from the same underlying model (Claude) following the same written rules, and annotator B had seen annotator A's class totals before writing. This shows consistency, not correctness. No human or expert has checked the labels yet."},
           "validation": log["validation"], "shipped": log["shipped"], "temperature": log["temperature"], "abstain_threshold": thr, "abstain_rule": log["abstain_rule"], "slices": {}}
    for s, title in SLICES.items():
        m = ok & (sl == s); accept = conf[m] >= thr
        out["slices"][s] = {"title": title, "n": int(m.sum()), "unclear_not_scored": int((~ok & (sl == s)).sum()), "support": {l: int((y[m] == i).sum()) for i, l in enumerate(LABELS)},
                            "models": {k: score(y[m], pred[k][m]) for k in MODELS},
                            "abstain": {"answered": int(accept.sum()), "abstained": int((~accept).sum()), "accuracy_when_answered": round(float((pred["finetuned_minilm"][m] == y[m])[accept].mean()), 4)}}
    if (LIVE / "classifier.int8.onnx").exists():  # the compressed model the API really serves
        from bidscope.classifier import Classifier as Live
        live = Live(LIVE); q = np.array([live.probabilities(x)[0].argmax() for x in t.description]); out["served_int8"] = {s: score(y[ok & (sl == s)], q[ok & (sl == s)]) for s in SLICES}; print("served int8", out["served_int8"])
    # Paired comparison over every scored test item: who is right where the other is wrong (exact two-sided sign test).
    from scipy.stats import binomtest
    good = {k: pred[k][ok] == y[ok] for k in MODELS}; ft = good["finetuned_minilm"]
    out["paired_vs_finetuned_all_slices"] = {k: {"only_finetuned_right": int((ft & ~g).sum()), "only_other_right": int((~ft & g).sum()), "p_value": round(float(binomtest(int((ft & ~g).sum()), int((ft != g).sum())).pvalue), 4)} for k, g in good.items() if k != "finetuned_minilm"}
    out["errors_all_slices"] = {k: int((~g).sum()) for k, g in good.items()}; out["scored_all_slices"] = int(ok.sum())
    m = ok & np.isin(sl, ["random", "hard"]); out["per_class_note"] = "Random and hard slices together. The rare slice is separate."
    out["per_class"], out["confusion"] = {}, {}
    for name, mk in [("random_and_hard", m), ("rare", ok & (sl == "rare"))]:
        out["per_class"][name] = {}
        for k in MODELS:
            pr, rc, f, n = precision_recall_fscore_support(y[mk], pred[k][mk], labels=range(6), zero_division=0)
            out["per_class"][name][k] = {l: {"precision": round(float(pr[i]), 4), "recall": round(float(rc[i]), 4), "f1": round(float(f[i]), 4), "n": int(n[i])} for i, l in enumerate(LABELS)}
        out["confusion"][name] = {k: confusion_matrix(y[mk], pred[k][mk], labels=range(6)).tolist() for k in MODELS}
    u = ~ok; out["unclear_items"] = {"n": int(u.sum()), "model_abstained": int((conf[u] < thr).sum())}
    thin = [l for i, l in enumerate(LABELS) if (y[m] == i).sum() < 15]; out["thin_classes_random_and_hard"] = thin
    (ROOT / "data/runtime/metrics.json").write_text(json.dumps(out, separators=(",", ":")))
    err = t.assign(predicted=[LABELS[i] for i in pred["finetuned_minilm"]], confidence=conf.round(3)); err[ok & (err.label != err.predicted)].to_csv(ROOT / "models/test_errors.csv", index=False)
    print("kappa", kappa, "disagreements", len(dis), "shipped", out["shipped"], "threshold", thr, "thin classes (<15 test items in random+hard):", thin)
    for s in SLICES: print(s, out["slices"][s]["n"], out["slices"][s]["support"], out["slices"][s]["abstain"]); [print("  ", k, v) for k, v in out["slices"][s]["models"].items()]
    print(out["paired_vs_finetuned_all_slices"], out["errors_all_slices"]); print("unclear", out["unclear_items"])


if __name__ == "__main__": main()
