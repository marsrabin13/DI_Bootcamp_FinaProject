"""Thin Streamlit client. Every result on the page comes from one HTTP call to the BidScope API, and each tab shows that call.
API_URL (environment or Streamlit secret) points at a running API. Without it, the API starts inside this app on 127.0.0.1."""
import csv
import datetime as dt
import io
import json
import os
import re
import shlex
import socket
import sys
import threading
import time
from pathlib import Path
import httpx
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
st.set_page_config(page_title="BidScopeAI", layout="centered", initial_sidebar_state="collapsed")
SECRETS = ["API_URL", "BIDSCOPE_API_KEY", "HF_TOKEN", "HF_MODEL", "LLM_BASE_URL"]
WORK = {"ROAD": "Road", "BRIDGE": "Bridge", "DRAINAGE": "Drainage", "FLOOD_CONTROL": "Flood control", "BUILDING": "Building", "OTHER": "Other works", "UNCERTAIN": "Uncertain"}
STATE = {"MET": ":green-badge[Met]", "NOT_MET": ":red-badge[Not met]", "UNKNOWN": ":orange-badge[Unknown]"}
OUTCOME = {"QUALIFIED": ("green", "Passed pre-screen"), "NEEDS_REVIEW": ("orange", "Needs review"), "NOT_QUALIFIED": ("red", "Not qualified"), "NOT_CHECKED": ("gray", "Not checked")}
VERDICT = {"PURSUE": (st.success, "Pursue"), "REVIEW_REQUIRED": (st.warning, "Review first"), "DO_NOT_PURSUE": (st.error, "Do not pursue")}


@st.cache_resource(show_spinner="Starting the API and loading the model")
def start_api():
    """Load secrets into the environment, then use API_URL or run the API in a background thread."""
    try: stored = {k: str(st.secrets[k]) for k in SECRETS if k in st.secrets}
    except Exception: stored = {}   # no secrets file
    for k, v in stored.items(): os.environ.setdefault(k, v)
    if os.getenv("API_URL"): return os.environ["API_URL"].rstrip("/"), "remote"
    sys.path.insert(0, str(ROOT / "src")); import uvicorn
    from bidscope.api.main import create_app
    with socket.socket() as s:
        try: s.bind(("127.0.0.1", 8000))
        except OSError: s.close(); s = socket.socket(); s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]; s.close()
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")); threading.Thread(target=server.run, daemon=True).start()
    for _ in range(600):
        if server.started: return f"http://127.0.0.1:{port}", "inside this app"
        time.sleep(0.1)
    raise RuntimeError("The API did not start")


API, WHERE = start_api()


def call(slot, method, path, body=None, params=None):
    """One API call. The request and response are kept so the tab can show them."""
    key = os.getenv("BIDSCOPE_API_KEY", ""); t = time.perf_counter()
    try:
        r = httpx.request(method, API + path, json=body, params=params, headers={"X-API-Key": key} if key else {}, timeout=180); status = r.status_code
        try: data = r.json()
        except ValueError: data = {"error": {"message": f"The API sent no JSON (status {status})."}}
    except httpx.HTTPError: status, data = 0, {"error": {"message": "The API could not be reached. It may be waking up; try again in a minute."}}
    st.session_state[slot] = {"method": method, "path": path + (f"?{httpx.QueryParams(params)}" if params else ""), "body": body, "status": status, "data": data, "ms": (time.perf_counter() - t) * 1000}


def result(slot):
    """The answer in this slot, or None after showing why there is none."""
    r = st.session_state.get(slot)
    if not r: return None
    if r["status"] == 200: return r["data"]
    e = r["data"].get("error", {}); st.info("Not done. " + e.get("message", "The API refused this request."))
    for d in e.get("details") or []: st.caption(f"{d['field']}: {d['problem']}")
    return None


def show_call(slot):
    r = st.session_state.get(slot)
    if not r: return
    with st.expander(f"API call: {r['method']} {r['path']}"):
        key = ' \\\n  -H "X-API-Key: $BIDSCOPE_API_KEY"' if os.getenv("BIDSCOPE_API_KEY") else ""; curl = f"curl -X {r['method']} {shlex.quote(API + r['path'])}{key}"; st.caption(f"Status {r['status']}, {r['ms']:.0f} ms")
        if r["body"] is not None:
            st.markdown("Request"); st.code(json.dumps(r["body"], indent=2, ensure_ascii=False), language="json"); curl += " \\\n  -H 'Content-Type: application/json' \\\n  -d " + shlex.quote(json.dumps(r["body"], ensure_ascii=False))
        st.markdown("Same call with curl"); st.code(curl, language="bash"); st.markdown("Response"); st.json(r["data"], expanded=1)


