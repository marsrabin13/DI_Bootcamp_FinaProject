"""Draw test (300), train (720), validation (120). Near-duplicate groups never cross splits; demo records are in none."""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from keyword_rules import keyword, has_programme_text, group_key

SEED = 20261227
DEMO = ["25HA0014", "25HF0005", "25HG0006", "24HD0117", "25HH0058", "25HN0167", "24HC0089"]
ROOT = Path(__file__).resolve().parent.parent
CLASSES = ["ROAD", "BRIDGE", "DRAINAGE", "FLOOD_CONTROL", "BUILDING", "OTHER"]


def main():
    d = pd.read_csv(ROOT / "data/processed/contracts_clean.csv.gz", dtype=str).dropna(subset=["description"])
    d["group"] = d.description.map(group_key)
    d["hard"] = d.description.map(has_programme_text)
    demo_groups = set(d[d.contract_id.isin(DEMO)].group)
    d = d[~d.group.isin(demo_groups)]
    print("share with programme text", round(d.hard.mean(), 3), "groups", d.group.nunique())

    # random slice: a purely random draw of contracts (as the data really looks), one per group
    rnd = d.sample(260, random_state=SEED).drop_duplicates("group").head(180).assign(slice="random")
    rest = d[~d.group.isin(rnd.group)]
    hard = rest[rest.hard].sample(200, random_state=SEED + 1).drop_duplicates("group").head(120).assign(slice="hard")
    test = pd.concat([rnd, hard]).sample(frac=1, random_state=SEED + 2).reset_index(drop=True)
    test.insert(0, "item_no", range(1, len(test) + 1))
    test[["item_no", "description"]].to_csv(ROOT / "data/labels_test_blind.csv", index=False)
    test[["item_no", "contract_id", "slice"]].to_csv(ROOT / "data/labels_test_key.csv", index=False)

    pool = d[~d.group.isin(test.group)].drop_duplicates("group").copy()
    pool["guess"] = pool.description.map(keyword)
    taken = []
    for split, n, seed in [("validation", 120, 11), ("train", 720, 12)]:
        per, parts = n // 6, []
        for i, c in enumerate(CLASSES):
            for h, k in [(True, per // 3), (False, per - per // 3)]:
                p = pool[(pool.guess == c) & (pool.hard == h)]
                take = p.sample(min(k, len(p)), random_state=SEED + seed * 10 + i)
                if len(take) < k:
                    more = pool[(pool.guess == c) & ~pool.index.isin(take.index)]
                    take = pd.concat([take, more.sample(k - len(take), random_state=SEED)])
                parts.append(take); pool = pool.drop(take.index)
        taken.append(pd.concat(parts).sample(frac=1, random_state=SEED + seed).assign(split=split))
    tv = pd.concat(taken).reset_index(drop=True)
    tv.insert(0, "n", range(1, len(tv) + 1))
    tv[["n", "split", "contract_id", "description"]].to_csv(ROOT / "data/labels_trainval_blind.csv", index=False)
    assert not set(tv.group) & set(test.group) and tv.group.is_unique
    print(tv.split.value_counts().to_dict(), test.slice.value_counts().to_dict())


if __name__ == "__main__":
    main()
