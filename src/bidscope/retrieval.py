"""Regulation search. Keywords (BM25 with a short synonym list) and meaning (MiniLM embeddings), fused by rank."""
import math
import re
from collections import Counter
import numpy as np

STOP = set("a an and any are as at be been being but by can could do does did for from had has have how i if in into is it its me my of on or our shall should so such than that the their them then there these they this those to under up was we were what when where which who whom will with would you your about tell explain say says mean means please must may need needed many much long".split())
SYN = {k: v.split() for k, v in {"slcc": "single largest completed contract similar", "nfcc": "net financial contracting capacity", "abc": "approved budget contract", "jv": "joint venture", "pcab": "license contractor",
    "blacklisted": "blacklist", "banned": "blacklist", "barred": "blacklist", "experience": "completed similar", "partner": "joint venture", "owner": "beneficial ownership", "owners": "beneficial ownership",
    "relative": "related consanguinity", "relatives": "related consanguinity", "cousin": "related consanguinity", "subcontractor": "subcontract", "company": "entity person bidder", "companies": "entity person bidder", "firm": "entity person bidder",
    "prove": "proof supported", "accepted": "acceptance", "send": "submitted", "join": "participate", "late": "after deadline", "ceiling": "upper limit", "maximum": "upper limit", "exceed": "ceiling", "budget": "abc",
    "foreign": "foreign treaty", "platinum": "philgep", "guarantee": "security", "question": "clarification", "questions": "clarification"}.items()}
MIN_COVERAGE, MIN_COSINE = 0.35, 0.46  # chosen on eval/retrieval_dev.json only


EVERYDAY = [(re.compile(p, re.I), r) for p, r in ((r"\bhow (long|many years)\b", "duration period years"), (r"\b(bid|work|join) together\b|\bteam(ing)? up\b", "joint venture partner"), (r"\b(behind schedule|delay(s|ed)?)\b", "slippage"), (r"\b(forever|for life|for good|permanent(ly)?)\b", "perpetual disqualification"),
    (r"\b(lie[sd]?|lying|fake[ds]?|untrue)\b", "false misrepresentation"), (r"\b(papers?|paperwork)\b", "documents"), (r"\bmeeting\b", "conference"), (r"\b(lasts?|lasting)\b", "duration period"))]


def everyday(q):
    """Add the law's words for common everyday phrases. The question itself is kept."""
    return " ".join([q] + [r for p, r in EVERYDAY if p.search(q)])


def stem(w):
    w = re.sub(r"(ications|ication)$", "icat", w)
    m = re.search(r"(ing|ings|ed|es|s)$", w)
    if m and m.start() >= 3: w = w[:m.start()]
    return re.sub(r"e$", "", re.sub(r"(.)\1$", r"\1", w))


def words(s):
    return re.findall(r"[a-z0-9%]+(?:\.[0-9]+)*", str(s).lower().replace("licence", "license"))


def unit(v): return v / np.linalg.norm(v)


class Retriever:
    def __init__(self, chunks, encoder=None, vectors=None):
        self.chunks, self.encoder, self.docs = chunks, encoder, []
        for c in chunks:
            tf = Counter()
            for text, w in ((c["text"], 1), (c["title"], 3), (" ".join(c["topics"]), 2), (c["section"], 2), (c.get("aliases", ""), 1)):
                for x in words(text):
                    if x not in STOP: tf[stem(x)] += w
            self.docs.append((tf, sum(tf.values())))
        self.df = Counter(k for tf, _ in self.docs for k in tf); self.avg = sum(n for _, n in self.docs) / len(self.docs)
        self.vec = vectors if vectors is not None else np.stack([unit(encoder(c["title"] + ". " + c["text"])[0] + (encoder(c["title"] + ": " + c["aliases"])[0] if c.get("aliases") else 0)) for c in chunks]) if encoder else None

    def idf(self, k):
        n = self.df.get(k, 0); return math.log(1 + (len(self.docs) - n + 0.5) / (n + 0.5))

    def bm25(self, query):
        query = everyday(query); raw = list(dict.fromkeys(w for w in words(query) if w not in STOP)); terms = {stem(w): 1.0 for w in raw}
        for w in raw:
            for s in SYN.get(w, []): terms.setdefault(stem(s), 0.5)
        total, out = sum(self.idf(stem(w)) for w in raw), []
        for i, (tf, n) in enumerate(self.docs):
            s = sum(w * self.idf(t) * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * n / self.avg)) for t, w in terms.items() if tf.get(t))
            have = sum(self.idf(stem(w)) * (1 if tf.get(stem(w)) else 0.8 if any(tf.get(stem(x)) for x in SYN.get(w, [])) else 0) for w in raw)
            if s > 0: out.append((i, s, have / total if total else 0.0))
        return sorted(out, key=lambda x: -x[1])

    def dense(self, query):
        s = self.vec @ self.encoder(query)[0]; return [(int(i), float(s[i])) for i in np.argsort(-s)]

    def search(self, query, limit=3, method="hybrid"):
        b = self.bm25(query) if method != "dense" else []; d = self.dense(query) if method != "bm25" and self.vec is not None else []
        coverage, cosine = max((x[2] for x in b[:3]), default=0.0), d[0][1] if d else 0.0
        if method == "bm25": ok, order = coverage >= MIN_COVERAGE, [x[0] for x in b]
        elif method == "dense": ok, order = cosine >= MIN_COSINE, [x[0] for x in d]
        else:
            ok, score = coverage >= MIN_COVERAGE or cosine >= MIN_COSINE, Counter()
            for ranked in ([x[0] for x in b[:10]], [x[0] for x in d[:10]]):
                for r, i in enumerate(ranked): score[i] += 1 / (10 + r)
            order = [i for i, _ in score.most_common()]
        return {"answerable": bool(ok), "coverage": round(coverage, 3), "cosine": round(cosine, 3), "passages": [self.chunks[i] for i in order[:limit]] if ok else [], "ranked": [self.chunks[i]["id"] for i in order[:limit]]}
