"""BidScopeAI REST API. Thin: it validates, calls one service, and returns the result."""
import hmac
import logging
import re
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path as FilePath
from typing import Annotated
from fastapi import APIRouter, Depends, FastAPI, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from .. import __version__
from ..agent import Agent
from ..config import Settings
from ..llm import from_env
from ..officials import NeedFullName
from ..services import MODEL_NAMES, TOOL_SPECS, BadInput, BidScope, NotFound
from . import schemas as S

log = logging.getLogger("bidscope")
ABOUT = """**For a government agency: which bidders on this project pass the legal checks, which need a closer look, and which bidders are linked to each other?** For a contractor: would I qualify, and what would fix it?

A trained model reads the work type, plain rules check every bidder under RA 12009, and a language model only plans and explains. Every answer lists its sources and limits.

* An outcome is an **automated pre-screen**. The bids and awards committee (BAC) decides. A flag asks for a human check and is not proof of wrongdoing.
* Contracts are **real, archived and already awarded** (DPWH, Region VII). Nothing here is an invitation to bid.
* Companies, people, ownership and the blacklist register are **FICTIONAL**, invented for the demo. Real firms are never judged. With official data the same check would run on real bidders.
* Missing information is `UNKNOWN`, never a guess. Advisory only, not legal advice.

Start with **POST /v1/screening/bidders**. Its examples are ready to run."""
TAGS = [{"name": "Screening", "description": "For the agency: every bidder on one project, side by side."}, {"name": "Tenders", "description": "Read, search and classify project titles."}, {"name": "Assessments", "description": "Eligibility by plain rules, with a source for each."}, {"name": "Integrity", "description": "Screening on a FICTIONAL register and ownership graph, and a name lookup in real election results."},
        {"name": "Partners", "description": "Award history of real firms. Never an endorsement."}, {"name": "Regulations", "description": "Answers from cited passages of RA 12009, its rules, RA 3019 and the Constitution, or a refusal."}, {"name": "Agent", "description": "A tool-calling assistant over the same services."}, {"name": "Model and data", "description": "What was measured, on what."}, {"name": "Service", "description": "Health checks."}]
ERR = {k: {"model": S.ErrorOut, "description": v} for k, v in {400: "The request cannot be answered as asked", 401: "Missing or wrong X-API-Key", 404: "Not in the data", 422: "The request is not valid", 429: "Too many language model requests"}.items()}
errs = lambda *codes: {c: ERR[c] for c in (401, 422, *codes)}
key_header = APIKeyHeader(name="X-API-Key", auto_error=False, description="Only needed when the server sets BIDSCOPE_API_KEY")