def md(s): return re.sub(r"([\\`*_{}\[\]<>#|~$:])", r"\\\1", str(s))   # data is text, never markup
def peso(x): return "not recorded" if x is None else f"PHP {x:,.2f}"
def number(s): return float(s.replace(",", "").strip()) if s and s.strip() else None
def full(d): return {k: v for k, v in d.items() if v is not None}


RESULTS = ("ask", "bidders", "screen", "classify", "console", "find", "assess", "partners", "graph", "official")


def clear(*slots):
    """Forget old answers, so none is ever shown under a different question or user."""
    for k in slots or RESULTS: st.session_state.pop(k, None)


def call_once(slot, path):
    if st.session_state.get(slot, {}).get("status") != 200: call(slot, "GET", path)


def dot(g):
    return g.replace("\\", "").replace('"', "'")



def api_console():
    st.subheader("The API behind every screen"); st.markdown("Every tab only calls this API. Pick an endpoint, change the request if you like, and press Send.")
    if st.session_state.get("spec", {}).get("status") != 200: call("spec", "GET", "/openapi.json")
    if spec := result("spec"):
        ends = [(m.upper(), p, o) for p, ops in spec["paths"].items() for m, o in ops.items()]; st.dataframe(pd.DataFrame([{"Method": m, "Path": p, "What it does": o["summary"]} for m, p, o in ends]), hide_index=True)
        k = st.selectbox("Try an endpoint", range(len(ends)), index=next((i for i, e in enumerate(ends) if e[1] == "/v1/screening/bidders"), 0), format_func=lambda i: f"{ends[i][0]} {ends[i][1]}"); m, p, o = ends[k]
        if o.get("description"): st.caption(md(o["description"].replace("`", "")))
        examples = []
        if m == "POST":
            ref = o["requestBody"]["content"]["application/json"]["schema"]["$ref"].split("/")[-1]; examples = spec["components"]["schemas"][ref].get("examples", [])
        n = st.selectbox("Example", range(len(examples)), format_func=lambda i: json.dumps(examples[i], ensure_ascii=False)[:70]) if len(examples) > 1 else 0
        with st.form("api_form"):
            raw = st.text_area("Request body (JSON)", json.dumps(examples[n], indent=2, ensure_ascii=False), height=170, key=f"raw{k}-{n}") if examples else None
            args = {a["name"]: (a["in"], st.text_input(a["name"] + (" (required)" if a.get("required") else ""), str((a["schema"].get("examples") or [a["schema"].get("default", "")])[0]) if a["schema"].get("examples") else str(a["schema"].get("default", "")), key=f"arg{k}{a['name']}")) for a in o.get("parameters", []) if a["in"] != "header"}
            if st.form_submit_button("Send", type="primary"):
                try:
                    from urllib.parse import quote
                    for a, (where, v) in args.items(): p = p.replace("{" + a + "}", quote(v, safe="")) if where == "path" else p
                    call("console", m, p, json.loads(raw) if raw else None, {a: v for a, (w, v) in args.items() if w == "query" and v} or None)
                except json.JSONDecodeError as e: st.info(f"The body is not valid JSON: {e.msg}, line {e.lineno}.")
        if r := st.session_state.get("console"): st.info(f"{r['method']} {md(r['path'])}: status {r['status']}, {r['ms']:.0f} ms"); st.json(r["data"], expanded=2)
        show_call("console")


