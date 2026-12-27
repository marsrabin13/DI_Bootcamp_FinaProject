# BidScopeAI

Created by Mariel Lepaña.

**Screen every bidder on a public works project before evaluation: who meets the legal rules, who needs a closer look, and who is linked to whom.**

BidScopeAI is a REST API for government agencies in the Philippines. It checks all bidders on one project under the New Government Procurement Act (RA 12009) and gives a reason and a law section for each. Contractors can use the same rules to see where they would qualify.

1. **A fine-tuned Hugging Face model** reads the project title and names the kind of work.
2. **Plain rules** check each bidder, then compare the bidders with each other for shared owners and check owners for links to elected officials.
3. **A LangGraph agent** picks tools, explains the result, and has every figure and citation checked in code.

A simple Streamlit app and an MCP server use the same services.

> Contracts are real, archived and already awarded (DPWH, Region VII). Nothing here is an invitation to bid. Companies, people, ownership and the blacklist register are **FICTIONAL**. Real firms are never judged. An outcome is an automated pre-screen: the bids and awards committee (BAC) decides, and a flag is not proof of wrongdoing. With official blacklist and ownership data the same check would run on real bidders.

## Two ways to use it

The first choice at the top of the app is who you are: **Government agency** (the default) or **Contractor**.

**Government agency (main user)**
1. Open Screen bidders and pick the project.
2. Check the list of bidders and press Screen bidders.
3. Read the counts: passed, needs review, not qualified.
4. Look at shared owners and links to officials, then open a bidder to see each rule and the next step.
5. Download the table as CSV for the BAC file.

**Contractor**
1. Switch to Contractor and find projects that fit.
2. Assess one: every rule shows met, not met or unknown.
3. Read what would change the result, and the largest budget you would qualify for.
4. If experience falls short, look for firms with matching work.

**Links to elected officials**

| What is found | What the screen says | Law |
|---|---|---|
| An owner holds elective office (declared) | Needs review | Constitution Art. VI Sec. 14 for a senator or House member; otherwise RA 3019 Sec. 3(h) |
| An owner declares a relative in elective office | Needs review | RA 3019 Sec. 5 for the President, Vice President, Senate President or Speaker, up to the third degree; otherwise RA 12009 Sec. 81 and 82, no general bar |
| An owner's first and last name equal those of an elected official | Needs review: "Identity not established" | RA 12009 Sec. 82 |

None of these disqualifies a bidder by itself. A surname alone is never matched, and no family tie is ever inferred.

## Data used

