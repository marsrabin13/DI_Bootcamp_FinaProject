"""Links to elected officials: a name lookup in real, public election results, and the wording of the related flags.

A shared name never proves identity, a surname alone is never matched, and no family tie is ever inferred. These flags ask for a human check.
"""
import csv
import gzip
import json
import re
import unicodedata

NOTE = "A shared name does not prove identity, and being on this list says nothing about a person's conduct."
SUFFIXES = {"JR", "SR", "II", "III", "IV"}
TITLES = {"ATTY", "DR", "DOC", "ENGR", "HON", "GEN", "COL", "CAPT", "MR", "MRS", "MS", "REV", "PASTOR", "DATU", "BAI", "HADJI", "SULTAN", "MAYOR", "GOV", "GOVERNOR", "SEN", "SENATOR", "CONG", "REP"}
_TOP = re.compile(r"^(the )?(vice[- ]?president|president)( of the (republic of the )?philippines)?$|^senate president$|^president of the senate$|^speaker( of the house.*)?$|^house speaker$", re.I)
_CONGRESS = re.compile(r"\bsenat|\bcongress|\bhouse of representatives\b|\brepresentative\b|\bspeaker\b", re.I)
# Civil degrees, counting blood relatives and in-laws alike. A cousin is the fourth degree.
DEGREE = {"spouse": 0, "wife": 0, "husband": 0, "parent": 1, "mother": 1, "father": 1, "child": 1, "son": 1, "daughter": 1, "sibling": 2, "brother": 2, "sister": 2, "grandparent": 2, "grandmother": 2, "grandfather": 2, "grandchild": 2, "grandson": 2, "granddaughter": 2,
          "uncle": 3, "aunt": 3, "nephew": 3, "niece": 3, "great grandparent": 3, "great grandchild": 3, "parent in law": 1, "mother in law": 1, "father in law": 1, "child in law": 1, "son in law": 1, "daughter in law": 1, "sibling in law": 2, "brother in law": 2, "sister in law": 2, "cousin": 4, "first cousin": 4}


def is_top(office): return bool(_TOP.match(" ".join(office.split())))
def is_congress(office): return bool(_CONGRESS.search(office)) or bool(re.match(r"^senate president|^president of the senate", office, re.I))
def degree(relationship): return DEGREE.get(" ".join(re.sub(r"[^a-z]+", " ", relationship.lower()).split()))


def tokens(s):
    s = unicodedata.normalize("NFKD", str(s or "")); s = "".join(c for c in s if not unicodedata.combining(c)).upper().replace("'", "").replace("’", "")
    return re.sub(r"[^A-Z0-9]+", " ", s).split()


class NeedFullName(Exception):
    """The name cannot be looked up: a first and a last name are required."""


class Officials:
    def __init__(self, folder):
        self.meta = json.loads((folder / "officials_meta.json").read_text(encoding="utf-8")); self.by_last, self.surnames = {}, set()
        with gzip.open(folder / "officials.csv.gz", "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                first, last = tuple(tokens(r["first"])), tuple(tokens(r["last"])); self.surnames.add(" ".join(last))
                if first and last: self.by_last.setdefault(last[-1], []).append((first, last, tuple(tokens(r["middle"])), {x for x in tokens(r["suffix_title"]) if x in SUFFIXES}, r))

    def find(self, name):
        """People whose first and last name both equal those in `name` ('First Middle Last' or 'Last, First Middle'). Conflicting middle names or suffixes rule a person out."""
        head, _, tail = str(name).partition(","); parts = [tokens(tail), tokens(head)] if tokens(tail) and not set(tokens(tail)) <= SUFFIXES else [tokens(head) + tokens(tail)]
        suffix = {t for p in parts for t in p if t in SUFFIXES}; clean = [[t for t in p if t not in SUFFIXES] for p in parts]
        while clean[0] and clean[0][0] in TITLES: clean[0].pop(0)
        comma, words = len(clean) == 2, sum(clean, [])
        if len(words) < 2 or comma and not all(clean) or not comma and " ".join(words) in self.surnames and not self._match(words, None, suffix) : raise NeedFullName("Give a first and a last name. A surname alone is never matched.")
        return self._match(words, clean[1] if comma else None, suffix)

    def _match(self, words, last_given, suffix):
        out = []
        for first, last, middle, sfx, r in self.by_last.get(words[-1], []):
            n, m = len(first), len(last)
            if n + m > len(words) or tuple(words[:n]) != first or tuple(words[-m:]) != last or last_given is not None and tuple(last_given) != last: continue
            if suffix and sfx and suffix != sfx: continue
            mid = words[n:-m]
            if mid and middle and not self._same_middle(mid, middle): continue
            out.append({"name": " ".join(x for x in (r["first"], r["middle"], r["last"], " ".join(sorted(sfx))) if x), "office": r["office"], "place": r["place"], "year_elected": int(r["year_elected"])})
        return out

    @staticmethod
    def _same_middle(a, b):
        """Equal, or one is the initial of the other. The list has one middle name; the entered name may also carry a second given name before it."""
        for x in (list(a), list(a[-len(b):])):
            if x == list(b) or len(x) == 1 and len(x[0]) == 1 and b[0].startswith(x[0]) or len(b) == 1 and len(b[0]) == 1 and x[0].startswith(b[0]): return True
        return False
