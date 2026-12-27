"""Request and response models. They drive validation and the /docs page."""
from datetime import date
from typing import Annotated, Any, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

WorkType = Literal["ROAD", "BRIDGE", "DRAINAGE", "FLOOD_CONTROL", "BUILDING", "OTHER"]
WorkTypeOut = Literal["ROAD", "BRIDGE", "DRAINAGE", "FLOOD_CONTROL", "BUILDING", "OTHER", "UNCERTAIN"]
Recommendation = Literal["PURSUE", "REVIEW_REQUIRED", "DO_NOT_PURSUE"]
State = Literal["MET", "NOT_MET", "UNKNOWN"]
DRAIN = "SIPAG-ACCESS ROADS AND/OR BRIDGES FROM THE NATIONAL ROAD/S LEADING TO MAJOR/ STRATEGIC PUBLIC BUILDINGS/ FACILITIES, CONSTRUCTION OF DRAINAGE OUTFALL AT BOGO-CURVA-MEDELLIN-DAANBANTAYAN-MAYA ROAD, BARANGAY AGUJO, DAANBANTAYAN, CEBU"


class In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


def ex(*examples): return ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, json_schema_extra={"examples": list(examples)})


# ---------- requests
class ClassifyIn(In):
    model_config = ex({"text": DRAIN}, {"text": "Construction of a two-storey health centre, Barangay Lahug, Cebu City"})
    text: str = Field(min_length=3, max_length=2000, description="Any project title or short description, in English. It does not have to be in our data.")


class SearchIn(In):
    model_config = ex({"query": "San Remigio", "work_type": "ROAD", "limit": 5}, {"min_cost": 10000000, "max_cost": 50000000, "limit": 5})
    query: str | None = Field(None, max_length=200, description="Words that must all appear in the title, office or ID")
    work_type: WorkTypeOut | None = Field(None, description="Work type read by our model")
    min_cost: float | None = Field(None, ge=0, le=1e13, description="Lowest awarded cost in PHP")
    max_cost: float | None = Field(None, ge=0, le=1e13, description="Highest awarded cost in PHP")
    status: Literal["Completed", "On-Going", "Not Yet Started", "Terminated"] | None = Field(None, description="Works status in the source")
    company: str | None = Field(None, max_length=80, description="Rank for this FICTIONAL demo company; default Sinag Roadworks")
    limit: int = Field(10, ge=1, le=50); offset: int = Field(0, ge=0, le=20000)


class Profile(In):
    """Company figures. Leave out anything you do not know: it becomes UNKNOWN, never a guess."""
    name: str | None = Field(None, max_length=80)
    work_types: list[WorkType] | None = Field(None, max_length=6)
    preferred_min: float | None = Field(None, ge=0, le=1e13); preferred_max: float | None = Field(None, ge=0, le=1e13)
    philgeps_valid_until: date | None = Field(None, description="PhilGEPS Platinum registration: valid until")
    pcab_valid_until: date | None = Field(None, description="PCAB contractor licence: valid until")
    largest_completed: dict[WorkType, float] | None = Field(None, description="Largest completed contract in PHP, by work type (the SLCC)")
    current_assets: float | None = Field(None, ge=0, le=1e13); current_liabilities: float | None = Field(None, ge=0, le=1e13)
    uncompleted_work: float | None = Field(None, ge=0, le=1e13, description="Value of ongoing work not finished yet, in PHP")
    disclosures_filed: bool | None = Field(None, description="Relations and beneficial owners declared")


class AssessIn(In):
    model_config = ex({"contract_id": "25HG0006"}, {"contract_id": "25HG0006", "partner": "Tanglaw Civil Works"}, {"contract_id": "25HA0014", "abc": 70000000},
                      {"description": "Concreting of a barangay road in Tagbilaran City", "abc": 12000000, "profile": {"name": "My company", "largest_completed": {"ROAD": 8000000}, "current_assets": 5000000, "current_liabilities": 1000000, "uncompleted_work": 0}})
    contract_id: str | None = Field(None, max_length=20, description="An archived Region VII contract. Send this, or description together with abc")
    description: str | None = Field(None, min_length=3, max_length=2000, description="A project title of your own; the model reads its work type live")
    abc: float | None = Field(None, gt=0, le=1e13, description="Approved budget for the contract in PHP. Without it the awarded cost stands in")
    company: str | None = Field(None, max_length=80, description="FICTIONAL demo company, name or ID. Sinag Roadworks (SYN-CO-01) is used only when both company and profile are left out")
    profile: Profile | None = Field(None, description="Your own figures. Whatever is missing becomes UNKNOWN. If you also name a demo company in 'company', these are changes to its figures")
    partner: str | None = Field(None, max_length=80, description="FICTIONAL demo company to try as joint-venture partner")
    work_type: WorkType | None = Field(None, description="Set the work type yourself instead of using the model")
    as_of: date | None = Field(None, description="Check dates as of this day; default today")