| Data | Real or fictional | What it is | Licence or terms |
|---|---|---|---|
| Public works contracts | Real | 169,824 awarded contracts from the DPWH list, 10,990 served; collected by [csiiiv/dpwh-infra-data-scraper](https://github.com/csiiiv/dpwh-infra-data-scraper) | Educational and research use; no explicit open licence |
| Labelled titles | Real titles, Claude-annotated labels | 1,200 titles for training, validation and test | Follows the contract list |
| Law passages | Real | 46 passages: RA 12009, its rules, RA 3019, the Constitution, from lawphil.net | Public law text |
| Elected officials | Real | 17,858 winners: local offices and House districts 2025, senators 2022 and 2025, President and Vice President 2022 | ODbL v1.0, credit below |
| Bidders, owners, relatives, blacklist | **FICTIONAL** | 11 companies invented for the demo | Part of this project |

Credit for the officials list: Leung, R. et al. (2026), OpenHalalan: The Philippine National and Local Election Dataset, Zenodo, https://doi.org/10.5281/zenodo.17783099, ODbL v1.0, via BetterGov.ph. Derived from COMELEC results. Our reduced copy, `data/runtime/officials.csv.gz`, is under the same licence.

**Next source to connect:** in March 2026 PS-DBM added the official Beneficial Ownership Registry to the PhilGEPS open data portal. It is not connected here.

## Try it

**In a browser, nothing to install.** Open `notebooks/03_run_in_colab.ipynb` in [Google Colab](https://colab.research.google.com), run all cells, and upload the project zip when the first cell asks for it. The last one prints a link to the API documentation and one to the app.

**On a computer** (Python 3.12 or 3.13):

```bash
pip install -r requirements.txt
PYTHONPATH=src uvicorn bidscope.api.main:app        # API, documentation at http://127.0.0.1:8000/docs
streamlit run app/streamlit_app.py                  # app; starts its own API unless API_URL is set
```

On Windows, run `set PYTHONPATH=src` first, then the `uvicorn` line without the prefix.

```bash
curl -X POST http://127.0.0.1:8000/v1/screening/bidders -H 'Content-Type: application/json' \
  -d '{"contract_id": "25HG0006"}'          # no bidders sent, so the FICTIONAL demo list is used

curl -X POST http://127.0.0.1:8000/v1/tenders/classify -H 'Content-Type: application/json' \
  -d '{"text": "ACCESS ROADS AND/OR BRIDGES FROM THE NATIONAL ROAD, CONSTRUCTION OF DRAINAGE OUTFALL, CEBU"}'
```

## The API

| Method | Path | What it does |
|---|---|---|
| POST | `/v1/screening/bidders` | Pre-screen all bidders on one project |
| GET | `/v1/officials/search` | Does an owner share a name with an elected official? |
| GET | `/health` | Is the process up? |
| GET | `/ready` | Are data and models loaded? |
| GET | `/v1/metadata` | Data sources, counts, companies and work types |
| GET | `/v1/metrics` | Measured model and retrieval quality |
| POST | `/v1/tenders/classify` | Read the work type of any project title, live |
| POST | `/v1/tenders/search` | Search archived contracts, ranked by fit |
| GET | `/v1/tenders/{contract_id}` | One archived contract |
| POST | `/v1/assessments/bid` | Would this company qualify, and what would fix it? |
| POST | `/v1/integrity/screen` | Check a company on the FICTIONAL register |
| GET | `/v1/partners` | Real firms with matching experience |
| POST | `/v1/regulations/query` | Ask the law, get a cited answer or a refusal |
| POST | `/v1/agent/ask` | Ask in plain words; the agent picks the tools |
| GET | `/v1/agent/graph` | The agent's LangGraph graph, as a Mermaid diagram |

Every service answer carries `sources`, `limits` and `data_mode` (real or synthetic). Errors share one shape: `{"error": {"code", "message", "request_id", "details"}}`. The full schema with runnable examples is at `/docs`.

| Setting (all optional) | Effect |
|---|---|
| `HF_TOKEN` | Fine-grained Hugging Face token with "Make calls to Inference Providers". Turns on the language model. Pay as you go, with a small included credit |
| `HF_MODEL` | Default `deepseek-ai/DeepSeek-V4.1-Flash`. Add `:cheapest` or `:fastest` to choose a provider. The model must support tools |
| `BIDSCOPE_API_KEY` | Every `/v1` call must then send it as `X-API-Key` |
| `API_URL` | Streamlit only: use an API that runs elsewhere |
| `BIDSCOPE_CORS_ORIGINS`, `BIDSCOPE_AS_OF` | Allowed web origins; a fixed date for the licence checks |

## The agent

```mermaid
graph TD
  start["Question"]
  guard["Guard: no accusations"]
  plan["Plan with the language model"]
  plan_rules["Plan with fixed rules"]
  tools["Run tools"]
  review["Review the answer: no accusations, eligibility matches the rules"]
  check["Check figures and sources"]
  done["Answer"]
  start --> guard
  guard -->|declined| check
  guard -->|language model| plan
  guard -->|no token| plan_rules
  plan -->|model failed| plan_rules
  plan -->|answer| review
  plan -->|call tools| tools
  plan_rules -->|answer| check
  plan_rules -->|call tools| tools
  review -->|fine| check
  review -->|withheld| plan_rules
  tools -->|language model| plan
  tools -->|no token| plan_rules
  check --> done
```

At most eight tool calls. Without a token, or if the model fails, the same graph runs with a rule-based planner and says so. In that mode it answers questions about the bidders on a project, bids, contract facts, comparisons, searches, partners, screening and the law, and lists examples when it cannot help.

A model answer is withheld and replaced if it ties a real or unknown company to wrongdoing or a ban, or if it states an outcome for a company that the rules did not give. These checks use word lists and prefer to block too much; unusual wording could still slip through.

**Live language model calls were not tested here:** huggingface.co was blocked where this was built. The client was tested against a local stand-in server.

## What was measured

Macro-F1 on titles no model had seen. Labels are Claude-annotated; **no human or expert has checked them yet.**

| Model | Random (178) | Confusing titles (119) | Rare types (60) |
|---|---|---|---|
| Keyword rules | 0.667 | 0.512 | 0.382 |
| TF-IDF | **0.962** | 0.935 | 0.888 |
| MiniLM as downloaded | 0.922 | 0.859 | 0.847 |
| MiniLM fine-tuned | 0.940 | **1.000** | **0.941** |
| The compressed copy the API serves (int8) | 0.952 | 1.000 | 0.909 |

The fine-tuned model was chosen on validation data (0.958 against 0.916 for TF-IDF). On the test it is close to TF-IDF: 7 wrong answers against 12 out of 357, a gap that could be chance. Its gain is on confusing titles, such as contract 24HD0117, a drain funded under a roads and bridges programme. Ranges, weaknesses and the labelling caveats are in the [model card](docs/MODEL_CARD.md).

**Everyday wording is harder.** In one informal check with 24 short titles written by a tester, the model got 19 right. It missed footbridges, for example reading "Construction of footbridge over Butuanon River" as flood control.

**Regulation search** (right passage in the top three, and questions outside the sources refused):

| Question set | Found | Refused |
|---|---|---|
| Set 3: everyday wording, written before the last tuning, the only clean test | 11 of 14 | 6 of 6 |
| Set 2: everyday wording, later used for tuning | 13 of 14 | 5 of 6 |
| Set 1: plain questions, later used for tuning | 14 of 14 | 4 of 4 |

## Course topics and where to find them

| Topic | Where |
|---|---|
| Problem definition | This page; [docs/PROJECT_DEFINITION.md](docs/PROJECT_DEFINITION.md) |
| Data preparation: missing values, normalisation, tokenisation | `notebooks/01_data_preparation.ipynb`, `scripts/build_data.py` |
| Model development: fine-tuning with Hugging Face Transformers | `notebooks/02_fine_tuning.ipynb`, `training/train.py` |
| Evaluation and tuning: accuracy, F1, hyperparameters | `notebooks/02_fine_tuning.ipynb`, `training/evaluate.py`, `docs/MODEL_CARD.md` |
| Retrieval with citations | `src/bidscope/retrieval.py`, `eval/` |
| Bidder screening | `src/bidscope/screening.py`, `tests/test_screening.py` |
| LangChain and LangGraph agent | `src/bidscope/agent.py` |
| MCP server | `src/bidscope/mcp_server.py`, `logs/mcp_smoke.log` |
| Deployment and integration | `src/bidscope/api/`, `app/`, `Dockerfile`, `render.yaml` |

## Put it online

**Why the repository is private.** The source contract list has no explicit open licence.

**Streamlit Community Cloud (one free app, API included).** It can deploy from a private repository once you give it access to GitHub. On share.streamlit.io create an app from the repository, main file `app/streamlit_app.py`. Under **Advanced settings choose Python 3.12 or 3.13**. Add `HF_TOKEN` under Secrets if you have one.

**The API on its own (optional), so `/docs` is public.** On Render, choose New, Blueprint, and pick the repository; `render.yaml` does the rest. Then set `API_URL` in the Streamlit secrets. The API used about 265 MB of memory in our test. Free servers sleep when idle, so the first call can be slow. The Dockerfile has not been built yet, because no Docker service was available here.

## MCP server

```bash
PYTHONPATH=src python -m bidscope.mcp_server     # stdio, eight tools
python scripts/mcp_smoke.py                      # client test; checks the answers equal the REST API's
```

## Tests and rebuilding

```bash
pip install -r requirements-train.txt
python -m pytest                       # tests/test_model.py needs torch, the rest does not
python scripts/build_data.py           # downloads the public list (81 MB) and rebuilds the contract files
python scripts/build_officials.py      # downloads the election results and rebuilds the officials file
python training/train.py && python training/export_onnx.py && python training/predict_r7.py && python training/evaluate.py
python eval/eval_retrieval.py
```

`data/labels_*.csv` hold every label and split. Do not re-run `scripts/draw_samples.py` unless you want to start labelling again.

## Limits

- The approved budget and losing bids are not in the data. The awarded cost stands in, so a pass is provisional.
- "Similar work" means the same one of our six work types, a simplification of the law. The 25% band for price adjustment is our own choice.
- The model is weaker on everyday wording than on official titles, and does not say Uncertain on every title it should.
- No official blacklist, licence or ownership registry is connected. Bidders entered with your own figures therefore reach Needs review at best.
- A shared owner is found only if it is declared. Hidden ownership is not detected.
- Officials: elected in 2025 or 2022 only. No appointed officials and no party-list members. The list uses ballot names, so a person can be missed. We found no open data on family relations, so relatives are found only if declared.
- 46 selected passages of RA 12009, its rules, RA 3019 and the Constitution, copied from lawphil.net on 27 December 2026. Later amendments were not checked.
- Many of these contracts were bid under the older law, RA 9184. BidScope asks what would happen today, not whether an award was right.

## Reuse in other countries and for private bidding

The API, the agent, the search code and the owner comparison are not tied to the Philippines. A new country needs its own law passages, rules, registers and titles to retrain the model. A private project owner can already send its own project title, budget and bidders, but the rules would have to be replaced by its own criteria. Only the Philippine version has been built and tested.

The SEC of the Philippines runs an API Marketplace whose company lookup includes the General Information Sheet (directors, officers, top 20 stockholders). It is the planned source for shareholders. It is not connected or tested here.

## Sources and licences

See also "Data used" above. Contract data: public DPWH list, collected by [csiiiv/dpwh-infra-data-scraper](https://github.com/csiiiv/dpwh-infra-data-scraper) (commit 58a9352). The collector allows educational and research use; there is no explicit open licence. DPWH says the data is not conclusive and must be verified with the implementing office. Base model: all-MiniLM-L6-v2, Apache-2.0. API documentation page: Swagger UI, Apache-2.0.
