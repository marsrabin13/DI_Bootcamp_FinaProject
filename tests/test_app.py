"""Runs the real Streamlit script, with the API inside it, and presses the main button on every tab of both flows."""
from pathlib import Path
import pytest
pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest


def press(at, *names):
    for name in names:
        next(b for b in at.button if b.label == name).click(); at.run(); assert not at.exception, name


def words(at): return " ".join(str(x.value) for g in (at.markdown, at.error, at.warning, at.success, at.caption, at.info) for x in g)


def test_both_flows(monkeypatch):
    for k in ("API_URL", "HF_TOKEN", "BIDSCOPE_API_KEY"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("BIDSCOPE_AS_OF", "2026-12-27"); at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app/streamlit_app.py"), default_timeout=90).run(); assert not at.exception
    assert at.radio[0].value == "Government agency" and at.tabs[0].label == "Screen bidders"; press(at, "Screen bidders", "Check", "Ask", "Classify", "Send", "Load the graph"); s = at.session_state
    assert all(s[k]["status"] == 200 for k in ("bidders", "screen", "ask", "classify", "console", "graph", "metrics", "metadata")); text = words(at); assert [m.value for m in at.metric][:3] == ["2", "6", "3"] and "Person E" in text and "BAC" in text and "No human or expert" in text and "does not mean the company is blacklisted" in text
    at.radio[0].set_value("Contractor").run(); assert not at.exception and at.tabs[0].label == "Find"; press(at, "Search", "Assess", "List firms", "Ask", "Send"); s = at.session_state; assert all(s[k]["status"] == 200 for k in ("find", "assess", "partners", "ask", "console")); text = words(at); assert "Do not pursue" in text and "Sinag Roadworks (FICTIONAL)" in text


def test_old_answers_are_cleared(monkeypatch):
    for k in ("API_URL", "HF_TOKEN", "BIDSCOPE_API_KEY"): monkeypatch.delenv(k, raising=False)
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app/streamlit_app.py"), default_timeout=90).run(); ask = lambda: (press(at, "Ask"), "ask" in at.session_state)[1]; pick = lambda label: next(w for w in at.selectbox if w.label == label)
    assert ask(); pick("Start from a question").select_index(1).run(); assert "ask" not in at.session_state and not at.exception
    assert ask(); next(w for w in at.text_area if w.label == "Your question").set_value("How long does blacklisting last?").run(); assert "ask" not in at.session_state
    assert ask() and at.session_state["ask"]["body"]["question"] == "How long does blacklisting last?"; press(at, "Screen bidders"); at.radio[0].set_value("Contractor").run(); assert "ask" not in at.session_state and "bidders" not in at.session_state and "metadata" in at.session_state and not at.exception
