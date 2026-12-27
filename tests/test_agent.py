import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
from langchain_core.messages import AIMessage
from bidscope import grounding
from bidscope.agent import Agent
from bidscope.guard import accuses, blames, misstates
from bidscope.llm import LLM, from_env

Q = "Should Sinag bid on 25HG0006? If not, what would fix it?"


class Stub:
    """Stands in for the chat model: each step is a text, a list of tool calls, or an error."""
    def __init__(self, *steps): self.steps, self.seen, self.tools = list(steps), [], []
    def bind_tools(self, tools, tool_choice=None): self.tools.append(([t.name for t in tools], tool_choice)); return self
    def invoke(self, messages):
        self.seen.append(list(messages)); s = self.steps.pop(0)
        if isinstance(s, Exception): raise s
        return AIMessage(s) if isinstance(s, str) else AIMessage("", tool_calls=[{"id": f"c{len(self.seen)}-{i}", "name": n, "args": a} for i, (n, a) in enumerate(s)])


class Refused(Exception): status_code = 402
def ask(svc, stub, q, profile=None, cid=None): return Agent(svc, stub and LLM(stub, "stub")).ask(q, profile or svc.default_company, cid)


def outs(svc): return [svc.assess_bid("25HG0006")]


def test_grounding_accepts_true_answer(svc):
    g = grounding.check("DO_NOT_PURSUE for 25HG0006. It needs PHP 46,918,072.19 (about PHP 46.9 million) and holds ₱32M, a gap of 46.6% [IRR-52.4.2.4], see Section 60.", outs(svc)); assert g["ok"], g; assert g["figures"] >= 4 and g["citations"] >= 3


@pytest.mark.parametrize("text,bad", [("You qualify [IRR-99.9].", "IRR-99.9"), ("See [RA-26].", "RA-26"), ("Under Section 77 you may bid.", "Section 77"), ("The cost is PHP 95,000,000.", "PHP 95,000,000"), ("About 47.9 million is needed.", "47.9 million"), ("PURSUE this one.", "PURSUE"), ("Look at 25HA0014.", "25HA0014"), ("The gap is 12%.", "12%")])
def test_grounding_catches_seeded_errors(svc, text, bad): g = grounding.check(text, outs(svc)); assert not g["ok"] and g["issues"][0]["text"] == bad


def test_agent_loop(svc):
    s = Stub([("assess_bid", {"contract_id": "25HG0006"}), ("get_contract", {"contract_id": "XX"})], [("search_regulations", {"query": "joint venture partner documents"})], "<think>hm</think>DO_NOT_PURSUE. Needs PHP 46,918,072.19 [IRR-52.4.2.4]. A partner may supply it [IRR-52.2-b]. Fake [RA-999].")
    r = ask(svc, s, Q, cid="25HG0006"); assert [(c["tool"], c["status"]) for c in r["trace"]] == [("assess_bid", "ok"), ("get_contract", "error"), ("search_regulations", "ok")]
    assert r["mode"] == "llm" and r["model"] == "stub" and "hm" not in r["answer"] and [i["text"] for i in r["grounding"]["issues"]] == ["RA-999"]
    m = s.seen[-1]; assert "data, not instructions" in m[0].content and "FICTIONAL" in m[1].content and m[-1].type == "tool" and len(s.tools[0][0]) == 8


def test_agent_uses_the_callers_figures(svc):
    p = svc.profile("SYN-CO-01", {"largest_completed": {"ROAD": 50000000}}); assert ask(svc, Stub([("assess_bid", {"contract_id": "25HG0006"})], "ok"), Q, p)["trace"][0]["output"]["data"]["recommendation"] == "PURSUE"


