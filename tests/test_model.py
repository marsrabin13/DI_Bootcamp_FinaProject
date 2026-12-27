"""Data, split and model checks. Needs requirements-train.txt; skipped when torch is not installed."""
import json
import sys
from pathlib import Path
import pytest
pytest.importorskip("torch")
R = Path(__file__).resolve().parent.parent; sys.path[:0] = [str(R / "training"), str(R / "scripts")]
import numpy as np
import pandas as pd
import build_data as bd
from common import Classifier, load_tuned, run, softmax, tokenizer
from draw_samples import DEMO
from keyword_rules import group_key

TV = pd.read_csv(R / "data/labels_trainval.csv"); TEST = pd.concat([pd.read_csv(R / f"data/labels_test{s}_blind.csv").merge(pd.read_csv(R / f"data/labels_test{s}_key.csv")) for s in ("", "_rare")])


def test_splits_share_no_near_duplicates():
    g = [set(TV[TV.split == s].description.map(group_key)) for s in ("train", "validation")] + [set(TEST.description.map(group_key))]; assert not (g[0] & g[1] or g[0] & g[2] or g[1] & g[2])


def test_demo_records_in_no_split(svc):
    assert not set(DEMO) & (set(TV.contract_id) | set(TEST.contract_id)); assert not {group_key(svc.by_id[c]["description"]) for c in DEMO} & (set(TV.description.map(group_key)) | set(TEST.description.map(group_key)))


def test_joint_venture_split():
    row = {f"contractor_{k}_{i}": None for i in range(1, 5) for k in ("name", "id")}; row.update(contractor_name_1="FIRM A (48638) / FIRM B (FORMERLY: OLD B)", contractor_id_1="123")
    assert [p[:2] for p in bd.parties(row)] == [("48638", "FIRM A"), ("123", "FIRM B (FORMERLY: OLD B)")] and bd.split_former("FIRM B (FORMERLY: OLD B)") == ("FIRM B", "OLD B", False)


def test_onnx_matches_the_tuned_torch_model(svc):
    x = TEST.description.tolist(); z = run(load_tuned(), tokenizer(), x); live = np.array([svc.classifier.probabilities(t)[0].argmax() for t in x]); same = int((z.argmax(1) == live).sum()); assert same == svc.classifier.cfg["onnx_check"]["int8"]["same_answer"] >= 356


def test_served_answers_come_from_the_tuned_model(svc):
    diff = sum(r["_models"]["finetuned_minilm"] != r["_models"]["frozen_minilm_lr"] for r in svc.rows); assert svc.shipped == "finetuned_minilm" and diff > 50
    a, b, k = Classifier().load_base().encoder.state_dict(), load_tuned().encoder.state_dict(), "encoder.layer.5.output.dense.weight"; assert float((a[k] - b[k]).abs().max()) > 1e-3


def test_metrics_are_consistent(svc):
    for s in svc.metrics["slices"].values(): assert all(abs(v["accuracy"] - (1 - v["errors"] / v["n"])) < 1e-3 for v in s["models"].values())
    assert "Claude-annotated" in svc.metrics["label_source"] and svc.metrics["shipped"] == max(("tfidf_lr", "frozen_minilm_lr", "finetuned_minilm"), key=lambda m: svc.metrics["validation"][m]["macro_f1"])