class RelativeIn(In):
    relationship: str = Field(min_length=2, max_length=40, description="For example spouse, sibling, cousin, brother-in-law"); office: str = Field(min_length=2, max_length=80, description="Elective office held, for example Governor"); name: str | None = Field(None, max_length=80)


class OwnerIn(In):
    name: str | None = Field(None, min_length=1, max_length=80); id: str | None = Field(None, min_length=1, max_length=40, description="Any stable ID. Two owners with IDs match only on the ID"); share_pct: float | None = Field(None, gt=0, le=100)
    holds_office: str | None = Field(None, min_length=3, max_length=80, description="Elective office this owner holds, for example Mayor. Leave out if none"); relatives_in_office: list[RelativeIn] = Field(default_factory=list, max_length=20, description="Relatives in elective office, as declared by the bidder")

    @model_validator(mode="after")
    def named(self):
        if not (self.name or self.id): raise ValueError("give the owner's name or id")
        return self


class BidderIn(In):
    """A bidder with your own figures. What you leave out becomes UNKNOWN. Real contractors in the DPWH data are never screened."""
    name: str = Field(min_length=2, max_length=80); profile: Profile | None = None; owners: list[OwnerIn] = Field(default_factory=list, max_length=20, description="Declared beneficial owners")
    related_to_procuring_entity: bool | None = Field(None, description="Declared relation to the agency's officials; leave out if not answered")


class BiddersIn(In):
    model_config = ex({"contract_id": "25HG0006"}, {"contract_id": "25HG0006", "bidders": ["Tanglaw Civil Works", "Hiraya Builders", "Marilag Civil Works"]},
                      {"description": "Concreting of a barangay road in Tagbilaran City", "abc": 12000000, "bidders": ["Balanghai Roadworks", {"name": "Sample bidder", "profile": {"philgeps_valid_until": "2027-12-31", "pcab_valid_until": "2027-12-31", "largest_completed": {"ROAD": 8000000}, "current_assets": 5000000, "current_liabilities": 1000000, "uncompleted_work": 0, "disclosures_filed": True}, "owners": [{"id": "SYN-P-G", "share_pct": 40, "relatives_in_office": [{"relationship": "cousin", "office": "Mayor"}]}], "related_to_procuring_entity": False}]})
    contract_id: str | None = Field(None, max_length=20, description="An archived Region VII contract. Send this, or description together with abc"); description: str | None = Field(None, min_length=3, max_length=2000, description="Your own project title; the model reads its work type live")
    abc: float | None = Field(None, gt=0, le=1e13, description="Approved budget in PHP. Without it the awarded cost stands in"); work_type: WorkType | None = Field(None, description="Set the work type yourself instead of using the model")
    bidders: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | BidderIn] | None = Field(None, min_length=1, max_length=20, description="1 to 20 bidders: names or IDs of FICTIONAL demo companies, or your own figures. Leave out for the demo list")
    as_of: date | None = Field(None, description="Check dates as of this day; default today")


class ScreenIn(In):
    model_config = ex({"company": "Habagat Builders"}, {"company": "Kalasag Trading"}, {"company": "SYN-CO-05"})
    company: str = Field(min_length=1, max_length=80, description="Name or ID. The demo companies are FICTIONAL; a real firm always returns NOT_CHECKED")
    as_of: date | None = None


class RegulationIn(In):
    model_config = ex({"question": "How large must my single largest completed contract be?"}, {"question": "What is the VAT rate on cement?"})
    question: str = Field(min_length=3, max_length=400)
    limit: int = Field(3, ge=1, le=5, description="How many passages to retrieve")
    method: Literal["hybrid", "bm25", "dense"] = Field("hybrid", description="bm25 matches words, dense matches meaning, hybrid joins both")


