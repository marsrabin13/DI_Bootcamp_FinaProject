# Project definition

## Problem
When a public works project is bid out in the Philippines, the agency must check every bidder: licence, experience, finances, blacklist status, relations to officials and beneficial owners. Done by hand, one bidder at a time, links *between* bidders are easy to miss, such as two companies with the same owner bidding against each other.

The experience check also needs the kind of work: a bidder must show a *similar* completed contract worth at least half the budget. The public contract list has no such column, and one title in five opens with programme text that names the wrong kind of work.

## Users and questions
1. **Main user: evaluators on an agency's bids and awards committee (BAC).** Which bidders on this project meet the legal rules, which need a closer look, and which are linked to each other?
2. **Second user: the contractor.** Which works would I qualify for, what would fix the gap, and who could I partner with?

The screen supports honest bidding by raising checks early. It never labels anyone corrupt, gives no corruption score, and leaves every decision to the BAC.

## Scope
- Real data: 17,858 elected officials from public election results, 46 law passages, and 169,824 contracts from the DPWH list, 10,990 in Region VII served by the API. All were already awarded; they serve as practice cases under today's rules.
- Fictional data: eleven companies with their owners, ownership links and one blacklist entry. Always labelled.
- Outputs: an outcome for every bidder on a project, owners shared between bidders, work type, eligibility with reasons, what would change it, partner screening, answers from the law with citations.
- Outside scope: current tenders, bid prices, official blacklist, licence or ownership registries, legal advice.

## Work types
Question for each title: **what physical thing is this contract paying to build or repair?**

| Label | Definition |
|---|---|
| ROAD | Road, street, pavement, sidewalk, widening, road safety works, slope protection of a road |
| BRIDGE | Bridge, viaduct, flyover or footbridge, with its approaches |
| DRAINAGE | Drains, canals, culverts and outfalls that carry surface water away |
| FLOOD_CONTROL | Works that hold back or steer a river, creek or sea: river wall, dike, seawall, pumping station, dredging |
| BUILDING | School, hall, multi-purpose building, health centre, court, office, market, evacuation centre |
| OTHER | Water supply, rainwater collectors, sewerage, irrigation, lighting only, slope works tied to neither road nor river |

**Tie-breaks, in order:** ignore programme text when a specific project follows; label the specific project; ignore place names such as "Bridge" or "River"; with two real works, take the first one named; if the title is cut off before the project is named, mark it UNCLEAR. Unclear titles are neither trained on nor scored.

Labels are Claude-annotated from these definitions. No human or expert has checked them yet.

## Eligibility rules
Each rule gives MET, NOT_MET or UNKNOWN. Any NOT_MET means DO_NOT_PURSUE; otherwise any UNKNOWN means REVIEW_REQUIRED; otherwise PURSUE.

| Rule | Test | Source |
|---|---|---|
| R1 PhilGEPS Platinum registration | Valid on the day | IRR 52.1 |
| R2 Contractor licence (PCAB) | Valid on the day | IRR 52.4.2.3 |
| R3 Similar completed contract (SLCC) | Largest completed contract of the same type is at least 50% of the budget | IRR 52.4.2.4, 52.4.2.5 |
| R4 Financial capacity (NFCC) | 15 x (current assets - current liabilities) - unfinished work covers the budget | IRR 52.4.2.6 |
| R5 Not blacklisted | No active record; a shared owner means review | RA 12009 Sec. 100, 103, 105 |
| R6 Owners and relations disclosed | Declared | RA 12009 Sec. 81, 82 |

A joint venture needs R1, R2, R5 and R6 from every partner, R3 and R4 from any one (IRR 52.2(b)), and a joint venture agreement and licence.

## Bidder screening
Every bidder goes through the six rules, then the bidders are compared with each other.

