"""Pool candidate passages for the recall gold set. Runs inside the api container, read-only.

    docker exec -i api sh -c 'cat > /tmp/recall_pool.py' < pool.py
    docker exec -i -e PGOPTIONS='-c default_transaction_read_only=on' api \
        python /tmp/recall_pool.py /tmp/recall_out.json < paragraphs.json

paragraphs.json: [{"qid": "q01", "text": "...", "source_id": "<message uuid or null>", "split": "dev|heldout"}]
Embeds through OpenAI directly, so nothing is written to embedding_cache or the usage table.
"""
import json
import re
import sys
import time

import numpy as np
from sqlalchemy import text

from apps.hybrid_search import hybrid_search
from apps.note_visibility import visible_as_note_sql
from infrastructure.external_apis.openai_gateway import get_openai
from models import SessionLocal

MODEL = "text-embedding-3-small"
TOP = 10
DEPTH = 50
PASSAGE_CHARS = 1200
MAX_PASSAGES = 30  # shortcut: a 190k-char note is judged on its first 30 passages, lift when chunks are stored
VISIBLE = visible_as_note_sql("m")


def embed(texts):
    client = get_openai()
    out = []
    for i in range(0, len(texts), 64):
        batch = [t[:6000] for t in texts[i:i + 64]]
        out += [d.embedding for d in client.embeddings.create(model=MODEL, input=batch).data]
    return np.array(out, dtype=np.float32)


def passages(content):
    parts, buf = [], ""
    for block in re.split(r"\n\s*\n", content):
        block = block.strip()
        if not block:
            continue
        if len(buf) + len(block) + 2 <= PASSAGE_CHARS:
            buf = f"{buf}\n\n{block}" if buf else block
            continue
        if buf:
            parts.append(buf)
        while len(block) > PASSAGE_CHARS:
            parts.append(block[:PASSAGE_CHARS])
            block = block[PASSAGE_CHARS:]
        buf = block
    if buf:
        parts.append(buf)
    return parts[:MAX_PASSAGES] or [content[:PASSAGE_CHARS]]


def norm(s):
    return re.sub(r"\W+", "", s.lower())


def vec(e):
    return "[" + ",".join(f"{x:.6f}" for x in e) + "]"


def timed(fn):
    t = time.perf_counter()
    result = fn()
    return result, round((time.perf_counter() - t) * 1000)


def semantic(db, e, role=None):
    db.execute(text("SET LOCAL hnsw.ef_search = 200"))
    role_sql = "AND m.role = :role" if role else ""
    rows = db.execute(text(f"""
        SELECT m.id FROM messages m
        WHERE m.embedding IS NOT NULL AND LENGTH(m.content) > 10 AND {VISIBLE} {role_sql}
        ORDER BY m.embedding <=> CAST(:e AS vector) LIMIT :n
    """), {"e": vec(e), "n": DEPTH, **({"role": role} if role else {})})
    return [str(r[0]) for r in rows]


def lexical_or(db, query):
    words = sorted({w for w in re.findall(r"[^\W\d_]{6,}", query.lower())}, key=len, reverse=True)[:8]
    if not words:
        return []
    rows = db.execute(text(f"""
        SELECT m.id FROM messages m
        WHERE to_tsvector('simple', COALESCE(m.content, '')) @@ to_tsquery('simple', :q) AND {VISIBLE}
        ORDER BY ts_rank_cd(to_tsvector('simple', COALESCE(m.content, '')), to_tsquery('simple', :q), 1) DESC
        LIMIT :n
    """), {"q": " | ".join(words), "n": DEPTH})
    return [str(r[0]) for r in rows]


def lexical_and_count(db, query):
    return db.execute(text("""
        SELECT count(*) FROM messages m
        WHERE to_tsvector('simple', COALESCE(m.content, '')) @@ plainto_tsquery('simple', :q)
    """), {"q": query}).scalar()


