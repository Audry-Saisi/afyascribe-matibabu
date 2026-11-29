"""
Local knowledge base for the AI Assistant.

Sources (all on this computer):
  * every .md / .txt file in backend/knowledge_base/   (shared by all users)
  * documents a user uploads in the AI Assistant page (private to that user)

Search uses BM25 keyword ranking - pure Python, no internet, no extra installs.
"""
import math
import re
from collections import Counter

from . import config

_WORD = re.compile(r"[a-zA-ZÀ-ɏ0-9]+")
_STOP = set("""a an the and or of to in on for with is are was were be by at as it this that from
your you we they he she not no yes do does can will what which who how when where why
na ya wa kwa ni la za cha vya katika""".split())


def _tokens(text: str):
    return [w for w in (t.lower() for t in _WORD.findall(text or "")) if w not in _STOP and len(w) > 1]


def _chunks(title: str, text: str, size: int = 900):
    """Split a document into ~900-character passages along paragraph lines."""
    paras, buf = [], ""
    for p in re.split(r"\n\s*\n", text):
        if len(buf) + len(p) > size and buf:
            paras.append(buf)
            buf = ""
        buf += p.strip() + "\n\n"
    if buf.strip():
        paras.append(buf)
    return [{"title": title, "text": c.strip()} for c in paras]


def load_documents(conn, user_id: int):
    docs = []
    if config.KNOWLEDGE_DIR.exists():
        for path in sorted(config.KNOWLEDGE_DIR.glob("**/*")):
            if path.suffix.lower() in (".md", ".txt") and path.is_file():
                docs.append({"title": path.stem.replace("_", " "), "content": path.read_text(encoding="utf-8", errors="ignore"),
                             "source": "shared"})
    for row in conn.execute("SELECT title, content FROM kb_docs WHERE user_id = ?", (user_id,)).fetchall():
        docs.append({"title": row["title"], "content": row["content"], "source": "mine"})
    return docs


def search(conn, user_id: int, query: str, k: int = 5):
    passages = []
    for d in load_documents(conn, user_id):
        passages.extend(_chunks(d["title"], d["content"]))
    if not passages:
        return []
    q = _tokens(query)
    toks = [_tokens(p["title"] + " " + p["text"]) for p in passages]
    n = len(passages)
    avgdl = sum(len(t) for t in toks) / n or 1
    df = Counter(w for t in toks for w in set(t))
    k1, b = 1.5, 0.75
    scored = []
    for p, t in zip(passages, toks):
        tf = Counter(t)
        score = 0.0
        for w in q:
            if w in tf:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                score += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(t) / avgdl))
        if score > 0:
            scored.append((score, p))
    scored.sort(key=lambda x: -x[0])
    return [dict(p, score=round(s, 2)) for s, p in scored[:k]]
