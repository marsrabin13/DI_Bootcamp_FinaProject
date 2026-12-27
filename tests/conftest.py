import sys
from pathlib import Path
import pytest
R = Path(__file__).resolve().parent.parent; sys.path[:0] = [str(R / "src")]
from bidscope.config import Settings
from bidscope.services import BidScope


def settings(**k):
    s = Settings(); s.as_of, s.api_key, s.cors = "2026-12-27", "", ""
    for a, b in k.items(): setattr(s, a, b)
    return s


@pytest.fixture(scope="session")
def svc(): return BidScope(settings())
