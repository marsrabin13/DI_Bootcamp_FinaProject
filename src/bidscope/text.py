"""Small text and number helpers."""
import re
from decimal import ROUND_HALF_UP, Decimal

LABELS = ["ROAD", "BRIDGE", "DRAINAGE", "FLOOD_CONTROL", "BUILDING", "OTHER"]
LABEL_TEXT = {"ROAD": "Road", "BRIDGE": "Bridge", "DRAINAGE": "Drainage", "FLOOD_CONTROL": "Flood control", "BUILDING": "Building", "OTHER": "Other works", "UNCERTAIN": "Uncertain"}
_PROGRAMME = re.compile(r"ORGANI[SZ]ATIONAL OUTCOME\s*\d*|\bOO\s*-?\d+|CONVERGENCE AND SPECIAL SUPPORT PROGRAM|SUSTAINABLE INFRASTRUCTURE PROJECTS? ALLEVIATING GAPS|\bSIPAG\b|BASIC INFRASTRUCTURE PROGRAM|\(BIP\)"
    r"|FLOOD MITIGATION STRUCTURES AND DRAINAGE SYSTEMS?|(?:LEADING|CONNECTING)\s+TO\s+(?:MAJOR\s*/\s*STRATEGIC\s+)?PUBLIC\s+BUILDINGS\s*/\s*FACILITIES|FLOOD MITIGATION STRUCTURES PROTECTING [A-Z/ ]*FACILITIES|TO SUPPORT SOCIAL SERVICES"
    r"|ASSET PRESERVATION PROGRAM|NETWORK DEVELOPMENT PROGRAM|BRIDGE PROGRAM|FLOOD MANAGEMENT PROGRAM")


def money(x):
    """Round to centavos, halves up."""
    return float(Decimal(str(x)).quantize(Decimal("0.01"), ROUND_HALF_UP))


def peso(x):
    return "not recorded" if x is None else f"PHP {x:,.2f}"


def norm(s):
    return re.sub(r"[^A-Z0-9]+", " ", str(s or "").upper()).strip()


def squash(s):
    return " ".join(str(s or "").split())


def split_title(text):
    """Split a DPWH title into its programme heading and the specific project."""
    text = text or ""; end = max((m.end() for m in _PROGRAMME.finditer(text.upper())), default=0)
    rest = re.sub(r"^[\s\-:;,.)]+", "", text[end:])
    return (text[:len(text) - len(rest)], rest) if end and len(rest) > 8 else ("", text)
