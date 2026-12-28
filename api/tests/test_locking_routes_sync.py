"""Code that takes row locks must be sync (threadpool / to_thread), not async.

An async route runs its blocking `SELECT ... FOR UPDATE` on the event loop. When
a second save waits there for the lock, the first request can never reach its
commit or session teardown, and the whole API freezes (2026-12-09).
"""
import inspect

from apps import kb_edge_builder
from routes import interpretations, messages, works

LOCKING_ROUTES = [
    messages.update_message,
    messages.restore_message_revision,
    messages.delete_message,
    works.create,
    works.replace,
    works.delete,
    interpretations.review,
    # Background work: called through asyncio.to_thread by the async tasks.
    messages._store_classification,
    messages._build_edges_now,
    kb_edge_builder.KBEdgeBuilder._compute_edges_for_message,
    kb_edge_builder.KBEdgeBuilder.build_edges_incremental,
    kb_edge_builder.build_pending_edges,
]


def test_locking_routes_are_not_coroutines():
    async_ones = [f.__qualname__ for f in LOCKING_ROUTES if inspect.iscoroutinefunction(f)]
    assert async_ones == []
