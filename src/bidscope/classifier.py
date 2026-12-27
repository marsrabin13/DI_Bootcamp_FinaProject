"""Live work-type model: our fine-tuned MiniLM as int8 ONNX. No torch at runtime."""
import json
import threading
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
from .keywords import keyword
from .text import squash


def session(path):
    o = ort.SessionOptions(); o.intra_op_num_threads = 1; o.inter_op_num_threads = 1; o.enable_cpu_mem_arena = False
    return ort.InferenceSession(str(path), o, providers=["CPUExecutionProvider"])


class Encoder:
    """Tokenizer plus one ONNX model. One text per call, so results do not depend on batch padding."""
    def __init__(self, folder, name, max_len):
        self.tok = Tokenizer.from_file(str(folder / "tokenizer.json")); self.tok.enable_truncation(max_len); self.tok.no_padding()
        self.net, self.lock = session(folder / f"{name}.int8.onnx"), threading.Lock()

    def __call__(self, text):
        with self.lock: e = self.tok.encode(squash(text))
        return self.net.run(None, {"input_ids": np.array([e.ids], np.int64), "attention_mask": np.array([e.attention_mask], np.int64)})[0][0], len(e.ids)


class Classifier:
    def __init__(self, folder):
        self.cfg = json.loads((folder / "classifier.json").read_text()); self.labels = self.cfg["labels"]
        self.threshold, self.encoder = self.cfg["abstain_threshold"], Encoder(folder, "classifier", self.cfg["max_len"])

    def probabilities(self, text):
        z, n = self.encoder(text); z = z.astype(float) / self.cfg["temperature"]; e = np.exp(z - z.max())
        return e / e.sum(), n

    def classify(self, text):
        p, n = self.probabilities(text); i = int(p.argmax()); sure = float(p[i]) >= self.threshold
        return {"work_type": self.labels[i] if sure else "UNCERTAIN", "best_guess": self.labels[i], "confidence": round(float(p[i]), 4), "uncertain": not sure, "threshold": self.threshold,
                "probabilities": {l: round(float(v), 4) for l, v in zip(self.labels, p)}, "keyword_baseline": keyword(text), "tokens_read": n, "truncated": n >= self.cfg["max_len"], "model": "MiniLM fine-tuned by us, int8 ONNX"}
