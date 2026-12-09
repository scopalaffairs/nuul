"""Routes that take row locks must be sync (threadpool), not async.

An async route runs its blocking `SELECT ... FOR UPDATE` on the event loop. When
a second save waits there for the lock, the first request can never reach its
commit or session teardown, and the whole API freezes (2026-12-09).
"""
import inspect

from routes import interpretations, messages, works

LOCKING_ROUTES = [
    messages.update_message,
    messages.restore_message_revision,
    messages.delete_message,
    works.create,
    works.replace,
    works.delete,
    interpretations.review,
]


def test_locking_routes_are_not_coroutines():
    async_ones = [f.__qualname__ for f in LOCKING_ROUTES if inspect.iscoroutinefunction(f)]
    assert async_ones == []
