"""Third test slice: 60 contracts, 20 each whose keyword guess is BRIDGE, DRAINAGE or OTHER.
Picked by keyword, so it favours the keyword baseline. Reported on its own, never mixed into the random slice."""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from keyword_rules import keyword, group_key
from draw_samples import DEMO, SEED
ROOT = Path(__file__).resolve().parent.parent
d = pd.read_csv(ROOT / "data/processed/contracts_clean.csv.gz", dtype=str).dropna(subset=["description"])
d["group"] = d.description.map(group_key)
used = set(pd.read_csv(ROOT / "data/labels_test_key.csv").contract_id) | set(pd.read_csv(ROOT / "data/labels_trainval_blind.csv").contract_id) | set(DEMO)
used_groups = set(d[d.contract_id.isin(used)].group)
pool = d[~d.group.isin(used_groups)].drop_duplicates("group")
guess = pool.description.map(keyword)
s = pd.concat([pool[guess == c].sample(20, random_state=SEED + 50 + i) for i, c in enumerate(["BRIDGE", "DRAINAGE", "OTHER"])])
s = s.sample(frac=1, random_state=SEED + 60).reset_index(drop=True)
s.insert(0, "item_no", range(301, 361)); s["slice"] = "rare"
assert not set(s.group) & used_groups and s.group.is_unique and len(s) == 60
s[["item_no", "description"]].to_csv(ROOT / "data/labels_test_rare_blind.csv", index=False)
s[["item_no", "contract_id", "slice"]].to_csv(ROOT / "data/labels_test_rare_key.csv", index=False)
print(len(s), "drawn")
