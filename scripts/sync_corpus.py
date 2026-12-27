"""Copy the law passages from data/processed to data/runtime, in the form the API uses."""
import json
from pathlib import Path
R = Path(__file__).resolve().parent.parent; x = json.loads((R / "data/processed/regulations.json").read_text()); x = x if isinstance(x, list) else list(x.values())[-1]
KEEP = ("id", "document", "short", "section", "title", "text", "url", "topics", "retrieved")
out = [{**{k: c[k] for k in KEEP}, "text_type": "official text (lawphil.net copy)" + (", with a short note of ours in round brackets" if c["id"] == "CONST-VI-14" else "")} for c in x]
al = set(json.loads((R / "data/runtime/regulation_aliases.json").read_text())); assert al == {c["id"] for c in out}, al ^ {c["id"] for c in out}
(R / "data/runtime/regulations.json").write_text(json.dumps(out, ensure_ascii=False, indent=0)); print(len(out), "passages")
