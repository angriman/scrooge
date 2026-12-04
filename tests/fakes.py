"""A price source that never connects: tests hand it the closes it knows (D9)."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal

from scrooge.prices import Dividend, FetchedLogo, History, LogoTarget, PriceError, Split


class FakeSource:
    """Closes per symbol, as (day, close) pairs; everything else is unknown to it."""

    name = "fake"

    def __init__(
        self,
        closes: dict[str, list[tuple[date, str]]] | None = None,
        *,
        currencies: dict[str, str] | None = None,
        isins: dict[str, str] | None = None,
        splits: dict[str, list[Split]] | None = None,
        dividends: dict[str, list[Dividend]] | None = None,
    ) -> None:
        self.closes = closes or {}
        self.currencies = currencies or {}
        self.isins = isins or {}
        self.splits = splits or {}
        self.dividends = dividends or {}
        self.asked: list[tuple[str, date, date]] = []

    def history(self, symbol: str, first: date, last: date) -> History:
        self.asked.append((symbol, first, last))
        if symbol not in self.closes:
            msg = f"{symbol}: No data found"
            raise PriceError(msg)
        closes = tuple(
            (day, Decimal(close)) for day, close in self.closes[symbol] if first <= day <= last
        )
        dividends = tuple(div for div in self.dividends.get(symbol, ()) if first <= div.day <= last)
        currency = self.currencies.get(symbol, "CHF" if symbol.endswith("CHF=X") else "USD")
        return History(currency, closes, tuple(self.splits.get(symbol, ())), dividends)

    def find(self, isin: str) -> str | None:
        return self.isins.get(isin)


class FakeMaturities:
    """When the bills it knows mature; it fails like an unreachable source when told to."""

    def __init__(self, known: dict[str, date] | None = None, *, down: bool = False) -> None:
        self.known = known or {}
        self.down = down
        self.asked: list[str] = []

    def maturity(self, cusip: str) -> date | None:
        self.asked.append(cusip)
        if self.down:
            msg = "no answer from the price source: timed out"
            raise PriceError(msg)
        return self.known.get(cusip)


class FakeLogoSource:
    """Offline logo source for tests: maps symbol -> raw bytes or `FetchedLogo`."""

    def __init__(
        self,
        known: dict[str, bytes | FetchedLogo] | None = None,
        *,
        failing: dict[str, str] | None = None,
        provider: str = "fake",
        on_lookup: Callable[[LogoTarget], None] | None = None,
    ) -> None:
        self.known = known or {}
        self.failing = failing or {}
        self.provider = provider
        self.on_lookup = on_lookup
        self.asked: list[LogoTarget] = []

    def logo(self, instrument: LogoTarget) -> FetchedLogo | None:
        self.asked.append(instrument)
        if self.on_lookup is not None:
            self.on_lookup(instrument)
        if instrument.symbol in self.failing:
            raise PriceError(self.failing[instrument.symbol])
        found = self.known.get(instrument.symbol)
        if found is None:
            return None
        if isinstance(found, FetchedLogo):
            return found
        return FetchedLogo(found, self.provider)