def screen_bidders():
    st.subheader("Screen all bidders on one project"); st.markdown("Use this before the bids are evaluated. Pick the project, check the list of bidders, then press Screen bidders to see who passes, who needs a closer look, and who is linked to whom.")
    call_once("metadata", "/v1/metadata"); info = result("metadata")
    if not info: return
    names = {c["id"]: c["name"] for c in info["fictional_companies"]}; demo = info["demo_screening"]
    own = st.radio("Project", ["An archived contract", "My own project title"], horizontal=True, key="sb_mode") == "My own project title"
    if not own: P = {"25HG0006: road in San Remigio, PHP 93.8 million": "25HG0006", "25HF0005: road, PHP 66.9 million": "25HF0005", "25HA0014: road in Bohol, PHP 40.9 million": "25HA0014", "24HD0117: a drain that says road, PHP 19.5 million": "24HD0117", "Another contract ID": None}; cid = P[st.selectbox("Archived contract, used for practice", P)]
    with st.form("bidders_form"):
        if own: body = {"description": st.text_area("Project title", "Concreting of a barangay road in Tagbilaran City", max_chars=2000)}; abc = st.text_input("Approved budget (ABC) in PHP", "12,000,000")
        else: body = {"contract_id": cid or st.text_input("Contract ID", "25HH0058", max_chars=20)}; abc = st.text_input("Approved budget (ABC) in PHP, if known", placeholder="Without it the awarded cost stands in")
        chosen = st.multiselect("Bidders (all FICTIONAL)", list(names), default=demo["bidders"], format_func=names.get); st.caption("To screen your own list, send the bidders' figures and declared owners through the API.")
        if st.form_submit_button("Screen bidders", type="primary"):
            try:
                if chosen: call("bidders", "POST", "/v1/screening/bidders", full({**body, "abc": number(abc), "bidders": chosen}))
                else: st.session_state.pop("bidders", None); st.info("Choose at least one bidder.")
            except ValueError: st.session_state.pop("bidders", None); st.info("Write the budget as a number.")
    if d := result("bidders"):
        d = d["data"]; c, p = d["counts"], d["project"]; st.markdown(f"**{md(p['contract_id'] or 'Your project')}**: {md(p['description'])}  \n{WORK[p['work_type']['type']]}{', the model is not sure' if p['work_type']['uncertain'] else ''}, budget used {peso(p['abc_used'])}")
        with st.container(horizontal=True):
            for k, n in (("QUALIFIED", c["qualified"]), ("NEEDS_REVIEW", c["needs_review"]), ("NOT_QUALIFIED", c["not_qualified"])): st.metric(OUTCOME[k][1], n, width="content")
        st.caption(md(d["meaning"]) + " The bids and awards committee (BAC) decides.")
        law = lambda b: ", ".join(b["main_citations"]) or "None"; short = lambda b: b["flags"][0]["title"] if b["flags"] and (b["outcome"] == "NEEDS_REVIEW" or b["flags"][0]["code"] in ("BLACKLIST_RECORD", "RELATED_TO_AGENCY")) else b["main_reason"].split(":")[0] + (": not met" if b["outcome"] == "NOT_QUALIFIED" else ": open" if b["outcome"] == "NEEDS_REVIEW" else "") if b["rules"] else b["main_reason"]
        st.table(pd.DataFrame([{"Bidder and outcome": f"**{md(b['name'])}** :{OUTCOME[b['outcome']][0]}-badge[{OUTCOME[b['outcome']][1]}]", "Main reason and law": f"{md(short(b).rstrip('.'))}. :gray[{md(law(b))}]"} for b in d["bidders"]]).set_index("Bidder and outcome"))
        out = io.StringIO(); w = csv.writer(out); w.writerow(["Bidder", "Outcome", "Main reason", "Law", "Flags", "Next step", "Project", "Checked as of"]); safe = lambda x: "'" + x if str(x)[:1] in ("=", "+", "-", "@") else x
        for b in d["bidders"]: w.writerow([safe(x) for x in (b["name"], b["outcome"], b["main_reason"], law(b), "; ".join(f["title"] for f in b["flags"]), b["next_step"], p["contract_id"] or p["description"], d["as_of"])])
        st.download_button("Download as CSV", "\ufeff" + out.getvalue(), "bidder_screening.csv", "text/csv")
        st.markdown("**Who owns whom**")
        groups = {f["owner"] for f in d["cross_bidder_findings"]} | {x["owner"] for x in d["ownership_links"] if not x["bidder"]}; show = [x for x in d["ownership_links"] if x["owner"] in groups]
        if show:
            nodes = "".join(f'"{dot(o)}"[label="{dot(o)}",shape=ellipse,fillcolor="#1F5FA8",fontcolor=white];' for o in sorted({x["owner"] for x in show})) + "".join(f'"{dot(n)}"[label="{dot(n)}' + ("\\nactive record" if r else "") + ("" if b else "\\nnot bidding") + '"' + (',fillcolor="#FBE3E1",color="#B3261E"' if r else "") + "];" for n, r, b in sorted({(x["company"], x["active_record"], x["bidder"]) for x in show}))
            st.graphviz_chart('digraph{rankdir=LR;bgcolor=transparent;node[shape=box,style="rounded,filled",fillcolor="#E1EDF9",color="#1F5FA8",fontcolor="#1E3A5F",fontname=Helvetica];edge[color="#5B7DA3",fontcolor="#1E3A5F",fontname=Helvetica,fontsize=11];' + nodes + "".join(f'"{dot(x["owner"])}"->"{dot(x["company"])}"[label="{x["share_pct"]:g}%"];' if x["share_pct"] else f'"{dot(x["owner"])}"->"{dot(x["company"])}";' for x in show) + "}")
            for f in d["cross_bidder_findings"]: st.markdown(f"- {md(f['owner'])} is a declared owner of {md(' and '.join(f['bidders']))}. {md(f['next_step'])} :gray[{md(', '.join(f['citations']))}]")
        else: st.markdown("No bidders on this list share a declared owner.")
        st.markdown("**Next step for the evaluator**  \n" + md(d["next_step"])); st.markdown("**Details per bidder**")
        for b in d["bidders"]:
            with st.expander(f"{b['name']}: {OUTCOME[b['outcome']][1]}"):
                st.markdown(md(b["main_reason"])); st.markdown("**Next step:** " + md(b["next_step"]))
                for f in b["flags"]: st.markdown(f"**{md(f['title'])}**  \n{md(f['reason'])}  \n:gray[{md(', '.join(f['citations']))}]")
                for r in b["rules"]: st.markdown(f"{md(r['name'])} {STATE[r['state']]}  \n{md(r['reason'])}  \n:gray[{md(', '.join(r['citations']))}]")
                for o in b["owners"]: st.caption(md(f"Owner: {o['name']}{'' if o['share_pct'] is None else f', {o['share_pct']:g}%'}{f', declared office: {o['holds_office']}' if o['holds_office'] else ''}{''.join(f', declared {r['relationship']} in office: {r['office']}' for r in o['relatives_in_office'])}. {o['source']}"))
        st.caption("The register and all bidders are FICTIONAL. With official blacklist and ownership data the same check would run on real bidders.")
    show_call("bidders")