def create_app(settings=None, llm="env", llm_per_minute=20):
    st = settings or Settings()

    @asynccontextmanager
    async def life(app):
        app.state.svc = BidScope(st); app.state.agent = Agent(app.state.svc, from_env() if llm == "env" else llm); yield

    app = FastAPI(title="BidScopeAI", version=__version__, description=ABOUT, openapi_tags=TAGS, lifespan=life, docs_url=None, redoc_url=None, swagger_ui_parameters={"defaultModelsExpandDepth": -1, "tryItOutEnabled": True, "displayRequestDuration": True})
    if st.cors: app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in st.cors.split(",") if o.strip()], allow_methods=["GET", "POST"], allow_headers=["Content-Type", "X-API-Key"])
    recent = deque()

    def error(request, status, code, message, details=None):
        rid = getattr(request.state, "rid", "unknown"); return JSONResponse({"error": {"code": code, "message": message, "request_id": rid, "details": details}}, status, headers={"X-Request-ID": rid})

    @app.middleware("http")
    async def track(request: Request, call_next):
        given = request.headers.get("x-request-id", ""); rid = request.state.rid = given if re.fullmatch(r"[A-Za-z0-9_-]{8,64}", given) else uuid.uuid4().hex[:16]; t = time.perf_counter()
        try: r = await call_next(request)
        except Exception:
            log.exception("request %s failed", rid); return error(request, 500, "internal_error", "Something went wrong on our side.")
        r.headers["X-Request-ID"] = rid; r.headers["X-Response-Time-ms"] = f"{(time.perf_counter() - t) * 1000:.1f}"; return r

    @app.exception_handler(NotFound)
    async def _nf(q, e): return error(q, 404, "not_found", str(e))

    @app.exception_handler(NeedFullName)
    async def _full(q, e): return error(q, 422, "full_name_required", str(e))

    @app.exception_handler(BadInput)
    async def _bad(q, e): return error(q, 400, "bad_request", str(e))

    @app.exception_handler(RequestValidationError)
    async def _val(q, e): return error(q, 422, "invalid_request", "Some fields are not valid.", [{"field": "body" if d["type"] == "json_invalid" else ".".join(str(x) for x in d["loc"] if x != "body") or "body", "problem": d["msg"]} for d in e.errors()])

    @app.exception_handler(HTTPException)
    async def _http(q, e): return error(q, e.status_code, {401: "unauthorized", 404: "not_found", 405: "method_not_allowed", 429: "too_many_requests"}.get(e.status_code, "http_error"), str(e.detail))

    def auth(key: Annotated[str | None, Depends(key_header)] = None):
        if st.api_key and not hmac.compare_digest((key or "").encode(), st.api_key.encode()): raise HTTPException(401, "Send a valid X-API-Key header.")

    def services(request: Request) -> BidScope: return request.app.state.svc
    Svc = Annotated[BidScope, Depends(services)]

    def model(request: Request):
        a = request.app.state.agent
        if a.llm:
            now = time.monotonic()
            while recent and now - recent[0] > 60: recent.popleft()
            if len(recent) >= llm_per_minute: raise HTTPException(429, "Too many language model requests. Try again in a minute.")
            recent.append(now)
        return a
    Bot = Annotated[Agent, Depends(model)]
    prof = lambda p: None if p is None else p.model_dump(mode="json", exclude_unset=True)

    app.mount("/static", StaticFiles(directory=FilePath(__file__).parent / "static"), name="static")

    @app.get("/docs", include_in_schema=False)
    def docs(): return get_swagger_ui_html(openapi_url="/openapi.json", title="BidScopeAI: API documentation", swagger_js_url="/static/swagger-ui-bundle.js", swagger_css_url="/static/swagger-ui.css", swagger_favicon_url="data:,", swagger_ui_parameters=app.swagger_ui_parameters)

    @app.get("/", include_in_schema=False)
    def home(): return RedirectResponse("/docs")

    @app.get("/health", response_model=S.Health, tags=["Service"], summary="Is the process up?")
    def health(): return {"status": "ok", "version": __version__}

    @app.get("/ready", response_model=S.Ready, tags=["Service"], summary="Are data and models loaded?")
    def ready(svc: Svc, request: Request):
        m = request.app.state.agent.llm; return {"status": "ready", "contracts": len(svc.rows), "regulation_passages": len(svc.regs), "classifier": "MiniLM fine-tuned by us, int8 ONNX", "llm": m.label if m else None, "api_key_required": bool(st.api_key)}

    v1 = APIRouter(prefix="/v1", dependencies=[Depends(auth)])

    @v1.post("/screening/bidders", response_model=S.BiddersOut, tags=["Screening"], summary="Pre-screen all bidders on one project", responses=errs(400, 404))
    def bidders(body: S.BiddersIn, svc: Svc):
        """Runs the six rules on every bidder, then checks the bidders against each other for shared owners, and owners for declared or possible links to elected officials. Any failed rule gives `NOT_QUALIFIED`, any unknown or flag gives `NEEDS_REVIEW`, otherwise `QUALIFIED`: passed the automated pre-screen, the BAC decides. Real firms return `NOT_CHECKED` with award history only."""
        a = body.model_dump(mode="json", exclude={"bidders"}); return svc.screen_bidders(**a, bidders=None if body.bidders is None else [b if isinstance(b, str) else b.model_dump(mode="json", exclude_unset=True) for b in body.bidders])

    @v1.get("/officials/search", response_model=S.OfficialOut, tags=["Integrity"], summary="Does an owner share a name with an elected official?", responses=errs(400))
    def officials(svc: Svc, name: Annotated[str, Query(min_length=2, max_length=120, examples=["Juan Dela Cruz"], description="First and last name. A surname alone is refused")]):
        """Looks in real, public election results (local and House winners 2025, senators 2022 and 2025, President and Vice President 2022). A shared name does not prove identity, and no family tie is inferred. Appointed officials and party-list members are not covered."""
        return svc.check_official_name(name)

    @v1.get("/metadata", tags=["Model and data"], summary="Data sources, counts, companies and work types", responses=errs())
    def metadata(svc: Svc):
        return {"region": svc.region, "archive_notice": "All contracts were already awarded. Not an invitation to bid.", "work_types": svc.classifier.labels, "source": svc.manifest, "counts": svc.stats, "officials": svc.officials.meta,
                "fictional_companies": [{"id": c["id"], "name": c["name"] + " (FICTIONAL)", "profile": c} for c in svc.fixtures["companies"]], "regulations": [{"id": r["id"], "law": r["short"], "section": r["section"], "title": r["title"], "url": r["url"]} for r in svc.regs], "demo_screening": svc.fixtures["demo_screening"], "tools": [t["name"] for t in TOOL_SPECS]}

    @v1.get("/metrics", tags=["Model and data"], summary="Measured model and retrieval quality", responses=errs())
    def metrics(svc: Svc): return {"classifier": svc.metrics, "retrieval": svc.retrieval_metrics, "onnx_check": svc.classifier.cfg["onnx_check"], "model_names": MODEL_NAMES}

    @v1.post("/tenders/classify", response_model=S.ClassifyOut, tags=["Tenders"], summary="Read the work type of any project title, live", responses=errs())
    def classify(body: S.ClassifyIn, svc: Svc):
        """Runs our fine-tuned MiniLM on the text you send. Below the confidence threshold the answer is `UNCERTAIN`."""
        t = time.perf_counter(); d = svc.classify(body.text); return {**d, "inference_ms": round((time.perf_counter() - t) * 1000, 1)}

    @v1.post("/tenders/search", response_model=S.SearchOut, tags=["Tenders"], summary="Search archived contracts, ranked by fit", responses=errs(404))
    def search(body: S.SearchIn, svc: Svc):
        """Already awarded contracts in Region VII. The match score says how well a contract suits the company, not the chance of winning."""
        a = body.model_dump(); return svc.search_contracts(profile=svc.profile(a.pop("company")), **a)

    @v1.get("/tenders/{contract_id}", response_model=S.ContractOut, tags=["Tenders"], summary="One archived contract", responses=errs(404))
    def tender(svc: Svc, contract_id: Annotated[str, Path(max_length=20, examples=["24HD0117"], description="Contract ID in the DPWH list")]): return svc.get_contract(contract_id)

    @v1.post("/assessments/bid", response_model=S.AssessOut, tags=["Assessments"], summary="Would this company qualify, and what would fix it?", responses=errs(400, 404))
    def assess(body: S.AssessIn, svc: Svc):
        """Six rules (seven for a joint venture), each `MET`, `NOT_MET` or `UNKNOWN` with numbers and citations. Any fail gives `DO_NOT_PURSUE`, any unknown gives `REVIEW_REQUIRED`. No model or LLM decides eligibility; the trained model only names the work type."""
        return svc.assess_bid(**{**body.model_dump(mode="json"), "profile": prof(body.profile)})

    @v1.post("/integrity/screen", response_model=S.ScreenOut, response_model_by_alias=True, tags=["Integrity"], summary="Check a company on the FICTIONAL register", responses=errs(400))
    def screen(body: S.ScreenIn, svc: Svc):
        """Follows ownership links for two steps. A shared owner means a person must review it; it never means the company is blacklisted. Real firms return `NOT_CHECKED`."""
        return svc.screen_company(**body.model_dump(mode="json"))

    @v1.get("/partners", response_model=S.PartnerOut, tags=["Partners"], summary="Real firms with matching experience", responses=errs(404))
    def partners(svc: Svc, contract_id: Annotated[str, Query(max_length=20, examples=["25HG0006"])], limit: Annotated[int, Query(ge=1, le=10)] = 5, abc: Annotated[float | None, Query(gt=0, le=1e13, allow_inf_nan=False, description="Approved budget in PHP, if known")] = None):
        """Firms that completed, on their own, a contract of the same work type worth at least half the budget. Award history only."""
        return svc.find_partners(contract_id, abc=abc, limit=limit)

    @v1.post("/regulations/query", response_model=S.RegulationOut, tags=["Regulations"], summary="Ask the law, get a cited answer or a refusal", responses=errs(429))
    def regulations(body: S.RegulationIn, bot: Bot):
        """Retrieves passages of RA 12009, its rules, RA 3019 and the Constitution, then answers from them. With a Hugging Face token the answer is written by the model and shown only if every figure and citation passes a check in code. Without one, the closest passage is returned as it stands."""
        return {"question": body.question, **bot.answer_regulation(body.question, body.limit, body.method)}

    @v1.post("/agent/ask", response_model=S.AgentOut, tags=["Agent"], summary="Ask in plain words; the agent picks the tools", responses=errs(404, 429))
    def ask(body: S.AgentIn, svc: Svc, bot: Bot):
        """The language model plans up to eight tool calls over the services above and explains the result. `trace` shows every call. `grounding` is a check in code that each figure and citation came from a tool. Built with LangGraph. Without a Hugging Face token the same graph runs with a rule-based planner and says so."""
        p = svc.profile(body.company, prof(body.profile)); cid = body.contract_id and svc.get_contract(body.contract_id)["data"]["contract_id"]
        return {"question": body.question, **bot.ask(body.question, p, cid), "limits": ["Advisory only, not legal advice.", "Contracts are archived and already awarded.", "Demo company data is FICTIONAL."]}

    @v1.get("/agent/graph", response_model=S.GraphOut, tags=["Agent"], summary="The agent's LangGraph graph, as a Mermaid diagram", responses=errs())
    def graph(request: Request): return request.app.state.agent.diagram()

    app.include_router(v1); return app


app = create_app()
