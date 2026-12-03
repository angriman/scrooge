"""In-process read cache for derived web views, invalidated by database file changes."""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable
from pathlib import Path
from typing import TypeVar, cast

_T = TypeVar("_T")
_MAX_ENTRIES = 256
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
    """Thread-safe, single-flight cache keyed by database stamp and query key."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stamp: tuple[object, ...] = ()
        self._entries: OrderedDict[Hashable, object] = OrderedDict()
        self._inflight: dict[Hashable, threading.Lock] = {}

    def _sync_stamp(self, stamp: tuple[object, ...]) -> None:
        if stamp != self._stamp or not stamp:
            self._entries.clear()
            self._inflight = {k: lk for k, lk in self._inflight.items() if lk.locked()}
            self._stamp = stamp

    def get_or_compute(
        self, stamp: tuple[object, ...], key: Hashable, compute: Callable[[], _T]
    ) -> _T:
        """Return a cached value for `(stamp, key)` or compute it once across concurrent callers."""
        if not stamp:
            return compute()
        with self._lock:
            self._sync_stamp(stamp)
            if key in self._entries:
                self._entries.move_to_end(key)
                return cast(_T, self._entries[key])
            key_lock = self._inflight.setdefault(key, threading.Lock())
        with key_lock:
            with self._lock:
                self._sync_stamp(stamp)
                if key in self._entries:
                    self._entries.move_to_end(key)
                    return cast(_T, self._entries[key])
            value = compute()
            with self._lock:
                if stamp == self._stamp:
                    if key in self._entries:
                        self._entries.move_to_end(key)
                    elif len(self._entries) >= _MAX_ENTRIES:
                        self._entries.popitem(last=False)
                    self._entries[key] = value
            return value