def company_check():
    st.subheader("Check one company"); st.markdown("Use this for a single company. Type its name and press Check to see register records, similar names and shared owners.")
    st.info("The companies, people and register entries checked here are FICTIONAL. A real firm always returns Not checked.")
    with st.form("screen_form"):
        who = st.text_input("Company name or ID", "Habagat Builders", max_chars=80); st.caption("Also try Kalasag Trading, Kalasag Infra or Tanglaw Civil Works (all FICTIONAL).")
        if st.form_submit_button("Check", type="primary"): call("screen", "POST", "/v1/integrity/screen", {"company": who})
    if d := result("screen"):
        d = d["data"]; box = {"DO_NOT_PURSUE": st.error, "REVIEW_REQUIRED": st.warning, "NO_FINDING": st.success}.get(d["recommendation"], st.info); box(f"**{md(d['company'])}**: {md(d['message'])}")
        if d["path"]:
            a, b = d["path"]; rec = d["record"]
            st.graphviz_chart(f'digraph{{rankdir=TB;bgcolor=transparent;node[shape=box,style="rounded,filled",fillcolor="#E1EDF9",color="#1F5FA8",fontcolor="#1E3A5F",fontname=Helvetica];edge[color="#5B7DA3",fontcolor="#5B7DA3",fontname=Helvetica,fontsize=11];p[label="{dot(a["from"])}"];x[label="{dot(a["to"])}"];y[label="{dot(b["to"])}\\nrecord {dot(rec["from"])} to {dot(rec["to"])}",fillcolor="#FBE3E1",color="#B3261E"];p->x[label=" owns {a["share_pct"]:g}%"];p->y[label=" owns {b["share_pct"]:g}%"]}}')
            for e in d["path"]: st.caption(md(f"{e['from']} is {e['relation']} {e['to']}, {e['share_pct']:g}%, {e['date']}, {e['source']}"))
        if d["citations"]: st.caption("Rules on sanctions and related entities: " + md(", ".join(d["citations"])))
    show_call("screen")
    official_lookup()


def official_lookup():
    st.divider(); st.markdown("**Is this owner an elected official?**"); st.markdown("Type an owner's first and last name to compare it with real, public election results. A surname alone is refused, because sharing one proves nothing.")
    with st.form("official_form"):
        name = st.text_input("Owner's first and last name", placeholder="For example Juan Dela Cruz", max_chars=120)
        if st.form_submit_button("Look up"):
            if name.strip(): call("official", "GET", "/v1/officials/search", params={"name": name})
            else: st.session_state.pop("official", None); st.info("Type a name first.")
    if d := result("official"):
        d = d["data"]; st.markdown(f"**{md(d['name'])}**: {md(d['message'])}")
        for x in d["matches"]: st.markdown(f"- {md(x['office'])}, {md(x['place'])}, elected {x['year_elected']}")
        if d["count"] > len(d["matches"]): st.caption(f"Showing {len(d['matches'])} of {d['count']}.")
        st.caption(md(d["note"]))
    call_once("metadata", "/v1/metadata")
    if info := result("metadata"): o = info["officials"]; st.caption(md(f"{o['covers']} Source: {o['attribution']}"))
    show_call("official")


