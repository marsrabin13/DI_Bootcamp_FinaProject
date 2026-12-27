"""Export the fine-tuned classifier and the unchanged encoder to int8 ONNX, then compare with torch on all 360 test items."""
import json, shutil, sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
from common import *
import onnxruntime as ort
from onnxruntime.quantization import QuantType, quantize_dynamic
warnings.filterwarnings("ignore")
OUT = ROOT / "models/runtime"; OUT.mkdir(parents=True, exist_ok=True)


class Embedder(torch.nn.Module):
    def __init__(self, m): super().__init__(); self.m = m
    def forward(self, ids, mask): return torch.nn.functional.normalize(self.m.embed(ids, mask), dim=1)


def export(model, name, output):
    model.eval(); f = OUT / f"{name}.fp32.onnx"; ids, mask = encode(tokenizer(), ["CONSTRUCTION OF ROAD, CEBU", "BRIDGE"])
    dyn = {"input_ids": {0: "batch", 1: "tokens"}, "attention_mask": {0: "batch", 1: "tokens"}, output: {0: "batch"}}
    torch.onnx.export(model, (ids, mask), str(f), input_names=["input_ids", "attention_mask"], output_names=[output], dynamic_axes=dyn, opset_version=17, dynamo=False)
    quantize_dynamic(str(f), str(OUT / f"{name}.int8.onnx"), weight_type=QuantType.QInt8, per_channel=True, extra_options={"MatMulConstBOnly": True}); return f


def infer(path, texts, tok, bs=1):
    s = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"]); out = []
    for i in range(0, len(texts), bs):
        a, b = encode(tok, texts[i:i + bs]); out.append(s.run(None, {"input_ids": a.numpy(), "attention_mask": b.numpy()})[0])
    return np.concatenate(out)


tuned, base, tok = load_tuned(), Classifier().load_base(), tokenizer()
fc, fe = export(tuned, "classifier", "logits"), export(Embedder(base), "encoder", "embedding"); shutil.copy(BASE / "tokenizer.json", OUT / "tokenizer.json")
log = json.loads((ROOT / "models/train_log.json").read_text()); T = log["temperature"]
x = pd.concat([pd.read_csv(ROOT / f"data/labels_test{s}_blind.csv") for s in ("", "_rare")]).description.tolist(); zt = run(tuned, tok, x); rep = {"items": len(x)}
for n, f in (("fp32", fc), ("int8", OUT / "classifier.int8.onnx")):
    z = infer(f, x, tok); rep[n] = {"same_answer": int((z.argmax(1) == zt.argmax(1)).sum()), "max_confidence_gap": round(float(np.abs(softmax(z, T).max(1) - softmax(zt, T).max(1)).max()), 4), "size_mb": round(f.stat().st_size / 1e6, 1)}
q = [r["q"] for r in json.loads((ROOT / "eval/retrieval_dev.json").read_text())]; et = run(base, tok, q, "embed"); et /= np.linalg.norm(et, axis=1, keepdims=True)
rep["encoder_int8_min_cosine_with_torch"] = round(float((infer(OUT / "encoder.int8.onnx", q, tok) * et).sum(1).min()), 4)
fc.unlink(); fe.unlink()
(OUT / "classifier.json").write_text(json.dumps({"labels": LABELS, "max_len": MAX_LEN, "temperature": T, "abstain_threshold": log["abstain_threshold"], "base_model": "all-MiniLM-L6-v2 (Apache-2.0)", "onnx_check": rep}, indent=1))
print(json.dumps(rep, indent=1))
