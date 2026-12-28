#!/usr/bin/env python3
"""
Re-classify confidence for existing classifications onto the 0-100 scale.

`classifications.confidence` is an Integer column, but the classifiers
historically wrote a 0.0-1.0 float that got rounded to 0/1 on insert, destroying
all granularity. This script re-runs the production classifier
(smart_classifier.classify_with_context) on each affected message and rewrites
confidence as int(round(conf * 100)) -- the same scale the writers now use.

Targets only rows whose confidence is in {0, 1} (the destroyed values). Rows
already on the 0-100 scale (e.g. the legacy 85s from chatgpt_parser) are left
alone. Only the `confidence` column is updated -- intent/summary/tags are left
untouched (changing tags would cascade into the knowledge-graph edges).

Resumable: keyset pagination by classification id means no row is processed
twice within a run, and the confidence-in-{0,1} filter means a re-run resumes
roughly where it stopped. Failures never overwrite data (the row is skipped).

Run inside the api container:
    python scripts/reclassify_confidence.py --limit 20 --dry-run   # preview only
    python scripts/reclassify_confidence.py --limit 20             # small batch
    python scripts/reclassify_confidence.py                        # full run
"""
import argparse
import asyncio
import time

from sqlalchemy import text

from apps.smart_classifier import classify_with_context
from config import OPENAI_MODEL
from models import engine

# Intents that signal the classifier failed -- never write these over real data.
ERROR_INTENTS = {"error", "circuit_open", "parsing_error", "api_error"}


def count_targets() -> int:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT COUNT(*) FROM classifications WHERE confidence IN (0, 1)")
        ).scalar() or 0


def fetch_batch(last_id, batch_size):
    """Keyset page of (classification_id, message_content) past last_id."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT c.id, m.content
                FROM classifications c
                JOIN messages m ON m.id = c.message_id
                WHERE c.id > :last_id
                  AND c.confidence IN (0, 1)
                  AND m.content IS NOT NULL
                ORDER BY c.id
                LIMIT :batch
                """
            ),
            {"last_id": str(last_id), "batch": batch_size},
        ).fetchall()
    return [(str(r.id), r.content) for r in rows]


async def classify_one(sem, cid, content):
    async with sem:
        try:
            # Hard per-call timeout so a half-open connection can never wedge the
            # whole batch (the long-running process previously hung on an OpenAI
            # 'Server disconnected' burst).
            result = await asyncio.wait_for(
                classify_with_context(
                    text=content, context=None, use_cache=False, model=OPENAI_MODEL
                ),
                timeout=60,
            )
            if result.get("intent") in ERROR_INTENTS:
                return cid, None, "failed"
            conf = int(round((result.get("confidence") or 0) * 100))
            return cid, conf, "ok"
        except Exception as e:  # noqa: BLE001
            print(f"    ! {cid}: {type(e).__name__}: {e}")
            return cid, None, "failed"


async def main(limit, dry_run, batch_size, concurrency):
    total = count_targets()
    print(f"Targets (confidence IN 0,1): {total:,}")
    if limit:
        print(f"Limit: {limit} | dry_run: {dry_run} | concurrency: {concurrency}")
    if total == 0:
        return

    sem = asyncio.Semaphore(concurrency)
    last_id = "00000000-0000-0000-0000-000000000000"
    processed = updated = failed = 0
    started = time.time()

    while True:
        remaining = (limit - processed) if limit else batch_size
        if remaining <= 0:
            break
        rows = fetch_batch(last_id, min(batch_size, remaining) if limit else batch_size)
        if not rows:
            break
        last_id = rows[-1][0]

        results = await asyncio.gather(
            *(classify_one(sem, cid, content) for cid, content in rows)
        )

        if not dry_run:
            with engine.begin() as wconn:
                for cid, conf, status in results:
                    if status == "ok":
                        wconn.execute(
                            text("UPDATE classifications SET confidence = :c WHERE id = :id"),
                            {"c": conf, "id": cid},
                        )

        for cid, conf, status in results:
            processed += 1
            if status == "ok":
                updated += 1
                if dry_run:
                    print(f"    {cid} -> {conf}")
            else:
                failed += 1

        rate = processed / max(time.time() - started, 1e-9)
        print(
            f"  processed={processed:,} updated={updated:,} failed={failed:,} "
            f"({rate:.1f}/s)"
        )

    elapsed = time.time() - started
    verb = "would update" if dry_run else "updated"
    print(
        f"\nDone in {elapsed:.0f}s: {verb} {updated:,}, failed {failed:,}, "
        f"processed {processed:,}."
    )
    if dry_run:
        print("(dry run -- no rows were modified)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Re-classify confidence to 0-100 scale")
    parser.add_argument("--limit", type=int, default=None, help="Max rows to process")
    parser.add_argument("--dry-run", action="store_true", help="Classify but do not write")
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--concurrency", type=int, default=8)
    args = parser.parse_args()
    asyncio.run(main(args.limit, args.dry_run, args.batch_size, args.concurrency))
