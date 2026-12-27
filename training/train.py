"""Train three models on the labelled training rows and choose settings on validation only. Never opens the test set."""
import argparse, copy, json, sys, time
from pathlib import Path
import joblib, numpy as np, torch
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, log_loss
from sklearn.pipeline import make_pipeline, make_union
from safetensors.torch import save_file
sys.path.insert(0, str(Path(__file__).parent)); sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
from common import *
from keyword_rules import keyword, keyword_clean

OUT = ROOT / "models"; OUT.mkdir(exist_ok=True)


def scores(y, p):
    return {"macro_f1": round(float(f1_score(y, p, average="macro", labels=range(6), zero_division=0)), 4), "accuracy": round(float(accuracy_score(y, p)), 4)}


def finetune(tr, ytr, va, yva, lr, epochs, bs=16, head_lr=1e-3, wd=0.01):
    set_seed(); tok = tokenizer(); model = Classifier().load_base()
    steps = epochs * int(np.ceil(len(tr) / bs))
    opt = torch.optim.AdamW([{"params": model.encoder.parameters(), "lr": lr}, {"params": model.head.parameters(), "lr": head_lr}], weight_decay=wd)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min((s + 1) / max(1, steps * 0.1), max(0.0, (steps - s) / (steps * 0.9))))
    g = np.random.default_rng(SEED); best, hist = None, []
    for ep in range(1, epochs + 1):
        model.train(); t0, tot = time.time(), 0.0
        perm = g.permutation(len(tr))
        for i in range(0, len(perm), bs):
            ix = perm[i:i + bs]
            loss = torch.nn.functional.cross_entropy(model(*encode(tok, tr[ix])), torch.tensor(ytr[ix]))
            opt.zero_grad(); loss.backward(); torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0); opt.step(); sched.step(); tot += loss.item() * len(ix)
        z = run(model, tok, va); s = scores(yva, z.argmax(1)); s["log_loss"] = round(float(log_loss(yva, softmax(z), labels=range(6))), 4)
        hist.append({"lr": lr, "epoch": ep, "train_loss": round(tot / len(tr), 4), **s, "seconds": round(time.time() - t0, 1)}); print(hist[-1], flush=True)
        key = (s["macro_f1"], -s["log_loss"])
        if best is None or key > best[0]: best = (key, copy.deepcopy(model.state_dict()), ep)
    return best, hist


def main():
    a = argparse.ArgumentParser(); a.add_argument("--lrs", default="3e-5,6e-5"); a.add_argument("--epochs", type=int, default=8); a = a.parse_args()
    tr, va = load_trainval(); ytr, yva = (np.array([LABELS.index(l) for l in d.label]) for d in (tr, va))
    xtr, xva = tr.description.to_numpy(dtype=object), va.description.to_numpy(dtype=object)
    log = {"n_train": len(tr), "n_validation": len(va), "seed": SEED, "max_len": MAX_LEN}
    val = {n: scores(yva, [LABELS.index(f(t)) for t in xva]) for n, f in [("keyword", keyword), ("keyword_clean", keyword_clean)]}; print(val, flush=True)

    def pick(make, x, xv):
        best = None
        for c in [0.3, 1, 3, 10, 30, 100]:
            m = make(c).fit(x, ytr); s = scores(yva, m.predict(xv)); s["log_loss"] = round(float(log_loss(yva, m.predict_proba(xv), labels=range(6))), 4)
            k = (s["macro_f1"], -s["log_loss"])
            if best is None or k > best[0]: best = (k, m, c, s)
        return best
    tfidf = pick(lambda c: make_pipeline(make_union(TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True), TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True)),
                 LogisticRegression(C=c, max_iter=3000, class_weight="balanced")), xtr, xva)
    joblib.dump(tfidf[1], OUT / "tfidf_lr.joblib"); val["tfidf_lr"] = {**tfidf[3], "C": tfidf[2]}; print("tfidf", val["tfidf_lr"], flush=True)
    set_seed(); base, tok = Classifier().load_base(), tokenizer()
    etr, eva = run(base, tok, xtr, "embed"), run(base, tok, xva, "embed")
    fro = pick(lambda c: LogisticRegression(C=c, max_iter=5000, class_weight="balanced"), etr, eva)
    joblib.dump(fro[1], OUT / "frozen_minilm_lr.joblib"); val["frozen_minilm_lr"] = {**fro[3], "C": fro[2]}; print("frozen", val["frozen_minilm_lr"], flush=True)
    best, hist = None, []
    for lr in map(float, a.lrs.split(",")):
        b, h = finetune(xtr, ytr, xva, yva, lr, a.epochs); hist += h
        if best is None or b[0] > best[0]: best = (*b, lr)
    sd = best[1]; save_file({k: v.half().contiguous() for k, v in sd.items()}, str(OUT / "bidscope_minilm.fp16.safetensors"))
    z = run(load_tuned(), tok, xva)
    ts = np.linspace(0.5, 4, 71); T = float(ts[np.argmin([log_loss(yva, softmax(z, t), labels=range(6)) for t in ts])])
    p = softmax(z, T); ok, conf = p.argmax(1) == yva, p.max(1)
    # Abstain threshold: the lowest value at which accepted validation answers are at least 98% right.
    cand = [t for t in np.round(np.arange(0.40, 0.96, 0.05), 2) if ok[conf >= t].mean() >= 0.98]
    thr = float(cand[0]) if cand else 0.95
    val["finetuned_minilm"] = {**scores(yva, z.argmax(1)), "log_loss": round(float(log_loss(yva, softmax(z), labels=range(6))), 4), "lr": best[3], "epoch": best[2]}
    ship = max(["tfidf_lr", "frozen_minilm_lr", "finetuned_minilm"], key=lambda m: (val[m]["macro_f1"], -val[m]["log_loss"]))
    log.update(validation=val, temperature=round(T, 3), abstain_threshold=thr, abstain_rule="lowest threshold with at least 98% accuracy on accepted validation answers",
               validation_accepted=int((conf >= thr).sum()), validation_accepted_accuracy=round(float(ok[conf >= thr].mean()), 4), shipped=ship, history=hist)
    (OUT / "train_log.json").write_text(json.dumps(log, indent=1)); print(json.dumps({k: v for k, v in log.items() if k != "history"}, indent=1))


if __name__ == "__main__":
    main()
