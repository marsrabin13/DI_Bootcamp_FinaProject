"""Grounding check, in code, after every answer: each source, section, contract, amount and percentage must come from a tool result of this run."""
import json
import re

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_UNIT = {"m": 1e6, "million": 1e6, "mn": 1e6, "b": 1e9, "billion": 1e9, "bn": 1e9, "k": 1e3, "thousand": 1e3}
_MONEY = re.compile(r"(?:(?:PHP|Php|PhP|₱)\s?(\d[\d,]*(?:\.\d+)?)(?:\s?(million|billion|thousand|mn|bn|[MBKmbk])\b)?)|(?:\b(\d[\d,]*(?:\.\d+)?)\s?(million|billion|M|B)\b)|(?:\b(\d{1,3}(?:,\d{3})+(?:\.\d+)?)\b)")


def _collect(v, nums, pcts, key=""):
    if isinstance(v, bool) or v is None: return
    if isinstance(v, (int, float)): pcts.append(v * 100) if "confidence" in key else (pcts if "pct" in key else nums).append(abs(float(v)))
    elif isinstance(v, str):
        t = _DATE.sub(" ", v)
        for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)(\s?%)?", t):
            n = float(m[1].replace(",", "")); (pcts if m[2] else nums).append(n)
    elif isinstance(v, dict):
        for k, x in v.items(): _collect(x, nums, pcts, str(k))
    elif isinstance(v, (list, tuple)):
        for x in v: _collect(x, nums, pcts, key)


def check(text, outputs):
    nums, pcts, issues, figures, citations = [], [], [], 0, 0
    for o in outputs: _collect(o, nums, pcts)
    blob = json.dumps(outputs, ensure_ascii=False); src = [s for o in outputs for s in o.get("sources", [])]
    ids, sections = {s["id"] for s in src}, {s["section"].lower() for s in src if s.get("section")}
    for t in (p["text"] for o in outputs for p in o.get("data", {}).get("passages", [])):   # sections quoted inside a returned passage
        for m in re.finditer(r"Sections?\s+((?:\d[\d.]*(?:\([a-z]+\))?(?:\s*,\s*|\s+and\s+|\s*,\s*and\s+)?)+)", t): sections.update(x.rstrip(".").lower() for x in re.findall(r"\d[\d.]*(?:\([a-z]+\))?", m[1]))
    flag = lambda m, why: issues.append({"text": m[0], "start": m.start(), "why": why})
    for m in re.finditer(r"\b(?:CONST-[IVXL]+-\d+|(?:RA\d*|IRR)-\d+(?:\.\d+)*(?:-[a-z]+)?)\b", text):
        citations += 1
        if m[0] not in ids: flag(m, "this source was not returned by any tool in this run")
    for m in re.finditer(r"(?:\b(?:Section|Sections|Sec\.|Secs\.)|§)\s*(\d+(?:\.\d+)*(?:\([a-z]+\))?)", text, re.I):
        citations += 1; s = m[1].lower()
        if not any(x == s or x.startswith((s + ".", s + "(")) for x in sections): flag(m, "this section was not returned by any tool in this run")
    for m in re.finditer(r"\b\d{2}[A-Z]{1,2}\d{4}\b", text):
        citations += 1
        if f'"{m[0]}"' not in blob: flag(m, "this contract was not returned by any tool in this run")
    for m in _MONEY.finditer(text):
        raw = m[1] or m[3] or m[5]; unit = _UNIT.get((m[2] or m[4] or "").lower(), 1); raw = raw.rstrip(","); dec = len(raw.split(".")[1]) if "." in raw else 0; v = float(raw.replace(",", "")) * unit; figures += 1
        tol = (0.006 if dec else 0.5) if unit == 1 else 0.5 * unit / 10 ** dec + 0.01
        if not any(abs(n - v) <= tol for n in nums): flag(m, "this amount is not in any tool result")
    for m in re.finditer(r"\b(\d+(?:\.\d+)?)\s?(?:%|percent\b|per cent\b)", text):
        figures += 1; dec = len(m[1].split(".")[1]) if "." in m[1] else 0; v = float(m[1])
        if not any(abs(n - v) <= 0.5 / 10 ** dec + 1e-9 for n in pcts): flag(m, "this percentage is not in any tool result")
    recs = set(re.findall(r'"recommendation": "([A-Z_]+)"', blob))
    for m in re.finditer(r"\b(DO[_ ]NOT[_ ]PURSUE|REVIEW[_ ]REQUIRED|(?<!NOT_)(?<!NOT )PURSUE)\b", text):
        if m[1].replace(" ", "_") not in recs: flag(m, "no tool gave this recommendation")
    issues.sort(key=lambda x: x["start"]); n = len(issues); s = lambda k, w: f"{k} {w}" + ("" if k == 1 else "s")
    label = f"{s(n, 'item')} not verified" if n else f"Checked: {s(figures, 'figure')}, {s(citations, 'citation')}" if figures + citations else "Nothing to check: no figures or citations"
    return {"ok": not n, "figures": figures, "citations": citations, "issues": issues, "label": label}