| Outcome | When |
|---|---|
| NOT_QUALIFIED | Any rule is not met, such as an active blacklist record or a declared relation to the agency |
| NEEDS_REVIEW | Any rule is unknown, or any flag is raised |
| QUALIFIED | Everything met, no flag. This means passed the automated pre-screen; the BAC decides |
| NOT_CHECKED | A real firm: award history only |

| Flag | Source |
|---|---|
| Active blacklist record, exact ID | RA 12009 Sec. 100, 103 |
| Shares an owner with a blacklisted firm | RA 12009 Sec. 105 |
| Shares an owner with another bidder on the project | RA 12009 Sec. 100 item (f), 82 |
| Declared relation to the agency | RA 12009 Sec. 81 |
| An owner holds elective office (declared) | Constitution Art. VI Sec. 14, or RA 3019 Sec. 3(h) |
| An owner declares a relative in elective office | RA 3019 Sec. 5 for the four highest officials up to the third degree; otherwise RA 12009 Sec. 81, 82 |
| An owner has the same first and last name as an elected official, identity not established | RA 12009 Sec. 82 |
| Name similar to a blacklisted firm, identity not established | RA 12009 Sec. 103 |
| Missing documents or figures | IRR 52.1 |

A shared owner or a link to an official is a reason to look, not proof of wrongdoing. Links to officials never disqualify by themselves, because no general rule bars every official's relative. A surname alone is never matched and no family tie is inferred.

## Data used

| Data | Real or fictional | What it is | Licence or terms |
|---|---|---|---|
| Public works contracts | Real | 169,824 awarded contracts from the DPWH list, 10,990 served; collected by [csiiiv/dpwh-infra-data-scraper](https://github.com/csiiiv/dpwh-infra-data-scraper) | Educational and research use; no explicit open licence |
| Labelled titles | Real titles, Claude-annotated labels | 1,200 titles for training, validation and test | Follows the contract list |
| Law passages | Real | 46 passages: RA 12009, its rules, RA 3019, the Constitution, from lawphil.net | Public law text |
| Elected officials | Real | 17,858 winners: local offices and House districts 2025, senators 2022 and 2025, President and Vice President 2022 | ODbL v1.0, credit below |
| Bidders, owners, relatives, blacklist | **FICTIONAL** | 11 companies invented for the demo | Part of this project |

Credit for the officials list: Leung, R. et al. (2026), OpenHalalan: The Philippine National and Local Election Dataset, Zenodo, https://doi.org/10.5281/zenodo.17783099, ODbL v1.0, via BetterGov.ph. Derived from COMELEC results. Our reduced copy, `data/runtime/officials.csv.gz`, is under the same licence.

The officials list covers people elected in 2025 or 2022: no appointed officials and no party-list members. We found no open data on family relations, so relatives are found only if declared. In March 2026 PS-DBM added the official Beneficial Ownership Registry to the PhilGEPS open data portal; it is the next source to connect and is not connected here.

## Main design decisions
1. **No part does another's job.** The model names the work type, rules decide, the language model plans and explains, and code checks the answer.
2. **Awarded cost stands in for the budget,** which the data lacks. A bid above the budget is rejected, so the budget was at least the award: a fail is firm, a pass is provisional.
3. **Unknown is an answer.** Missing data is never filled in.
4. **Real firms are never judged.** Only award history is shown for them, and answers that tie one to wrongdoing are withheld in code.
5. **The model was chosen on validation data** and all results are reported, including where a simpler method does as well.
6. **One set of services** behind the API, the agent and the MCP server; the Streamlit app only calls the API.
7. **Works without a language model.** The same agent graph then runs a rule-based planner.
8. **Our own choices, not law:** the 25% band for price adjustment, the match score weights and the two-step ownership search.

## Cut, and why
- A vector database: 46 passages fit in memory.
- A multilingual model: the titles are in English; notebook 02 shows how to swap one in.
- Other regions, stored user profiles and PDF reports: not needed to answer the question.
- Current tenders and official registries: no usable public source was available.
