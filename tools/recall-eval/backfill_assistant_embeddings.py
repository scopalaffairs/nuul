"""Embed imported assistant answers that have no embedding. Runs inside the api container.

    docker exec -i api sh -c 'cat > /tmp/backfill.py' < backfill_assistant_embeddings.py
    docker exec api python /tmp/backfill.py 3        # first three, to check
    docker exec -d api sh -c 'python /tmp/backfill.py > /tmp/backfill.log 2>&1'

Uses the app's own embed_message, so the budget cap and usage counter apply. Safe to rerun:
it only ever selects rows that still lack an embedding. Synced coding sessions are left out
and no graph edges are built.
"""
import asyncio
import sys
import time

from sqlalchemy import text

from apps.message_intelligence import MessageIntelligenceService
from models import engine

PENDING = text("""
    SELECT m.id FROM messages m JOIN conversations c ON c.id = m.conversation_id
    WHERE m.role = 'assistant' AND m.embedding IS NULL
      AND m.message_type NOT LIKE 'nuul_sync%' AND c.session_id NOT LIKE 'test%'
      AND LENGTH(TRIM(m.content)) >= 10
    ORDER BY m.created_at DESC
""")


async def main(limit):
    with engine.connect() as conn:
        ids = [row[0] for row in conn.execute(PENDING)][:limit]
    service = MessageIntelligenceService()
    done = failed = 0
    start = time.time()
    for n, message_id in enumerate(ids, 1):
        result = await service.embed_message(message_id)
        if "error" in result:
            failed += 1
            print(f"FAILED {message_id}: {result['error']}", flush=True)
        else:
            done += 1
        if n % 100 == 0 or n == len(ids):
            print(f"{n}/{len(ids)} embedded={done} failed={failed} {time.time() - start:.0f}s", flush=True)


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else None))