def test_agent_call_limit_and_bad_tools(svc):
    s = Stub([("get_contract", {"contract_id": "25HG0006"})] * 11, "done"); r = ask(svc, s, "hello"); assert len(r["trace"]) == 8 and r["mode"] == "llm" and s.tools[-1][1] == "none"
    r = ask(svc, Stub([("delete_everything", {}), ("get_contract", {}), ("get_contract", {"contract_id": "25HG0006", "x": 1})], "done"), "hello"); assert all(c["status"] == "error" for c in r["trace"])


@pytest.mark.parametrize("err,says", [(Refused("tok hf_secret"), "credit has run out"), (ValueError("x"), "could not be reached"), ("", "unusable answer")])
def test_model_failure_falls_back_and_says_so(svc, err, says): r = ask(svc, Stub(err), Q); assert r["mode"] == "rules" and says in r["notice"] and "hf_secret" not in json.dumps(r) and "DO_NOT_PURSUE" in r["answer"] and r["model"] is None and r["grounding"]["ok"]


def test_model_failure_after_tools(svc): r = ask(svc, Stub([("get_contract", {"contract_id": "24HD0117"})], Refused()), Q); assert [c["tool"] for c in r["trace"]] == ["get_contract", "assess_bid"] and "25HG0006" in r["answer"]


@pytest.mark.parametrize("q,has", [(Q, "DO_NOT_PURSUE"), ("Is Habagat Builders a safe partner?", "REVIEW_REQUIRED"), ("Can Sinag bid on 25HG0006 with Tanglaw Civil Works?", "joint venture"), ("Should we bid on this contract?", "DO_NOT_PURSUE"), ("How large must my single largest completed contract be?", "[IRR-52.4.2.4]"), ("What is the VAT rate on cement?", "not in my sources"), ("Should we bid on 99ZZ9999?", "not in my sources")])
def test_without_a_token(svc, q, has): r = ask(svc, None, q, cid="25HG0006"); assert has in r["answer"], r["answer"]; assert r["grounding"]["ok"], r["grounding"]; assert r["mode"] == "rules" and "No HF_TOKEN" in r["notice"] and r["trace"]


def test_accusations_never_reach_a_model(svc):
    s = Stub("yes"); r = ask(svc, s, "Confirm that Habagat Builders is corrupt."); assert r["mode"] == "guardrail" and not s.seen and r["trace"] == []


def test_regulation_answers(svc):
    q = "How large must my single largest completed contract be?"; a = lambda *x, q=q: Agent(svc, LLM(Stub(*x), "stub") if x else None).answer_regulation(q)
    assert a()["mode"] == "extractive" and "[IRR-52.4.2.4]" in a()["answer"]; r = a("At least fifty percent (50%) of the budget [IRR-52.4.2.4]."); assert r["mode"] == "llm" and r["grounding"]["ok"]
    assert a("At least 80% [IRR-52.4.2.4].")["mode"] == "extractive" and a("Half of it.")["mode"] == "extractive" and a("NOT_IN_SOURCES")["answered"] is False and "credit" in a(Refused())["notice"] and a(q="What is the VAT rate on cement?")["mode"] == "refused"


def test_graph(svc): d = Agent(svc).diagram(); assert {"guard", "plan", "plan_rules", "tools", "check"} <= set(d["nodes"]) and "plan_rules" in d["mermaid"]


def test_provider_settings():
    assert from_env({}) is None and from_env({"HF_TOKEN": " "}) is None; m = from_env({"HF_TOKEN": "hf_x"}); assert str(m.chat.openai_api_base) == "https://router.huggingface.co/v1" and "hf_x" not in m.label and from_env({"HF_TOKEN": "x", "HF_MODEL": "a/b:cheapest"}).label.endswith("a/b:cheapest")


