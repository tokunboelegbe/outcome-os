"""Optional in-memory publisher for an owner-operated preview.

Requests from readers never trigger a GitHub call. Each poll checks the trusted
local file and the fixed-origin public collector. A failed update is atomic.
"""
import json
import sys
from threading import Event, Lock, Thread

from . import MAX_BYTES, merge, require
from .__main__ import load
from .github import collect, corroborate


class Feed:
    def __init__(self, path, collector=collect):
        self.path = path
        self.collector = collector
        self._lock = Lock()
        self._write = Lock()
        self._rows = []
        self._payload = b""
        self._local = None
        self.refresh(online=False)

    def refresh(self, *, online=True):
        # Only a separately reviewed publisher controls this file. Trust the
        # installed baseline offline. Recheck any incoming verified records.
        with self._write:
            local = load(self.path)
            require(local and local == merge(local, [], []))
            if self._local is not None:
                require(local == merge(self._local, [], local))
                if not online:
                    known = {r["id"] for r in self._rows}
                    require(all(r["source"] != "verified" or r["id"] in known for r in local))
            fresh = self.collector() if online else []
            if online:
                corroborate(local, fresh)
            rows = merge(self._rows, [], local + fresh)
            payload = (json.dumps(rows, ensure_ascii=False, indent=2) + "\n").encode()
            require(len(payload) <= MAX_BYTES)
            with self._lock:
                self._rows, self._payload, self._local = rows, payload, local
            return len(rows)

    def snapshot(self):
        with self._lock:
            return self._payload

    def start(self):
        stop = Event()

        def run():
            tick = 0
            while not stop.is_set():
                try:
                    self.refresh(online=(tick % 60 == 0))
                except Exception:
                    # Retain the last trusted snapshot. Never log input or response bodies.
                    print("Refresh failed. Retaining the last accepted snapshot.", file=sys.stderr)
                tick += 1
                stop.wait(15)

        Thread(target=run, daemon=True, name="public-receipts").start()
        return stop
