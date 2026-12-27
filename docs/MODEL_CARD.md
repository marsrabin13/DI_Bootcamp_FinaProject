# Model card: BidScope work-type classifier

**What it does.** Reads the title of a Philippine public works contract and names the work type: road, bridge, drainage, flood control, building or other. Below 55% confidence it answers `UNCERTAIN`.

**Base model.** all-MiniLM-L6-v2 (Apache-2.0), 22 million weights, English. All weights were fine-tuned, with mean pooling and a new six-output layer. Served as int8 ONNX, 23 MB, without torch.

**Data.** Titles from the public DPWH contract list (commit 58a9352 of csiiiv/dpwh-infra-data-scraper, 16 November 2025). 718 training and 120 validation titles, balanced by a keyword guess. Test: 180 random contracts, 120 with programme text ("hard"), 60 rare types. Three unclear test titles are not scored. Near-duplicate titles never cross splits; the demo contracts are in none.

**Labels.** Claude-annotated labels, written by reading each title against written definitions. **No human or expert has checked them yet.** Two passes over the 300 random and hard titles agreed on all of them (Cohen's kappa 1.0). Both passes come from the same underlying model following the same written rules, and annotator B had seen annotator A's class totals before writing. This shows consistency, not correctness. The 60 rare titles had one pass.

**Training.** AdamW, learning rate 6e-5 (new layer 1e-3), batch 16, 112 tokens, 8 passes, best pass (7) by validation macro-F1, seed 20261227. Learning rate, pass, confidence scaling (1.55) and the threshold were all chosen on validation.

## Results on held-out titles

Macro-F1 with a 95% bootstrap range, and wrong answers. Macro-F1 counts every work type equally.

| Model | Validation (120) | Random (178) | Hard (119) | Rare (60) |
|---|---|---|---|---|
| Keyword rules | 0.696 | 0.667 (0.57 to 0.75), 36 wrong | 0.512 (0.43 to 0.61), 42 wrong | 0.382 (0.30 to 0.46), 30 wrong |
| Keyword rules, programme text removed | 0.768 | 0.682 (0.59 to 0.76), 34 wrong | 0.684 (0.58 to 0.80), 19 wrong | 0.487 (0.39 to 0.58), 25 wrong |
| TF-IDF + logistic regression | 0.916 | **0.962** (0.91 to 0.99), 6 wrong | 0.935 (0.84 to 1.00), 3 wrong | 0.888 (0.76 to 1.00), 3 wrong |
| MiniLM as downloaded + logistic regression | 0.922 | 0.922 (0.85 to 0.97), 8 wrong | 0.859 (0.76 to 0.96), 5 wrong | 0.847 (0.71 to 0.94), 8 wrong |
| **MiniLM fine-tuned (chosen on validation)** | **0.958** | 0.940 (0.87 to 0.99), 4 wrong | **1.000**, 0 wrong | **0.941** (0.79 to 1.00), 3 wrong |
| The int8 copy the API serves | | 0.952, 3 wrong | 1.000, 0 wrong | 0.909, 4 wrong |

The rare slice was picked by keyword guess, so it favours the keyword baseline. It is never mixed into the random score.

**How to read this**
- Fine-tuning clearly beats keyword rules and the same model without fine-tuning (16 titles only it gets right against 2, p = 0.001).
- It is close to TF-IDF: 7 wrong against 12 over all 357 titles, which could be chance (p = 0.30). On random contracts TF-IDF has the higher macro-F1.
- Zero errors on 119 hard titles does not mean zero errors in general; the true rate could still be around 3%.
- Bridge (9), drainage (11) and other (9) have few examples in the random and hard slices.
- int8 and torch give the same answer on 358 of 360 test titles, and on 10,973 of 10,990 Region VII contracts.

## Known weaknesses
- It confuses flood walls beside a bridge with the bridge itself: 4 of the 7 test errors.
- **It does not abstain when it should on cut-off titles:** it answered all three unclear test titles with confidence above the threshold.
- **Weaker on everyday wording.** In one informal check with 24 short titles written by a tester, it got 19 right. It missed footbridges: "Construction of footbridge over Butuanon River" came back as flood control (66%), "Pedestrian overpass near City Hall" as road (70%).
- English only, one source, one country.
- Labels from one AI model can carry that model's habits into both training and test scores.

**Use.** Practice and teaching. It names a work type; it does not decide eligibility. Check the work type with the implementing office before relying on it.
