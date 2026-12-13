"""Server-owned single-flight background refresher for market data and instrument logos.

Managed by Starlette's `lifespan` context manager in `web/app.py`:
- Completely inert when `read_only=True` or `background_refresh=False`.
- Serializes all price refreshes (startup, periodic tick, app-open nudge, post-commit, and
  manual `POST /api/prices`) through one lock and shared in-flight task so two fetches never
  overlap or collide in SQLite.
- Enforces cheap SQLite freshness checks and a 4-hour same-day cooldown on background triggers
  so restarting on weekends or market holidays never hammers Yahoo Finance.
- Triggers best-effort background `marketdata.fetch_logos(..., symbol=None)` only on commit /
  typed saves (never on periodic ticks and never overwriting existing/custom logos).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import State

from scrooge import benchmark, classification, configfile, marketdata, networth, query
from scrooge.errors import ConfigError
from scrooge.storage import db, store

_LOG = logging.getLogger(__name__)

COOLDOWN = timedelta(hours=4)
INTERVAL_SECONDS: dict[configfile.RefreshInterval, float] = {
    "6h": 6 * 3600.0,
    "12h": 12 * 3600.0,
    "24h": 24 * 3600.0,
}


def _parse_utc(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _in_cooldown(refresh_state: store.MarketRefreshState | None, now_utc: datetime) -> bool:
    """True when a same-day check within `COOLDOWN` added 0 rows or recorded an error."""
    if refresh_state is None:
        return False
    checked = _parse_utc(refresh_state.last_checked_at)
    if checked is None or checked.date() != now_utc.date():
        return False
    if now_utc - checked >= COOLDOWN:
        return False
    added = (
        refresh_state.last_closes
        + refresh_state.last_rates
        + refresh_state.last_splits
        + refresh_state.last_dividends
    )
    return added == 0 or refresh_state.last_error is not None


def _instruments_file(state: State) -> Path | None:
    if state.instruments_path is not None:
        return Path(state.instruments_path)
    if state.doctor_setup is not None:
        return Path(state.doctor_setup.instruments)
    if state.rules is not None:
        return Path(state.rules.shared).with_name("instruments.yaml")
    return None


def _unpriced_symbols(state: State) -> frozenset[str]:
    path = _instruments_file(state)
    if path is None:
        return frozenset()
    try:
        return classification.unpriced_symbols(classification.read_instruments(path))
    except (ConfigError, yaml.YAMLError):
        return frozenset()


def _consume_task_result(task: asyncio.Task[object]) -> None:
    """Retrieve any exception on a detached task so Python does not warn on garbage collection."""
    if not task.cancelled():
        with contextlib.suppress(Exception):
            task.exception()


class MarketRefresher:
    """Single-flight background market-data and logo refresher bound to a Starlette app."""

    def __init__(self, app: Starlette, *, enabled: bool = True) -> None:
        self._app = app
        self._enabled = enabled
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock: asyncio.Lock | None = None
        self._config_changed: asyncio.Event | None = None
        self._startup_task: asyncio.Task[None] | None = None
        self._loop_task: asyncio.Task[None] | None = None
        self._price_task: asyncio.Task[marketdata.Refreshed] | None = None
        self._bg_price_watcher: asyncio.Task[None] | None = None
        self._logo_task: asyncio.Task[None] | None = None
        self._active_price_runs = 0
        self._price_rerun = False
        self._logo_rerun = False
        self._pending_enable_check = False
        self._stopping = False

    @property
    def refreshing(self) -> bool:
        """Whether a price refresh (background or manual) is currently in flight."""
        return self._active_price_runs > 0 or (
            self._price_task is not None and not self._price_task.done()
        )

    def _ensure_primitives(self) -> tuple[asyncio.Lock, asyncio.Event]:
        loop = asyncio.get_running_loop()
        if self._loop is not loop or self._lock is None or self._config_changed is None:
            self._loop = loop
            self._lock = asyncio.Lock()
            self._config_changed = asyncio.Event()
            if self._price_task is not None and self._price_task.done():
                self._price_task = None
            if self._logo_task is not None and self._logo_task.done():
                self._logo_task = None
        return self._lock, self._config_changed

    def _can_background_prices(self) -> bool:
        state = self._app.state
        return (
            self._enabled
            and not self._stopping
            and not state.read_only
            and state.price_source is not None
            and bool(state.prices_config.auto_refresh)
        )

    def _can_background_logos(self) -> bool:
        state = self._app.state
        return (
            self._enabled
            and not self._stopping
            and not state.read_only
            and state.logo_source is not None
            and bool(state.prices_config.auto_logos)
        )

    @asynccontextmanager
    async def lifespan(self, _app: Starlette) -> AsyncIterator[None]:
        """Start startup check and periodic timer on enter; cancel all tasks cleanly on exit."""
        if not self._enabled or self._app.state.read_only:
            yield
            return
        self._stopping = False
        self._ensure_primitives()
        if self._app.state.price_source is not None:
            if self._app.state.prices_config.auto_refresh:
                self._startup_task = asyncio.create_task(self._safe_background_check())
            self._loop_task = asyncio.create_task(self._periodic_loop())
        try:
            yield
        finally:
            await self.shutdown()

    async def shutdown(self) -> None:
        """Cancel and await all running refresher tasks cleanly."""
        self._stopping = True
        self._price_rerun = False
        self._logo_rerun = False
        self._pending_enable_check = False
        if self._config_changed is not None:
            self._config_changed.set()
        tasks = [
            task
            for task in (
                self._startup_task,
                self._loop_task,
                self._bg_price_watcher,
                self._price_task,
                self._logo_task,
            )
            if task is not None and not task.done()
        ]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._startup_task = None
        self._loop_task = None
        self._bg_price_watcher = None
        self._price_task = None
        self._logo_task = None
        self._active_price_runs = 0

    def notify_config_changed(self, *, auto_refresh_enabled: bool = False) -> None:
        """Wake the periodic loop immediately after runtime `prices` config updates."""
        if auto_refresh_enabled:
            self._pending_enable_check = True
        if self._config_changed is not None and self._loop is asyncio.get_running_loop():
            self._config_changed.set()

    def _should_background_refresh(self, *, ignore_cooldown: bool = False) -> bool:
        """Cheap read-only SQLite check for emptiness, freshness through yesterday, and cooldown."""
        state = self._app.state
        now: datetime = state.clock()
        now_utc = now.astimezone(UTC)
        today = now.date()
        yesterday = today - timedelta(days=1)
        unpriced = _unpriced_symbols(state)
        with db.reading(state.database) as conn:
            if not query.has_data(conn):
                return False
            fresh = marketdata.freshness(conn, today, networth.CURRENCIES, unpriced=unpriced)
            if not fresh.stale and fresh.latest_day is not None and fresh.latest_day >= yesterday:
                return False
            if ignore_cooldown:
                return True
            refresh_state = store.read_market_refresh_state(conn)
            return not _in_cooldown(refresh_state, now_utc)

    async def check_and_schedule(
        self,
        *,
        prices: bool = True,
        logos: bool = False,
        deferred: bool = False,
    ) -> bool:
        """Start a non-blocking background refresh if enabled, idle, due, and past cooldown."""
        started = False
        if (
            prices
            and self._can_background_prices()
            and not self.refreshing
            and await run_in_threadpool(self._should_background_refresh, ignore_cooldown=deferred)
            and self._can_background_prices()
            and not self.refreshing
        ):
            self._ensure_primitives()
            self._launch_background_price_refresh()
            started = True
        if logos and self._schedule_logo_task():
            started = True
        return started

    async def _safe_background_check(self) -> None:
        try:
            await self.check_and_schedule()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001  # background check must not crash periodic loop
            _LOG.warning("Background market-data freshness check failed: %s", exc)

    async def _wait_for_tick(self, event: asyncio.Event) -> bool:
        """Wait until the refresh interval elapses (`True`) or config changes (`False`)."""
        cfg: configfile.PricesConfig = self._app.state.prices_config
        if not cfg.auto_refresh:
            await event.wait()
            return False
        seconds = INTERVAL_SECONDS[cfg.refresh_interval]
        try:
            await asyncio.wait_for(event.wait(), timeout=seconds)
        except TimeoutError:
            return True
        return False

    def _is_stopping(self) -> bool:
        return self._stopping

    async def _periodic_loop(self) -> None:
        while not self._is_stopping():
            _, event = self._ensure_primitives()
            event.clear()
            timed_out = await self._wait_for_tick(event)
            if self._is_stopping():
                return
            if timed_out:
                await self._safe_background_check()
            elif self._pending_enable_check:
                self._pending_enable_check = False
                await self._safe_background_check()

    def _schedule_logo_task(self) -> bool:
        if not self._can_background_logos():
            return False
        self._ensure_primitives()
        if self._logo_task is not None and not self._logo_task.done():
            self._logo_rerun = True
        else:
            self._logo_task = asyncio.create_task(self._run_logo_loop())
        return True

    def schedule_post_commit(self) -> None:
        """Schedule non-blocking post-commit price refresh (bypassing cooldown) and logo fetch."""
        if not self._enabled or self._stopping or self._app.state.read_only:
            return
        self._ensure_primitives()
        if self._can_background_prices():
            if self.refreshing:
                self._price_rerun = True
            else:
                self._launch_background_price_refresh()
        self._schedule_logo_task()

    def _launch_background_price_refresh(self) -> None:
        task = asyncio.create_task(self._run_locked_price_refresh(()))
        task.add_done_callback(_consume_task_result)
        self._price_task = task
        self._bg_price_watcher = asyncio.create_task(self._watch_background_price_task(task))

    async def _watch_background_price_task(self, task: asyncio.Task[marketdata.Refreshed]) -> None:
        try:
            await task
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001  # background task records failures without crashing
            _LOG.warning("Background market-data refresh failed: %s", exc)
            await run_in_threadpool(self._record_background_error, str(exc))
        finally:
            if self._price_task is task:
                self._price_task = None
            self._maybe_start_price_rerun()

    def _maybe_start_price_rerun(self) -> None:
        if (
            not self._price_rerun
            or self._stopping
            or self.refreshing
            or not self._can_background_prices()
        ):
            return
        self._price_rerun = False
        self._launch_background_price_refresh()

    async def manual_refresh(self, asked_compare: tuple[str, ...]) -> marketdata.Refreshed:
        """Run or join a single-flight price refresh for manual `POST /api/prices`."""
        self._ensure_primitives()
        if not asked_compare:
            task = self._price_task
            if task is None or task.done():
                task = asyncio.create_task(self._run_locked_price_refresh(()))
                task.add_done_callback(_consume_task_result)
                self._price_task = task
            try:
                return await asyncio.shield(task)
            finally:
                if self._price_task is task and task.done():
                    self._price_task = None
                self._maybe_start_price_rerun()
        try:
            return await self._run_locked_price_refresh(asked_compare)
        finally:
            self._maybe_start_price_rerun()

    async def _run_locked_price_refresh(
        self, asked_compare: tuple[str, ...]
    ) -> marketdata.Refreshed:
        lock, _ = self._ensure_primitives()
        async with lock:
            self._active_price_runs += 1
            try:
                return await run_in_threadpool(self._sync_price_refresh, asked_compare)
            finally:
                self._active_price_runs -= 1

    def _sync_price_refresh(self, asked_compare: tuple[str, ...]) -> marketdata.Refreshed:
        state = self._app.state
        typed_instruments = (
            classification.read_instruments(state.instruments_path)
            if state.instruments_path is not None
            else {}
        )
        symbols = {symbol: entry.price_symbol for symbol, entry in typed_instruments.items()}
        unpriced = classification.unpriced_symbols(typed_instruments)
        now: datetime = state.clock()
        through = now.date() - timedelta(days=1)
        conn = db.connect(state.database)
        try:
            validated = benchmark.validate_requested(conn, asked_compare, state.benchmarks)
            extra_syms = [sym for key in validated for sym in benchmark.resolve(key).symbols]
            wanted_benchmarks = tuple(dict.fromkeys((*state.benchmarks, *extra_syms)))
            return marketdata.refresh(
                conn,
                state.price_source,
                through=through,
                now=now,
                symbols=symbols,
                currencies=networth.CURRENCIES,
                benchmarks=wanted_benchmarks,
                unpriced=unpriced,
            )
        finally:
            conn.close()

    def _record_background_error(self, message: str) -> None:
        state = self._app.state
        if state.read_only:
            return
        with contextlib.suppress(sqlite3.Error, OSError):
            conn = db.connect(state.database)
            try:
                with db.transaction(conn):
                    store.record_market_refresh_state(
                        conn,
                        checked_at=state.clock(),
                        error=message,
                    )
            finally:
                conn.close()

    async def _run_logo_loop(self) -> None:
        while not self._stopping:
            self._logo_rerun = False
            try:
                await run_in_threadpool(self._sync_fetch_logos)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001  # best-effort background logo fetch
                _LOG.warning("Background logo fetch failed: %s", exc)
            if not self._logo_rerun or not self._can_background_logos():
                return

    def _sync_fetch_logos(self) -> None:
        state = self._app.state
        if state.logo_source is None or state.read_only:
            return
        typed_instruments = (
            classification.read_instruments(state.instruments_path)
            if state.instruments_path is not None
            else {}
        )
        symbols = {sym: entry.price_symbol for sym, entry in typed_instruments.items()}
        conn = db.connect(state.database)
        try:
            marketdata.fetch_logos(
                conn,
                state.logo_source,
                now=state.clock(),
                symbol=None,
                symbols=symbols,
            )
        finally:
            conn.close()