def graph(db, source_id):
    rows = db.execute(text("""
        SELECT CASE WHEN source_id = :s THEN target_id ELSE source_id END
        FROM kb_edge WHERE source_id = :s OR target_id = :s ORDER BY weight DESC LIMIT :n
    """), {"s": source_id, "n": DEPTH})
    return [str(r[0]) for r in rows]


def fetch(db, ids):
    if not ids:
        return {}
    rows = db.execute(text("""
        SELECT m.id, m.role, m.message_type, m.created_at, m.content,
               split_part(c.session_id, '_', 1), c.title
        FROM messages m LEFT JOIN conversations c ON c.id = m.conversation_id
        WHERE m.id = ANY(CAST(:ids AS uuid[]))
    """), {"ids": list(ids)})
    return {str(r[0]): r for r in rows}


def main(out_path):
    queries = json.load(sys.stdin)
    db = SessionLocal()
    assert db.execute(text("SHOW default_transaction_read_only")).scalar() == "on", \
        "refusing to run: session is not read-only (pass PGOPTIONS)"
    result = {"model": MODEL, "top": TOP, "queries": [], "docs": {}}
    for q in queries:
        qe, embed_ms = timed(lambda: embed([q["text"]])[0])
        runs, ms = {}, {"embed": embed_ms}
        runs["app_hybrid"], ms["app_hybrid"] = timed(
            lambda: [str(h["id"]) for h in hybrid_search(db, q["text"], qe.tolist(), limit=DEPTH)])
        runs["sem_all"], ms["sem_all"] = timed(lambda: semantic(db, qe))
        runs["sem_user"], ms["sem_user"] = timed(lambda: semantic(db, qe, "user"))
        runs["sem_assistant"], ms["sem_assistant"] = timed(lambda: semantic(db, qe, "assistant"))
        runs["lex_or"], ms["lex_or"] = timed(lambda: lexical_or(db, q["text"]))
        if q.get("source_id"):
            runs["graph"], ms["graph"] = timed(lambda: graph(db, q["source_id"]))
        and_hits = lexical_and_count(db, q["text"])

        rows = fetch(db, {i for ids in runs.values() for i in ids})
        probe = norm(q["text"])[:60]
        # the paragraph's own note and verbatim copies of it are not recall
        own = {i for i, r in rows.items() if i == q.get("source_id") or probe in norm(r[4])}
        runs = {name: [i for i in ids if i in rows and i not in own] for name, ids in runs.items()}

        wanted = set(runs["sem_all"]) | {i for ids in runs.values() for i in ids[:TOP]}
        chunks = [(i, p) for i in wanted for p in passages(rows[i][4])]
        (chunk_vecs, passage_ms) = timed(lambda: embed([p for _, p in chunks]))
        sims = chunk_vecs @ qe
        best = {}
        for (i, p), s in zip(chunks, sims):
            if i not in best or s > best[i][0]:
                best[i] = (float(s), p)
        runs["sem_passage"] = sorted(runs["sem_all"], key=lambda i: -best[i][0])
        ms["sem_passage_rerank"] = passage_ms

        for i in {i for ids in runs.values() for i in ids[:TOP]}:
            r = rows[i]
            result["docs"][f'{q["qid"]}:{i}'] = {
                "id": i, "role": r[1], "type": r[2], "date": r[3].date().isoformat() if r[3] else None,
                "family": r[5], "title": r[6], "chars": len(r[4]),
                "excerpt": best[i][1], "passage_sim": round(best[i][0], 4),
            }
        result["queries"].append({
            **q, "runs": {name: ids[:TOP] for name, ids in runs.items()}, "ms": ms,
            "lexical_and_hits": and_hits, "dropped_as_own": len(own), "passages_embedded": len(chunks),
        })
        db.rollback()
        print(f'{q["qid"]}: pooled {len({i for ids in runs.values() for i in ids[:TOP]})} ms={ms}', file=sys.stderr)
    with open(out_path, "w") as f:
        json.dump(result, f, ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1])