def ask():
    st.subheader("Ask in plain words"); st.markdown("Type a question about a project, a company or the law. The answer lists its sources and the steps taken.")
    bot = st.radio("Who answers", ["Agent, with tools", "Regulations only"], horizontal=True, on_change=clear, args=("ask",)).startswith("Agent")
    s = st.selectbox("Start from a question", (["Screen the bidders for 25HG0006", "Which bidders share an owner?", "Which bidders are linked to officials?", "Is Habagat Builders on the register?", "What is the VAT rate on cement?"] if AGENCY else ["Should Sinag bid on 25HG0006? If not, what would fix it?", "Who could partner with me on 25HG0006?", "Compare 25HA0014 and 25HG0006", "What is the VAT rate on cement?"]) if bot else ["How large must my single largest completed contract be?", "Does a blacklisting reach other companies with the same owner?", "What is the VAT rate on cement?"], on_change=clear, args=("ask",))
    q = st.text_area("Your question", s, max_chars=400, on_change=clear, args=("ask",))   # outside a form, so an edit clears the old answer
    if st.button("Ask", type="primary") and q.strip():
        with st.spinner("Working"): call("ask", "POST", "/v1/agent/ask" if bot else "/v1/regulations/query", {"question": q})
    if d := result("ask"):
        MODES = {"llm": f"Written by {d['model']}.", "rules": "No language model wrote this.", "extractive": "The passage as it stands. No language model wrote this.", "refused": "Refused: not covered by the sources.", "guardrail": "Declined in code before any model ran."}
        st.markdown(md(d["answer"]).replace("\n-", "\n\n-")); st.caption(md(MODES[d["mode"]] + (" " + d["notice"] if d["notice"] else ""))); g = d["grounding"]; (st.success if g["ok"] else st.warning)(md(g["label"]))
        for i in g["issues"]: st.caption(f"Not verified: {md(i['text'])}, {md(i['why'])}.")
        if d.get("trace"): st.markdown("**Steps the agent took**")
        for c in d.get("trace", []): st.markdown(f"{c['step']}. **{md(c['tool'])}** {':green-badge[Done]' if c['status'] == 'ok' else ':orange-badge[No result]'}  \n   :gray[{md(json.dumps(c['input'], ensure_ascii=False))}]  \n   {md(c['summary'])}")
        for p in d.get("passages", []):
            with st.expander(f"{p['id']}: {p['title']}"): st.markdown(md(p["text"])); st.caption(f"{p['law']}, Section {p['section']}. {p['text_type'][0].upper() + p['text_type'][1:]}."); st.link_button("Read the law", p["url"])
    show_call("ask")
    with st.expander("How the agent works (LangGraph)"):
        st.caption("Both planners use the same tools, trace and source check. Without a Hugging Face token the rule-based planner runs.")
        if st.button("Load the graph"): call("graph", "GET", "/v1/agent/graph")
        if g := result("graph"):
            N = {"start": "Question", "end": "Answer", "guard": "Guard: no accusations", "plan": "Plan with the language model", "plan_rules": "Plan with fixed rules", "tools": "Run tools", "review": "Review: no accusations, rules respected", "check": "Check figures and sources"}
            st.graphviz_chart('digraph{bgcolor=transparent;node[shape=box,style="rounded,filled",fillcolor="#E1EDF9",color="#1F5FA8",fontcolor="#1E3A5F",fontname=Helvetica];edge[color="#5B7DA3",fontcolor="#5B7DA3",fontname=Helvetica,fontsize=11];' + "".join(f'"{dot(n)}"[label="{dot(N.get(n, n))}"];' for n in g["nodes"]) + "".join(f'"{dot(e["from"])}"->"{dot(e["to"])}"[label=" {dot(e["when"] or "")}"];' for e in g["edges"]) + "}"); st.markdown("Mermaid source"); st.code(g["mermaid"], language="text")
    show_call("graph")


def classify():
    st.subheader("Read the work type of any project title"); st.markdown("The experience rule depends on the kind of work. Paste a title and press Classify to see how the trained model reads it.")
    st.caption("Trained on official DPWH titles. It is weaker on everyday wording: in one informal check it got 19 of 24 short titles right and missed footbridges.")
    SAMPLES = {"Says roads and bridges, builds a drain (24HD0117)": "SIPAG-ACCESS ROADS AND/OR BRIDGES FROM THE NATIONAL ROAD/S LEADING TO MAJOR/ STRATEGIC PUBLIC BUILDINGS/ FACILITIES, CONSTRUCTION OF DRAINAGE OUTFALL AT BOGO-CURVA-MEDELLIN-DAANBANTAYAN-MAYA ROAD, BARANGAY AGUJO, DAANBANTAYAN, CEBU",
               "A plain road title": "CONCRETING OF BARANGAY ROAD, BRGY. LAHUG, CEBU CITY", "A bridge name on a river wall (24HC0089)": "SUSTAINABLE INFRASTRUCTURE PROJECT ALLEVIATING GAPS (SIPAG)- FLOOD MITIGATION STRUCTURES PROTECTING MAJOR/ STRATEGIC PUBLIC BUILDINGS/FACILITIES- CONSTRUCTION OF SAN FRANCISCO BRIDGE FLOOD CONTROL, UBAY, BOHOL"}
    pick = st.selectbox("Start from an example", SAMPLES)
    with st.form("classify_form"):
        text = st.text_area("Project title, or type your own", SAMPLES[pick], max_chars=2000, height=150)
        if st.form_submit_button("Classify", type="primary"): call("classify", "POST", "/v1/tenders/classify", {"text": text})
    if d := result("classify"):
        a, b = st.columns(2); a.metric("Our fine-tuned model", WORK[d["work_type"]]); a.caption(f"{d['confidence']:.0%} confident"); b.metric("Simple keyword rules", WORK[d["keyword_baseline"]]); b.caption("For comparison")
        if d["uncertain"]: st.warning(f"Below {d['threshold']:.0%} confidence, so the model does not commit. Best guess: {WORK[d['best_guess']]}.")
        for k, v in sorted(d["probabilities"].items(), key=lambda x: -x[1]): st.progress(v, f"{WORK[k]}: {v:.1%}")
    show_call("classify")


