"""Reusable API clients."""

import queue


class ClientPool:
    """Lends out API clients and keeps them for the next call.

    A new client opens new connections, and most lookups run on short-lived
    threads, so a client per thread paid that cost almost every time.
    Each client is used by only one thread at a time.
    """

    def __init__(self, factory):
        self._factory = factory
        self._idle = queue.LifoQueue()

    def __getattr__(self, method):
        def call(*args, **kwargs):
            try:
                client = self._idle.get_nowait()
            except queue.Empty:
                client = self._factory()
            try:
                return getattr(client, method)(*args, **kwargs)
            finally:
                self._idle.put(client)

        return call