class AgentIn(In):
    model_config = ex({"question": "Should Sinag bid on 25HG0006? If not, what would fix it?"}, {"question": "Is Habagat Builders a safe partner?"})
    question: str = Field(min_length=3, max_length=1000)
    contract_id: str | None = Field(None, max_length=20, description="Contract the question is about, if the question says 'this contract'")
    company: str | None = Field(None, max_length=80, description="FICTIONAL demo company asking; Sinag Roadworks when both company and profile are left out")
    profile: Profile | None = Field(None, description="Your own figures, or changes to the named company's figures")


# ---------- responses
class Source(BaseModel):
    id: str; type: Literal["contract", "regulation", "synthetic", "public_data"]; title: str; url: str | None = None; section: str | None = None


class Env(BaseModel):
    """Every service answer has the same frame."""
    sources: list[Source] = Field(description="Where the answer comes from")
    data_mode: Literal["REAL", "SYNTHETIC", "ENTERED_BY_CALLER"] = Field(description="SYNTHETIC when any FICTIONAL company data was used; ENTERED_BY_CALLER when the result rests on your own unchecked figures")
    limits: list[str] = Field(description="What to keep in mind, including the archived status")


class Relevance(BaseModel): score: int; parts: dict[str, int]; note: str


class Contract(BaseModel):
    contract_id: str; description: str; cost_php: float | None; office: str; region: str; effectivity_date: str | None; expiry_date: str | None; status: str | None; accomplishment_pct: float | None
    work_type: WorkTypeOut; work_type_best_guess: WorkType; model_confidence: float; archive_status: str; relevance: Relevance | None = None


class Firm(BaseModel): id: str | None; name: str; former_name: str | None
class ContractDetail(Contract): programme_text: str; project_text: str; awarded_to: list[Firm]; model_answers: dict[str, WorkType]; shipped_model: str
class ContractOut(Env): data: ContractDetail
class SearchData(BaseModel): total: int; ranked_for: str; contracts: list[Contract]
class SearchOut(Env): data: SearchData


class ClassifyOut(BaseModel):
    text: str; work_type: WorkTypeOut = Field(description="UNCERTAIN when confidence is below the threshold"); best_guess: WorkType; confidence: float; uncertain: bool; threshold: float
    probabilities: dict[WorkType, float]; keyword_baseline: WorkType = Field(description="What simple keyword rules would say, for comparison"); programme_text: str; project_text: str; tokens_read: int; truncated: bool; model: str; inference_ms: float


class Numbers(BaseModel): needed: float | None = None; held: float | None = None; gap_pct: float | None = None; work_type: WorkType | None = None
class Rule(BaseModel): id: str; name: str; state: State; reason: str; numbers: Numbers | None; citations: list[str]
class Change(BaseModel): rule: str; state: State; action: str; citations: list[str]
class Kind(BaseModel): type: WorkType; uncertain: bool; model_confidence: float; source: str


class AssessData(BaseModel):
    contract_id: str | None; description: str | None; company: str; partner: str | None; as_of: str; recommendation: Recommendation; work_type: Kind; abc_used: float | None; abc_basis: str; rules: list[Rule]
    break_even_abc: float | None = Field(description="Largest budget at which the experience and capacity rules still hold"); break_even_note: str; relevance: Relevance; what_would_change: list[Change]; notes: list[str]


class Flag(BaseModel): code: Literal["BLACKLIST_RECORD", "RELATED_TO_AGENCY", "OWNER_OF_BLACKLISTED_FIRM", "SHARED_OWNER_AMONG_BIDDERS", "OWNER_HOLDS_OFFICE", "RELATIVE_IN_OFFICE", "POSSIBLE_OFFICIAL_NAME_MATCH", "SIMILAR_NAME", "MISSING_DOCUMENTS"]; title: str; reason: str; citations: list[str]
class RelativeOut(BaseModel): relationship: str; office: str; name: str | None = None
class OwnerOut(BaseModel): name: str; share_pct: float | None; source: str; holds_office: str | None; relatives_in_office: list[RelativeOut]
class OfficialMatch(BaseModel): name: str; office: str; place: str; year_elected: int
class OfficialData(BaseModel): name: str; count: int; matches: list[OfficialMatch]; message: str; note: str
class AwardFacts(BaseModel): contracts_in_region_vii: int; latest_contract: str | None; latest_started: str | None; note: str