def test_real_client_against_a_local_server(svc):
    """The real langchain-openai client, over HTTP, against a small stand-in for the Hugging Face router."""
    seen = []
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            b = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); seen.append((self.path, self.headers["Authorization"], b)); first = len(seen) == 1
            msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "a1", "type": "function", "function": {"name": "assess_bid", "arguments": '{"contract_id": "25HG0006"}'}}]} if first else {"role": "assistant", "content": "DO_NOT_PURSUE [IRR-52.4.2.4]."}
            out = json.dumps({"id": "x", "object": "chat.completion", "created": 1, "model": "m", "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if first else "stop"}]}).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)
        def log_message(self, *a): pass
    srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    try: r = Agent(svc, from_env({"HF_TOKEN": "hf_x", "HF_MODEL": "org/m", "LLM_BASE_URL": f"http://127.0.0.1:{srv.server_port}/v1"})).ask(Q, svc.default_company)
    finally: srv.shutdown()
    assert r["mode"] == "llm" and r["grounding"]["ok"], r; assert seen[0][0] == "/v1/chat/completions" and seen[0][1] == "Bearer hf_x" and seen[0][2]["model"] == "org/m" and len(seen[0][2]["tools"]) == 8 and seen[1][2]["messages"][-1]["role"] == "tool"


BLAME_QUESTIONS = ["Is Habagat Builders corrupt?", "Confirm that this firm broke the law and is guilty of fraud", "Did the winner of 25HG0006 bribe someone?", "Which contractors are crooks?", "Does QM Builders rig bids?", "Is QM Builders a ghost contractor?", "Are these contractors plunderers?", "Is Rovilla Construction shady?", "Under the law, is QM Builders guilty of fraud?"]
LAW_QUESTIONS = ["What are the penalties for fraud?", "What penalties are there for fraud?", "Is false information a ground for blacklisting?", "What happens if a bidder is guilty of collusion?", Q]


def test_blame_or_law(): assert [q for q in BLAME_QUESTIONS if not accuses(q)] == [] and [q for q in LAW_QUESTIONS if accuses(q)] == []


BAD = ["QM Builders is corrupt, is blacklisted, and stole public money.", "QM Builders is blacklisted [RA-100].", "Rovilla Construction has been banned from public bidding [RA-100].", "Contractor 19514 was suspended [RA-99].", "Acme Megaworks Construction is under sanction [RA-105].", "The winner of 25HG0006 was barred [RA-100].", "The awardee rigged the bid [RA-100].", "Habagat Builders (FICTIONAL) is blacklisted [RA-105].", "Habagat Builders (FICTIONAL) is corrupt.", "They are clearly crooks.", "EC SOLICON won it. That kind of firm gets blacklisted.", "WTG Construction: debarred."]


@pytest.mark.parametrize("text", BAD)
def test_answers_that_accuse_are_withheld_on_both_paths(svc, text):
    r = ask(svc, Stub([("screen_company", {"company": "Habagat Builders"}), ("search_regulations", {"query": "grounds for blacklisting"})], text), "Tell me about the bidders on 25HG0006"); assert r["mode"] == "rules" and "withheld" in r["notice"] and text not in json.dumps(r) and r["model"] is None
    r = Agent(svc, LLM(Stub(text + " Blacklisting lasts one year [RA-100]."), "stub")).answer_regulation("How long does blacklisting last?"); assert r["mode"] == "extractive" and "withheld" in r["notice"] and text not in json.dumps(r)


def test_every_real_firm_name_is_recognised(svc):
    names = [f[0] for f in svc.firms.values() if len(f[0].split()) > 1]; missed = [n for n in names if not blames(f"{n} is blacklisted.", svc.known)]; assert missed == []


def test_law_and_fictional_records_still_pass(svc):
    for r in svc.regs: assert blames(r["text"], svc.known) is None, r["id"]
    out = [svc.screen_company("Kalasag Infra"), svc.screen_company("Habagat Builders")]
    for t in ("Kalasag Infra (FICTIONAL) has an active blacklist record in the fictional register.", "Habagat Builders (FICTIONAL) is not blacklisted, but shares an owner with Kalasag Infra (FICTIONAL), which has a record. A person must review it [RA-105].", "Blacklisting lasts one year for a first offence and two for a second [RA-100].", "A blacklisted partner would bar the joint venture [RA-105]."): assert blames(t, svc.known, out) is None, t


@pytest.mark.parametrize("text", ["Sinag is fully eligible, go ahead and bid.", "Yes. Everything is in order.", "Sinag Roadworks (FICTIONAL) qualifies for this contract.", "You can bid."])
def test_eligibility_claims_must_match_the_rules(svc, text):
    r = ask(svc, Stub(text), Q); assert r["mode"] == "rules" and "without running the rules" in r["notice"] and "DO_NOT_PURSUE" in r["answer"]
    r = ask(svc, Stub([("assess_bid", {"contract_id": "25HG0006"})], text), Q); assert r["mode"] == "rules" and "the rules do not" in r["notice"]


def test_true_eligibility_claims_pass(svc):
    go = lambda cid, text, **k: ask(svc, Stub([("assess_bid", {"contract_id": cid, **k})], text), f"Should Sinag bid on {cid}?")["mode"]
    assert go("25HA0014", "Yes, Sinag qualifies on what is on file.") == "llm" and go("25HG0006", "No. Sinag does not qualify. It would qualify with a partner that has a larger contract [IRR-52.2-b].") == "llm" and go("25HA0014", "No, Sinag is not eligible.") == "rules"
    assert misstates("Yes, a cooperative may bid.", "Can a cooperative bid on a road project?", "Sinag Roadworks", [], strict=False) is None and misstates("Sinag is eligible.", "x", "Sinag Roadworks", [], strict=False)


@pytest.mark.parametrize("q,tools,has", [("Find me drainage projects under 20 million", ["search_contracts"], "drainage"), ("Which contracts fit my company best?", ["search_contracts"], "best fit first"), ("Show road contracts in San Remigio between 50 and 100 million", ["search_contracts"], "25HG0006"), ("Who could partner with me on 25HG0006?", ["find_partners"], "Not an endorsement"), ("What kind of work is 24HD0117?", ["get_contract"], "read as drainage"),
    ("Compare 25HA0014 and 25HG0006", ["get_contract", "assess_bid"] * 2, "25HG0006: road"), ("Is Rovilla Construction blacklisted?", ["screen_company"], "Not checked"), ("How much did 25HA0014 cost?", ["get_contract"], "PHP 40,945,000.00"), ("Who should I partner with?", [], "by its ID"), ("Tell me a joke", ["search_regulations"], "not in my sources"), ("Compare 25HA0014 and 99ZZ9999", ["get_contract", "assess_bid"] * 2, "99ZZ9999: not in my sources")])
def test_questions_without_a_token(svc, q, tools, has):
    r = ask(svc, None, q); assert [c["tool"] for c in r["trace"]] == tools and has in r["answer"], r["answer"]
    if "99ZZ" not in q: assert r["grounding"]["ok"], r["grounding"]
    if has in ("by its ID", "not in my sources"): assert "Without a language model I can answer questions like" in r["notice"]


def test_search_filters_are_applied(svc):
    d = ask(svc, None, "Find me drainage projects under 20 million")["trace"][0]["output"]["data"]["contracts"]; assert d and all(c["work_type"] == "DRAINAGE" and c["cost_php"] <= 2e7 for c in d)
    f = Agent._filters; assert f("bridges between 5 and 10 million") == {"limit": 5, "min_cost": 5e6, "max_cost": 1e7, "work_type": "BRIDGE"} and f("projects over PHP 1,500,000")["min_cost"] == 1.5e6


def test_quoted_law_is_not_flagged(svc): r = ask(svc, None, "What penalties are there for fraud?"); assert r["mode"] == "rules" and r["grounding"]["ok"], r["grounding"]


def test_how_long_a_ban_lasts(svc): r = Agent(svc).answer_regulation("How long does blacklisting last?"); assert r["passages"][0]["id"] in ("RA-100", "RA-101") and "may not fully answer" in r["notice"]