def find():
    st.subheader("Find archived contracts that fit your company"); st.markdown("Use this to see which kinds of projects suit you. Search by place, work type or cost.")
    with st.form("find_form"):
        q = st.text_input("Words in the title, office or ID", placeholder="For example San Remigio"); a, b = st.columns(2)
        kind = a.selectbox("Work type", [None, *WORK], format_func=lambda k: WORK.get(k, "All")); top = b.text_input("Highest cost in PHP", placeholder="For example 50,000,000")
        if st.form_submit_button("Search", type="primary"):
            try: call("find", "POST", "/v1/tenders/search", full({"query": q or None, "work_type": kind, "max_cost": number(top), "limit": 10}))
            except ValueError: st.session_state.pop("find", None); st.info("Write the cost as a number.")
    if d := result("find"):
        d = d["data"]; st.markdown(f"{d['total']:,} archived contracts, ranked for {md(d['ranked_for'])}. The match score is not a chance of winning.")
        for c in d["contracts"]:
            p = c["relevance"]["parts"]
            with st.container(border=True): st.markdown(f"**{md(c['description'])}**  \n{WORK[c['work_type']]}, {peso(c['cost_php'])}, match {c['relevance']['score']} of 100 (type {p['work_type']}, region {p['region']}, size {p['size']})  \n:gray[{md(c['contract_id'])}, {md(c['office'])}, started {md(c['effectivity_date'] or 'date not recorded')}. Awarded, archived.]")
    show_call("find")


def assess():
    st.subheader("Would your company qualify, and what would fix it?"); call_once("metadata", "/v1/metadata"); st.markdown("Pick a project, adjust the figures if needed, and press Assess.")
    partners = {"No partner": None, **{c["name"]: c["id"] for c in ((result("metadata") or {}).get("fictional_companies") or []) if c["id"] != "SYN-CO-01"}}
    own = st.radio("What to assess", ["An archived contract", "My own project title"], horizontal=True) == "My own project title"; cid = title = None
    if not own:
        DEMO = {"25HG0006: relevant, but out of reach": "25HG0006", "25HA0014: a good fit": "25HA0014", "25HF0005: close, needs review": "25HF0005", "24HD0117: a drain that says road": "24HD0117", "Another contract ID": None}; cid = DEMO[st.selectbox("Contract", DEMO)]
    with st.form("assess_form"):
        if own: title = st.text_area("Project title", "Concreting of a barangay road in Tagbilaran City", max_chars=2000); abc = st.text_input("Approved budget (ABC) in PHP", "12,000,000")
        else: cid = cid or st.text_input("Contract ID", "25HH0058", max_chars=20); abc = st.text_input("Approved budget (ABC) in PHP, if known", placeholder="Without it the awarded cost stands in")
        mate = st.selectbox("Joint-venture partner", partners)
        with st.expander("Figures of Sinag Roadworks (FICTIONAL)"):
            st.caption("Change any figure. Clear one to see how a missing document is treated.")
            F = {"road": ("Largest completed road contract", "32,000,000"), "drain": ("Largest completed drainage contract", "6,500,000"), "current_assets": ("Current assets", "14,000,000"), "current_liabilities": ("Current liabilities", "6,000,000"), "uncompleted_work": ("Unfinished work", "20,000,000")}
            vals = {k: st.text_input(f"{l} (PHP)", v) for k, (l, v) in F.items()}; pcab = st.date_input("PCAB contractor licence valid until", dt.date(2027, 6, 30)); disc = st.selectbox("Owners and relations disclosed", ["Yes", "No", "No answer"])
        if st.form_submit_button("Assess", type="primary"):
            try:
                n = {k: number(v) for k, v in vals.items()}; prof = {"largest_completed": full({"ROAD": n.pop("road"), "DRAINAGE": n.pop("drain")}), **n, "pcab_valid_until": pcab.isoformat() if pcab else None, "disclosures_filed": {"Yes": True, "No": False}.get(disc)}
                call("assess", "POST", "/v1/assessments/bid", full({"contract_id": cid, "description": title, "abc": number(abc), "company": "SYN-CO-01", "partner": partners[mate], "profile": prof}))
            except ValueError: st.session_state.pop("assess", None); st.info("Write amounts as numbers.")
    if d := result("assess"):
        d = d["data"]; box, word = VERDICT[d["recommendation"]]; box(f"**{word}**: {md(d['company'])}{' with ' + md(d['partner']) if d['partner'] else ''}"); st.markdown((f"{md(d['contract_id'])}: " if d["contract_id"] else "") + md(d["description"]))
        a, b = st.columns(2); a.metric("Budget used", peso(d["abc_used"])); b.metric("Break-even budget", peso(d["break_even_abc"]) if d["break_even_abc"] is not None else "Not known")
        st.caption(f"{WORK[d['work_type']['type']]}, read by the model with {d['work_type']['model_confidence']:.0%} confidence. Budget basis: {d['abc_basis']}. Break-even is the largest budget at which the experience and capacity rules still hold.")
        if d["what_would_change"]: st.markdown("**What would change this**\n\n" + "\n".join(f"- {md(x['action'])} :gray[{md(x['citations'][0])}]" for x in d["what_would_change"]))
        st.markdown("**Rules**")
        for r in d["rules"]: st.markdown(f"**{md(r['name'])}** {STATE[r['state']]}  \n{md(r['reason'])}  \n:gray[{md(', '.join(r['citations']))}]")
        for x in d["notes"]: st.caption(md(x))
    show_call("assess")


