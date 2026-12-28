#!/usr/bin/env python3
"""
Search performance diagnosis — run before and after migration 003.

Checks:
  1. Row counts (messages total / embedded / classified)
  2. pgvector version
  3. Presence of the two search indexes (HNSW + GIN tsvector)
  4. EXPLAIN ANALYZE for both search legs (semantic + lexical)

Usage (host, against the docker postgres):
    DATABASE_URL=postgresql://agent:secret@localhost:5432/agentic \
        python3 api/scripts/diagnose_search_perf.py [--query "suchbegriff"]

Or inside the api container (DATABASE_URL already set):
    docker exec agentic-api python3 scripts/diagnose_search_perf.py
"""

import argparse
import os
import sys

try:
    from sqlalchemy import create_engine, text
except ImportError:
    sys.exit("sqlalchemy fehlt — im api-Container oder venv ausführen.")

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://agent:secret@localhost:5432/agentic"
)

EXPECTED_INDEXES = {
    "idx_messages_embedding_hnsw": "HNSW (semantische Suche)",
    "idx_messages_tsv": "GIN tsvector (lexikalische Suche)",
}


def section(title):
    print(f"\n{'=' * 64}\n{title}\n{'=' * 64}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", default="knowledge graph", help="Testbegriff für die lexikalische Suche")
    args = parser.parse_args()

    engine = create_engine(DATABASE_URL)
    with engine.connect() as conn:
        section("1) Datenbestand")
        counts = conn.execute(text("""
            SELECT
                COUNT(*) AS total,
                COUNT(*) FILTER (WHERE embedding IS NOT NULL) AS embedded,
                COUNT(*) FILTER (WHERE LENGTH(content) > 10) AS searchable
            FROM messages
        """)).first()
        print(f"messages gesamt:     {counts.total:>8,}")
        print(f"mit Embedding:       {counts.embedded:>8,}")
        print(f"durchsuchbar (>10c): {counts.searchable:>8,}")

        vec_size = conn.execute(text(
            "SELECT pg_size_pretty(SUM(pg_column_size(embedding))::bigint) FROM messages WHERE embedding IS NOT NULL"
        )).scalar()
        print(f"Embedding-Volumen:   {vec_size or 'n/a':>8} (wird ohne Index bei JEDER Suche gelesen)")

        section("2) pgvector")
        ver = conn.execute(text(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        )).scalar()
        print(f"pgvector Version: {ver or 'NICHT INSTALLIERT'}")
        if ver and tuple(int(x) for x in ver.split(".")[:2]) < (0, 5):
            print("⚠️  < 0.5 — kein HNSW. ivfflat-Fallback in Migration 003 nutzen.")

        section("3) Indexe")
        rows = conn.execute(text(
            "SELECT indexname, pg_size_pretty(pg_relation_size(indexname::regclass)) AS size "
            "FROM pg_indexes WHERE tablename = 'messages'"
        )).fetchall()
        present = {r.indexname: r.size for r in rows}
        for name, purpose in EXPECTED_INDEXES.items():
            if name in present:
                print(f"✅ {name}  ({present[name]}) — {purpose}")
            else:
                print(f"❌ {name} FEHLT — {purpose} → Migration 003 ausführen!")
        others = [n for n in present if n not in EXPECTED_INDEXES]
        if others:
            print(f"   (weitere: {', '.join(others)})")

        section("4) Semantisches Bein — EXPLAIN ANALYZE")
        if counts.embedded:
            plan = conn.execute(text("""
                EXPLAIN (ANALYZE, BUFFERS)
                SELECT m.id, 1 - (m.embedding <=> ref.e) AS similarity
                FROM messages m,
                     (SELECT embedding AS e FROM messages WHERE embedding IS NOT NULL LIMIT 1) ref
                WHERE m.embedding IS NOT NULL
                  AND m.content IS NOT NULL
                  AND LENGTH(m.content) > 10
                ORDER BY m.embedding <=> ref.e
                LIMIT 50
            """)).fetchall()
            for r in plan:
                print(r[0])
            joined = "\n".join(r[0] for r in plan)
            if "idx_messages_embedding_hnsw" in joined:
                print("\n✅ HNSW-Index wird genutzt.")
            else:
                print("\n❌ Seq Scan! Jede Suche liest alle Vektoren. → Migration 003")
        else:
            print("Keine Embeddings vorhanden — semantisches Bein übersprungen.")

        section(f"5) Lexikalisches Bein — EXPLAIN ANALYZE (query='{args.query}')")
        plan = conn.execute(text("""
            EXPLAIN (ANALYZE, BUFFERS)
            SELECT m.id,
                   ts_rank_cd(to_tsvector('simple', COALESCE(m.content, '')),
                              plainto_tsquery('simple', :q)) AS rank_score
            FROM messages m
            WHERE to_tsvector('simple', COALESCE(m.content, '')) @@ plainto_tsquery('simple', :q)
              AND m.content IS NOT NULL
              AND LENGTH(m.content) > 10
            ORDER BY rank_score DESC
            LIMIT 50
        """), {"q": args.query}).fetchall()
        for r in plan:
            print(r[0])
        joined = "\n".join(r[0] for r in plan)
        if "idx_messages_tsv" in joined:
            print("\n✅ GIN-Index wird genutzt.")
        else:
            print("\n❌ Seq Scan mit tsvector-Neuberechnung pro Zeile. → Migration 003")

        print("\nFertig. Nach der Migration erneut laufen lassen und Zeiten vergleichen.")


if __name__ == "__main__":
    main()
