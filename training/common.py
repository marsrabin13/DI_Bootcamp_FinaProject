"""Shared pieces for training, evaluation and prediction."""
import json, os, random
from pathlib import Path
import numpy as np, pandas as pd, torch
from safetensors.torch import load_file
from tokenizers import Tokenizer
from transformers import BertConfig, BertModel

ROOT = Path(__file__).resolve().parent.parent
LABELS = ["ROAD", "BRIDGE", "DRAINAGE", "FLOOD_CONTROL", "BUILDING", "OTHER"]
SEED, MAX_LEN = 20261227, 112
WEIGHTS = ("https://registry.npmjs.org/@lat.md/embed-minilm-fp16/-/embed-minilm-fp16-0.1.1.tgz", "6638f625a0a60bdaa1e34c5fee0a17c705f13b98b43a7973e9d366106a55273d")


def base_dir():
    """all-MiniLM-L6-v2 (Apache-2.0). Uses MINILM_DIR or models/base; otherwise downloads the public npm copy once."""
    if os.environ.get("MINILM_DIR"): return Path(os.environ["MINILM_DIR"])
    d = ROOT / "models/base"
    if not (d / "model.fp16.safetensors").exists():
        import hashlib, io, tarfile, urllib.request
        d.mkdir(parents=True, exist_ok=True); names = ("config.json", "tokenizer.json", "model.fp16.safetensors")
        with tarfile.open(fileobj=io.BytesIO(urllib.request.urlopen(WEIGHTS[0], timeout=120).read())) as t: files = {n: t.extractfile(f"package/model/{n}").read() for n in names}
        assert hashlib.sha256(files[names[2]]).hexdigest() == WEIGHTS[1], "the downloaded weights are not the expected file"
        for n in names: (d / n).write_bytes(files[n])
    return d


BASE = base_dir()


def set_seed(s=SEED):
    random.seed(s); np.random.seed(s); torch.manual_seed(s)
    torch.set_num_threads(2)


def tokenizer(path=None):
    t = Tokenizer.from_file(str(path or BASE / "tokenizer.json"))
    t.enable_truncation(MAX_LEN); t.enable_padding()
    return t


def encode(tok, texts):
    e = tok.encode_batch([" ".join(str(x).split()) for x in texts])
    return torch.tensor([x.ids for x in e]), torch.tensor([x.attention_mask for x in e])


class Classifier(torch.nn.Module):
    """MiniLM encoder, mean pooling, dropout, one linear layer with six outputs."""
    def __init__(self, dropout=0.1):
        super().__init__()
        skip = ("architectures", "torch_dtype", "dtype", "transformers_version")
        cfg = BertConfig(**{k: v for k, v in json.loads((BASE / "config.json").read_text()).items() if k not in skip})
        self.encoder = BertModel(cfg, add_pooling_layer=False)
        self.drop, self.head = torch.nn.Dropout(dropout), torch.nn.Linear(cfg.hidden_size, len(LABELS))

    def load_base(self):
        sd = {k.removeprefix("bert."): v.float() for k, v in load_file(str(BASE / "model.fp16.safetensors")).items()}
        missing, unexpected = self.encoder.load_state_dict(sd, strict=False)
        bad = [m for m in missing if "position_ids" not in m]
        assert not bad, bad
        assert all(u.startswith("pooler") or "position_ids" in u for u in unexpected), unexpected
        return self

    def embed(self, ids, mask):
        h = self.encoder(input_ids=ids, attention_mask=mask).last_hidden_state
        m = mask.unsqueeze(-1).float()
        return (h * m).sum(1) / m.sum(1).clamp(min=1e-9)

    def forward(self, ids, mask):
        return self.head(self.drop(self.embed(ids, mask)))


@torch.no_grad()
def run(model, tok, texts, fn="forward", bs=64):
    model.eval(); texts = list(texts); order = np.argsort([len(t) for t in texts], kind="stable"); out = [None] * len(texts)
    for i in range(0, len(order), bs):
        ix = order[i:i + bs]
        r = getattr(model, fn)(*encode(tok, [texts[j] for j in ix])).float().numpy()
        for j, v in zip(ix, r): out[j] = v
    return np.stack(out)


def softmax(z, t=1.0):
    z = np.asarray(z, float) / t; z = z - z.max(1, keepdims=True); e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def load_trainval():
    d = pd.read_csv(ROOT / "data/labels_trainval.csv")
    d = d[d.label != "UNCLEAR"]
    return d[d.split == "train"].reset_index(drop=True), d[d.split == "validation"].reset_index(drop=True)


def load_tuned():
    m = Classifier(); m.load_state_dict({k: v.float() for k, v in load_file(str(ROOT / "models/bidscope_minilm.fp16.safetensors")).items()})
    return m.eval()