def firms():
    st.subheader("Find firms with matching experience"); st.markdown("Use this when you fall short on experience. Enter the contract and press List firms. Real award history only: not an endorsement; licence and standing not checked.")
    with st.form("partners_form"):
        cid2 = st.text_input("For archived contract", "25HG0006", max_chars=20)
        if st.form_submit_button("List firms"): call("partners", "GET", "/v1/partners", params={"contract_id": cid2, "limit": 5})
    if d := result("partners"):
        d = d["data"]
        if d["partners"]: st.markdown(f"{d['total']} firms completed a {WORK[d['work_type']].lower()} contract of {peso(d['needed_contract_value'])} or more in Region VII, on their own. Most recent first:")
        else: st.markdown("No firm in the Region VII file has a matching completed contract.")
        for f in d["partners"]: st.markdown(f"**{md(f['name'])}**  \n:gray[Contract {md(f['matching_contract'])}, {peso(f['matching_contract_cost'])}, started {md(f['started'] or 'date not recorded')}. Contractor ID in source {md(f['contractor_id_in_source'])}.]")
    show_call("partners")


def model():
    st.subheader("Can the model and the data be trusted?"); st.markdown("This page shows what was measured, on which contracts, and where it falls short.")
    for slot in ("metrics", "metadata"): call_once(slot, f"/v1/{slot}")
    m, info = result("metrics"), result("metadata")
    if m and info:
        c, names = m["classifier"], {**m["model_names"], "keyword_clean": "Keywords, headings cut", "tfidf_lr": "Word statistics", "frozen_minilm_lr": "MiniLM, as is", "finetuned_minilm": "MiniLM, fine-tuned"}; e, n = c["errors_all_slices"], c["scored_all_slices"]
        st.markdown("**Fine-tuning clearly beats keyword rules, and is close to word statistics**")
        st.markdown(f"Wrong answers on {n} contracts the models never saw: fine-tuned {e['finetuned_minilm']}, word statistics {e['tfidf_lr']}, MiniLM as downloaded {e['frozen_minilm_lr']}, keyword rules {e['keyword']}. The gap to word statistics could be chance (p = {c['paired_vs_finetuned_all_slices']['tfidf_lr']['p_value']:.2f}).")
        for s in c["slices"].values():
            st.markdown(f"**{md(s['title'])}**, {s['n']} contracts")
            st.dataframe(pd.DataFrame([{"Model": names[k], "Macro-F1": f"{v['macro_f1']:.3f}", "Wrong": v["errors"], "95% range": f"{v['macro_f1_ci95'][0]:.2f} to {v['macro_f1_ci95'][1]:.2f}" if v["errors"] else "no errors seen", "Accuracy": f"{v['accuracy']:.3f}"} for k, v in s["models"].items()]), hide_index=True)
        st.caption("Macro-F1 averages how well each work type is found, from 0 to 1, with every type counting equally." + ("" if c["unclear_items"]["model_abstained"] else f" The model says Uncertain below {c['abstain_threshold']:.0%} confidence, but it did not do so on any of the {c['unclear_items']['n']} test titles that were cut off before the project was named."))
        sv = c["served_int8"]; st.caption("The API serves a compressed copy (int8 ONNX) of the fine-tuned model. Measured separately: " + ", ".join(f"{t} {sv[k]['macro_f1']:.3f} ({sv[k]['errors']} wrong)" for k, t in (("random", "random"), ("hard", "hard"), ("rare", "rare"))) + ".")
        L = [WORK[x] for x in c["labels"]]; st.markdown("**Where the fine-tuned model goes wrong** (random and hard contracts; rows are labels, columns are answers)"); st.dataframe(pd.DataFrame(c["confusion"]["random_and_hard"]["finetuned_minilm"], index=L, columns=L))
        st.warning("**How far to trust the labels.** " + md(f"{c['label_source']} Agreement between two passes: Cohen's kappa {c['agreement']['cohens_kappa']:.1f}. {c['agreement']['caveat']}"))
        st.markdown("**Finding the right law** (right passage in the top three; questions outside the sources refused)"); r = {t: m["retrieval"]["sets"][k]["methods"] for k, t in (("retrieval_test", "Set 1"), ("retrieval_test2", "Set 2"), ("retrieval_test3", "Set 3"))}
        st.dataframe(pd.DataFrame([{"Method": t, **{f"{x} found": f"{v[k]['hit_at_3']} of {v[k]['answerable']}" for x, v in r.items()}, **{f"{x} refused": f"{v[k]['outside_refused']} of {v[k]['outside']}" for x, v in r.items()}} for k, t in {"bm25": "Words (BM25)", "dense": "Meaning (embeddings)", "hybrid": "Both, used here"}.items()]), hide_index=True)
        st.caption("Only set 3 is a clean test. It uses everyday wording and was written before the last tuning. Sets 1 and 2 were used for that tuning."); k = info["counts"]; st.markdown("**The data**"); a, b = st.columns(2); a.metric("Distinct contracts", f"{k['distinct_contracts']:,}"); b.metric("In Region VII, served here", f"{k['region_vii_contracts']:,}")
        st.caption(md(f"From {k['raw_rows']:,} rows. {info['source']['source']}, collected {info['source']['collected']} by {info['source']['collected_by']}. {info['source']['disclaimer']}"))
        o, r_ = info["officials"], len(info["regulations"]); st.markdown("**Data used**")
        st.table(pd.DataFrame([{"Data": f"**{a}** :{'green' if real else 'blue'}-badge[{'Real' if real else 'FICTIONAL'}]", "What it is": md(w)} for a, real, w in (
            ("DPWH contracts", True, f"{k['distinct_contracts']:,} awarded public works contracts, {k['region_vii_contracts']:,} served here. Collected by csiiiv/dpwh-infra-data-scraper. Educational and research use; no explicit open licence."),
            ("Labelled titles", True, "1,200 real contract titles for training, validation and test. The labels are Claude-annotated, not checked by a human."),
            ("Law passages", True, f"{r_} passages of RA 12009, its rules, RA 3019 and the Constitution. Public law text, copied from lawphil.net."),
            ("Elected officials", True, f"{o['rows']:,} winners of public elections. {o['covers']} {o['attribution']}"),
            ("Demo bidders", False, f"{len(info['fictional_companies'])} companies with their figures, owners, relatives in office and one blacklist record. Invented for this demo."))]).set_index("Data"))
        st.markdown("**Who does what**\n\n- The trained model reads the title and names the work type.\n- Plain rules decide eligibility, with a source for each.\n- A language model, when a token is set, plans the tool calls and explains.\n- A check in code compares every figure and source with the tool results.")
        st.markdown("**Limits**\n\n- The approved budget and losing bids are not in the data; the awarded cost stands in.\n- No official blacklist, licence or ownership registry is connected.\n- Selected passages of the law only; later amendments were not checked.\n- Links to officials: declared relations and exact names only. The list has no appointed officials or party-list members, and we found no open data on family relations.\n- Many of these contracts were bid under the older law, RA 9184.")
    show_call("metrics"); show_call("metadata")


st.title("BidScopeAI")
AGENCY = st.radio("Who are you?", ["Government agency", "Contractor"], horizontal=True, on_change=clear) == "Government agency"
st.markdown("Screen every bidder on a public works project before evaluation: who meets the legal rules, who needs a closer look, and who is linked to whom." if AGENCY else "Find the works you would qualify for, see what would fix a gap, and look for a partner.")
st.caption("Practice mode. Contracts are real, archived and already awarded (DPWH, Region VII). Companies, people and the blacklist register are FICTIONAL. Results support a decision; they do not make it.")
TABS = {"Screen bidders": screen_bidders, "Company check": company_check, "Ask": ask, "Classify": classify, "Model and data": model, "API": api_console} if AGENCY else {"Find": find, "Assess": assess, "Partners": firms, "Ask": ask, "API": api_console}
for tab, (name, draw) in zip(st.tabs(list(TABS)), TABS.items()):
    with tab: draw()
st.divider(); st.caption(f"API runs {WHERE}." + (f" Interactive documentation: {API}/docs" if WHERE == "remote" else " Run it on its own to get the interactive documentation at /docs; the README shows how."))
