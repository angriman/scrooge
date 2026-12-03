"""In-process read cache for derived web views, invalidated by database file changes."""

from __future__ import annotations

import threading
from collections import OrderedDict, deque
from collections.abc import Callable, Hashable
from pathlib import Path
from typing import TypeVar, cast

_T = TypeVar("_T")
_MAX_ENTRIES = 256
_MAX_RETIRED = 16
_CHANGE_COUNTER_OFFSET = 24
_CHANGE_COUNTER_BYTES = 4


def db_stamp(path: Path) -> tuple[object, ...]:
    """Return a lightweight fingerprint of `path` that changes on every committed write."""
    try:
        st = path.stat()
        with path.open("rb") as fh:
            fh.seek(_CHANGE_COUNTER_OFFSET)
            counter = fh.read(_CHANGE_COUNTER_BYTES)
    except OSError:
        return ()
    wal = path.with_name(f"{path.name}-wal")
    wal_info: tuple[int, int] | None = None
    try:
        wal_st = wal.stat()
        wal_info = (wal_st.st_mtime_ns, wal_st.st_size)
    except OSError:
        pass
    return (st.st_ino, st.st_mtime_ns, st.st_size, counter, wal_info)


class ReadCache:
    """Thread-safe, single-flight LRU cache keyed by database stamp and query key."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stamp: tuple[object, ...] = ()
        self._retired: deque[tuple[object, ...]] = deque(maxlen=_MAX_RETIRED)
        self._entries: OrderedDict[Hashable, object] = OrderedDict()
        self._inflight: dict[Hashable, tuple[threading.Lock, int]] = {}

    def _sync_stamp(self, stamp: tuple[object, ...]) -> bool:
        if stamp == self._stamp:
            return True
        if stamp in self._retired:
            return False
        if self._stamp:
            self._retired.append(self._stamp)
        self._entries.clear()
        self._stamp = stamp
        return True

    def _acquire_key(
        self, stamp: tuple[object, ...], key: Hashable
    ) -> tuple[bool, object, threading.Lock | None]:
        with self._lock:
            if not self._sync_stamp(stamp):
                return False, None, None
            if key in self._entries:
                self._entries.move_to_end(key)
                return True, self._entries[key], None
            lock, waiters = self._inflight.get(key, (threading.Lock(), 0))
            self._inflight[key] = (lock, waiters + 1)
            return False, None, lock

    def _release_key(self, key: Hashable) -> None:
        with self._lock:
            lock, waiters = self._inflight[key]
            if waiters <= 1:
                del self._inflight[key]
            else:
                self._inflight[key] = (lock, waiters - 1)

    def get_or_compute(
        self, stamp: tuple[object, ...], key: Hashable, compute: Callable[[], _T]
    ) -> _T:
        """Return a cached value for `(stamp, key)` or compute it once across concurrent callers."""
        if not stamp:
            return compute()
        hit, cached, key_lock = self._acquire_key(stamp, key)
        if hit:
            return cast(_T, cached)
        if key_lock is None:
            return compute()
        try:
            with key_lock:
                with self._lock:
                    if stamp == self._stamp and key in self._entries:
                        self._entries.move_to_end(key)
                        return cast(_T, self._entries[key])
                value = compute()
                with self._lock:
                    if stamp == self._stamp:
                        if len(self._entries) >= _MAX_ENTRIES:
                            self._entries.popitem(last=False)
                        self._entries[key] = value
                return value
        finally:
            self._release_key(key)