class BidderOut(BaseModel):
    name: str; id: str | None; kind: Literal["FICTIONAL", "ENTERED_BY_CALLER", "REAL", "UNKNOWN"]; outcome: Literal["QUALIFIED", "NEEDS_REVIEW", "NOT_QUALIFIED", "NOT_CHECKED"] = Field(description="QUALIFIED: passed the automated pre-screen. NOT_CHECKED: a real firm or an unknown name, never judged")
    main_reason: str; main_citations: list[str]; flags: list[Flag]; rules: list[Rule]; owners: list[OwnerOut]; next_step: str = Field(description="Next step for the evaluator"); award_facts: AwardFacts | None


class Evidence(BaseModel): bidder: str; share_pct: float | None; date: str | None; source: str; source_id: str | None
class Finding(BaseModel): type: str; owner: str; owner_id: str | None; basis: str; bidders: list[str]; evidence: list[Evidence]; reason: str; citations: list[str]; next_step: str
class Counts(BaseModel): bidders: int; qualified: int; needs_review: int; not_qualified: int; not_checked: int
class Project(BaseModel): contract_id: str | None; description: str | None; work_type: Kind; abc_used: float | None; abc_basis: str
class Link(BaseModel): owner: str; company: str; share_pct: float | None; bidder: bool; active_record: bool
class BiddersData(BaseModel): project: Project; as_of: str; demo_list: bool; counts: Counts; bidders: list[BidderOut]; cross_bidder_findings: list[Finding]; ownership_links: list[Link]; next_step: str; meaning: str
class BiddersOut(Env): data: BiddersData
class OfficialOut(Env): data: OfficialData
class AssessOut(Env): data: AssessData; data_mode_parts: dict[str, str]
class Hop(BaseModel):
    from_: str = Field(alias="from"); relation: str; to: str; share_pct: float; date: str; source_id: str; source: str


class Record(BaseModel):
    id: str; company: str; from_: str = Field(alias="from"); to: str; source: str


class ScreenData(BaseModel):
    company: str; id: str | None; fictional: bool; status: Literal["RECORD_FOUND", "DOCUMENTED_RELATIONSHIP_REVIEW", "POSSIBLE_NAME_MATCH", "NO_MATCH_IN_FICTIONAL_REGISTER", "NOT_CHECKED"]
    recommendation: Literal["DO_NOT_PURSUE", "REVIEW_REQUIRED", "NO_FINDING", "NOT_CHECKED"]; message: str; hops: int; path: list[Hop]; record: Record | None; as_of: str; citations: list[str]


class ScreenOut(Env): data: ScreenData
class PartnerFirm(BaseModel): contractor_id_in_source: str; name: str; former_name: str | None; matching_contract: str; matching_contract_cost: float; started: str | None; matching_contracts: int
class PartnerData(BaseModel): contract_id: str; work_type: WorkTypeOut; needed_contract_value: float | None; total: int; sorted_by: str | None = None; partners: list[PartnerFirm]; note: str
class PartnerOut(Env): data: PartnerData
class Passage(BaseModel): id: str; law: str; section: str; title: str; text: str; text_type: str; url: str
class Issue(BaseModel): text: str; start: int; why: str
class Grounding(BaseModel): ok: bool; figures: int; citations: int; issues: list[Issue]; label: str


class RegulationOut(BaseModel):
    question: str; answered: bool; answer: str; mode: Literal["llm", "extractive", "refused", "guardrail"] = Field(description="llm: written by the model and passed the source check. extractive: the passage as it stands. refused: not in the sources"); notice: str | None; model: str | None
    passages: list[Passage]; match: dict[str, Any] | None; grounding: Grounding; limits: list[str]


class Step(BaseModel): step: int; tool: str; input: Any; status: Literal["ok", "error"]; summary: str; output: dict[str, Any] | None
class AgentOut(BaseModel):
    question: str; answer: str; mode: Literal["llm", "rules", "guardrail"] = Field(description="llm: planned and written by the language model. rules: same graph with the rule-based planner"); notice: str | None; model: str | None; trace: list[Step] = Field(description="Every tool call with its input and result"); grounding: Grounding; limits: list[str]


class Edge(BaseModel):
    from_: str = Field(alias="from"); to: str; when: str | None


class GraphOut(BaseModel): mermaid: str; nodes: list[str]; edges: list[Edge]
class Health(BaseModel): status: Literal["ok"]; version: str
class Ready(BaseModel): status: Literal["ready"]; contracts: int; regulation_passages: int; classifier: str; llm: str | None = Field(description="Provider and model, or null when no token is set"); api_key_required: bool
class ErrorBody(BaseModel): code: str; message: str; request_id: str; details: list[dict[str, Any]] | None = None
class ErrorOut(BaseModel): error: ErrorBody
