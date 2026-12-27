"""Label all Region VII contracts with every model and write data/runtime/predictions.json."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from evaluate import *
c = json.loads((ROOT / "data/runtime/contracts_r7.json").read_text()); ids = [r[0] for r in c["rows"]]
texts = [r[1] or "" for r in c["rows"]]; pred, conf, log = predict_all(texts)
# Serve what the live endpoint would say: the int8 ONNX export, not the torch checkpoint.
from bidscope.classifier import Classifier as Live
live = Live(ROOT / "models/runtime"); pr = np.stack([live.probabilities(t)[0] for t in texts])
print("int8 and torch agree on", int((pr.argmax(1) == pred["finetuned_minilm"]).sum()), "of", len(texts)); pred["finetuned_minilm"], conf = pr.argmax(1), pr.max(1)
assert log["shipped"] == "finetuned_minilm", "confidence and threshold below belong to the fine-tuned model"
keep = ["keyword", "tfidf_lr", "frozen_minilm_lr", "finetuned_minilm"]
(ROOT / "data/runtime/predictions.json").write_text(json.dumps({"n": len(ids), "first": ids[0], "last": ids[-1], "labels": LABELS, "shipped": log["shipped"], "threshold": log["abstain_threshold"],
    "models": {k: "".join(str(int(v)) for v in pred[k]) for k in keep}, "confidence": [int(x * 100) for x in conf]}, separators=(",", ":")))
print("uncertain", int((conf < log["abstain_threshold"]).sum()), "differs from frozen", int((pred["frozen_minilm_lr"] != pred["finetuned_minilm"]).sum()))
for i in ["25HA0014", "25HF0005", "25HG0006", "24HD0117", "25HH0058", "25HN0167", "24HC0089"]:
    j = ids.index(i); print(i, {k: LABELS[pred[k][j]] for k in keep}, round(float(conf[j]), 3))
