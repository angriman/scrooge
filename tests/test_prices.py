"""The price source, against recorded answers: no test ever connects (D9)."""

import json
import urllib.error
import urllib.request
from datetime import UTC, date, datetime
from decimal import Decimal
from email.message import Message
from io import BytesIO
from pathlib import Path
from typing import Self
from urllib.parse import parse_qs, urlsplit

import pytest

from scrooge import prices
from scrooge.prices import (
    Dividend,
    FetchedLogo,
    History,
    KeylessLogos,
    LogoTarget,
    PriceError,
    Split,
    TreasuryDirect,
    Yahoo,
    significant,
)

FIXTURES = Path(__file__).parent / "fixtures" / "yahoo"
CHART = (FIXTURES / "chart.json").read_bytes()
RATE = (FIXTURES / "rate.json").read_bytes()
SEARCH = (FIXTURES / "search.json").read_bytes()
TODAY = date(2025, 10, 1)
D = Decimal


class Recorded:
    """Stands for the network: hands out one answer and keeps the addresses asked for."""

    def __init__(self, answer: bytes) -> None:
        self.answer = answer
        self.asked: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        return self.answer


def yahoo(answer: bytes) -> tuple[Yahoo, Recorded]:
    recorded = Recorded(answer)
    return Yahoo(recorded, lambda: TODAY), recorded


def test_closes_are_the_prices_of_their_day_before_and_after_a_split() -> None:
    source, _ = yahoo(CHART)
    history = source.history("WIDG", date(2025, 9, 1), date(2025, 9, 30))
    # The answer adjusts the two closes before the 4-for-1 split of 10 September to a quarter;
    # the day without a close is absent.
    assert history == History(
        "USD",
        (
            (date(2025, 9, 8), D("200.51")),
            (date(2025, 9, 9), D("202.16")),
            (date(2025, 9, 10), D("51.34")),
            (date(2025, 9, 12), D("52.6")),
        ),
        (Split(date(2025, 9, 10), 4, 1),),
    )


def test_history_is_asked_up_to_today_and_cut_to_the_days_wanted() -> None:
    source, recorded = yahoo(CHART)
    history = source.history("WIDG", date(2025, 9, 8), date(2025, 9, 9))
    # The split is after the last day wanted: only an answer reaching today lists it.
    assert [day for day, _ in history.closes] == [date(2025, 9, 8), date(2025, 9, 9)]
    assert history.closes[0][1] == D("200.51")
    assert history.splits == (Split(date(2025, 9, 10), 4, 1),)
    [url] = recorded.asked
    asked = parse_qs(urlsplit(url).query)
    assert urlsplit(url).path == "/v8/finance/chart/WIDG"
    assert asked == {
        "period1": ["1757289600"],  # 8 September 2025, 00:00 UTC
        "period2": ["1759363200"],  # the end of today, 1 October
        "interval": ["1d"],
        "events": ["div,split"],
    }


def test_dividends_are_unadjusted_for_later_splits_summed_by_day_and_cut_to_the_range() -> None:
    chart = json.loads(CHART)
    chart["chart"]["result"][0]["events"]["dividends"] = {
        "1757338200": {"amount": 0.5, "date": 1757338200},
        "1757338201": {"amount": 0.125, "date": 1757338200},
        "1757511000": {"amount": 0.3, "date": 1757511000},
        "1757683800": {"amount": 0.0, "date": 1757683800},
        "1759320000": {"amount": 0.4, "date": 1759320000},
    }
    history = yahoo(json.dumps(chart).encode())[0].history(
        "WIDG", date(2025, 9, 8), date(2025, 9, 30)
    )
    assert history.dividends == (
        Dividend(date(2025, 9, 8), D("2.5")),
        Dividend(date(2025, 9, 10), D("0.3")),
    )


@pytest.mark.parametrize("bad", [-0.25, "NaN", "Infinity"])
def test_a_negative_or_non_finite_dividend_is_refused(bad: object) -> None:
    chart = json.loads(CHART)
    chart["chart"]["result"][0]["events"]["dividends"] = {
        "1757338200": {"amount": bad, "date": 1757338200}
    }
    with pytest.raises(PriceError, match="WIDG:"):
        yahoo(json.dumps(chart).encode())[0].history("WIDG", date(2025, 9, 1), date(2025, 9, 30))


def test_a_day_after_today_is_asked_for_as_it_is() -> None:
    source, recorded = yahoo(CHART)
    source.history("WIDG", date(2025, 9, 8), date(2025, 10, 5))
    assert parse_qs(urlsplit(recorded.asked[0]).query)["period2"] == ["1759708800"]


def test_a_rate_is_dated_by_the_day_of_its_exchange() -> None:
    source, recorded = yahoo(RATE)
    history = source.history(prices.rate_symbol("EUR", "CHF"), date(2025, 9, 8), date(2025, 9, 30))
    # Yahoo names a session by its opening: 23:00 UTC of the evening before, in London.
    assert history == History(
        "CHF",
        (
            (date(2025, 9, 8), D("0.94008")),
            (date(2025, 9, 9), D("0.94198")),
            (date(2025, 9, 10), D("0.9385")),
        ),
    )
    assert "/chart/EURCHF%3DX?" in recorded.asked[0]


def test_a_session_is_dated_in_its_exchange_s_time_of_that_day_not_of_today() -> None:
    # London opens at midnight: 00:00 UTC in winter, 23:00 UTC of the evening before in summer.
    # Asked in winter, the answer's own offset is zero, which would date summer a day early.
    winter = int(datetime(2025, 1, 15, 0, tzinfo=UTC).timestamp())
    summer = int(datetime(2025, 7, 14, 23, tzinfo=UTC).timestamp())
    meta = '{"currency":"CHF","gmtoffset":0,"exchangeTimezoneName":"%s"}'
    answer = (
        '{"chart":{"result":[{"meta":%s,"timestamp":[%d,%d],'
        '"indicators":{"quote":[{"close":[0.94,0.93]}]}}],"error":null}}'
    )
    london = (answer % (meta % "Europe/London", winter, summer)).encode()
    history = yahoo(london)[0].history("EURCHF=X", date(2025, 1, 1), date(2025, 9, 30))
    assert [day for day, _ in history.closes] == [date(2025, 1, 15), date(2025, 7, 15)]
    nowhere = (answer % (meta % "Mars/Olympus", winter, summer)).encode()
    with pytest.raises(PriceError, match="not in the expected form"):
        yahoo(nowhere)[0].history("EURCHF=X", date(2025, 1, 1), date(2025, 9, 30))


def test_a_range_that_ends_before_it_starts_is_refused() -> None:
    source, recorded = yahoo(CHART)
    with pytest.raises(PriceError, match="2025-09-01 is before 2025-09-02"):
        source.history("WIDG", date(2025, 9, 2), date(2025, 9, 1))
    assert recorded.asked == []


def test_an_unknown_symbol_is_an_error_in_the_source_s_words() -> None:
    answer = b'{"chart":{"result":null,"error":{"code":"Not Found","description":"No data found"}}}'
    with pytest.raises(PriceError, match="NOPE: No data found"):
        yahoo(answer)[0].history("NOPE", date(2025, 9, 1), date(2025, 9, 2))


@pytest.mark.parametrize(
    "answer",
    [
        b"<html>try again later</html>",
        b"{}",
        b'{"chart":{"result":[],"error":null}}',
        (
            b'{"chart":{"result":[{"meta":{"currency":"USD","gmtoffset":0},"timestamp":[1,2],'
            b'"indicators":{"quote":[{"close":[1.5]}]}}],"error":null}}'
        ),  # a close is missing
        (
            b'{"chart":{"result":[{"meta":{"currency":"USD","gmtoffset":0},"timestamp":["x"],'
            b'"indicators":{"quote":[{"close":[1.5]}]}}],"error":null}}'
        ),
        (
            b'{"chart":{"result":[{"meta":{"currency":"USD","gmtoffset":0},"timestamp":[1],'
            b'"indicators":{"quote":[{"close":["x"]}]}}],"error":null}}'
        ),
    ],
)
def test_an_answer_in_another_form_is_an_error(answer: bytes) -> None:
    with pytest.raises(PriceError, match="WIDG: the price source"):
        yahoo(answer)[0].history("WIDG", date(2025, 9, 1), date(2025, 9, 2))


def test_an_answer_without_any_day_is_an_empty_history() -> None:
    answer = (
        b'{"chart":{"result":[{"meta":{"currency":"USD","gmtoffset":0},'
        b'"indicators":{"quote":[{}]}}],"error":null}}'
    )
    history = yahoo(answer)[0].history("WIDG", date(2025, 9, 1), date(2025, 9, 2))
    assert history == History("USD", ())


@pytest.mark.parametrize(("numerator", "denominator"), [("1.5", "1"), ("0", "1"), ("3", "-1")])
def test_a_split_that_is_not_in_whole_shares_is_refused(numerator: str, denominator: str) -> None:
    chart = json.loads(CHART)
    split = chart["chart"]["result"][0]["events"]["splits"]["1757511000"]
    split["numerator"], split["denominator"] = float(numerator), float(denominator)
    with pytest.raises(PriceError, match="WIDG: cannot store a split"):
        yahoo(json.dumps(chart).encode())[0].history("WIDG", date(2025, 9, 1), date(2025, 9, 30))


def test_a_reverse_split_is_undone_too() -> None:
    chart = json.loads(CHART)
    split = chart["chart"]["result"][0]["events"]["splits"]["1757511000"]
    split["numerator"], split["denominator"] = 1.0, 10.0
    history = yahoo(json.dumps(chart).encode())[0].history(
        "WIDG", date(2025, 9, 8), date(2025, 9, 8)
    )
    assert history.closes == ((date(2025, 9, 8), D("5.01275")),)
    assert history.splits == (Split(date(2025, 9, 10), 1, 10),)


def test_an_isin_is_found_under_the_first_symbol_listed() -> None:
    source, recorded = yahoo(SEARCH)
    assert source.find("CH0000000001") == "0P0000WIDG.SW"
    assert parse_qs(urlsplit(recorded.asked[0]).query)["q"] == ["CH0000000001"]
    assert urlsplit(recorded.asked[0]).path == "/v1/finance/search"


def test_an_isin_the_source_does_not_know_is_not_found() -> None:
    assert yahoo(b'{"quotes":[]}')[0].find("CH0000000001") is None


@pytest.mark.parametrize("answer", [b"[]", b'{"quotes":[{}]}', b"not json"])
def test_a_search_answer_in_another_form_is_an_error(answer: bytes) -> None:
    with pytest.raises(PriceError, match="CH0000000001: the price source"):
        yahoo(answer)[0].find("CH0000000001")


def test_closes_keep_the_digits_a_single_precision_float_can_be_trusted_for() -> None:
    assert str(significant(D("1396.1800537109375"))) == "1396.18"
    assert str(significant(D("0.9400799870491028"))) == "0.94008"
    assert str(significant(D("0.0000123456789"))) == "0.00001234568"
    assert str(significant(D("123456789.5"))) == "123456800"
    assert str(significant(D(200))) == "200"
    assert significant(D(0)) == 0


# ---------------------------------------------------------------- the connection itself


class Answer(BytesIO):
    def __enter__(self) -> Self:
        return self


def test_the_default_fetch_asks_over_https_and_reads_the_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[tuple[str, float]] = []

    def urlopen(request: urllib.request.Request, timeout: float) -> Answer:
        assert request.get_header("User-agent")
        asked.append((request.full_url, timeout))
        return Answer(CHART)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    history = Yahoo(today=lambda: TODAY).history("WIDG", date(2025, 9, 8), date(2025, 9, 8))
    assert history.closes == ((date(2025, 9, 8), D("200.51")),)
    [(url, timeout)] = asked
    assert url.startswith("https://query1.finance.yahoo.com/v8/finance/chart/WIDG?")
    assert timeout > 0


def test_a_refusal_is_read_like_an_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    body = b'{"chart":{"result":null,"error":{"code":"Not Found","description":"No data found"}}}'

    def urlopen(request: urllib.request.Request, *, timeout: float) -> Answer:
        assert timeout > 0
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", Message(), BytesIO(body))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(PriceError, match="NOPE: No data found"):
        Yahoo().history("NOPE", date(2025, 9, 1), date(2025, 9, 2))


def test_no_connection_is_an_error_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    def urlopen(_request: urllib.request.Request, *, timeout: float) -> Answer:
        assert timeout > 0
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(PriceError, match="no answer from the price source"):
        Yahoo().find("CH0000000001")


TREASURY = Path(__file__).parent / "fixtures" / "treasury"


def test_a_bill_matures_on_the_day_every_auction_of_it_names() -> None:
    recorded = Recorded((TREASURY / "reopened.json").read_bytes())
    assert TreasuryDirect(recorded).maturity("912797XX3") == date(2026, 11, 27)
    [url] = recorded.asked
    assert url.startswith("https://www.treasurydirect.gov/TA_WS/securities/search?")
    assert parse_qs(urlsplit(url).query) == {"cusip": ["912797XX3"], "format": ["json"]}


def test_a_bill_treasury_direct_does_not_know_has_no_maturity() -> None:
    assert TreasuryDirect(Recorded(b"[]")).maturity("912797XX3") is None
    other = b'[{"cusip": "912797YY2", "maturityDate": "2026-12-01T00:00:00"}]'
    assert TreasuryDirect(Recorded(other)).maturity("912797XX3") is None


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (b"<html>busy</html>", "did not answer in JSON"),
        (b'{"error": "no"}', "not in the expected form"),
        (b'[{"cusip": "912797XX3"}]', "not in the expected form"),
        (b'[{"cusip": "912797XX3", "maturityDate": "soon"}]', "not in the expected form"),
        (
            (
                b'[{"cusip": "912797XX3", "maturityDate": "2026-11-27T00:00:00"},'
                b' {"cusip": "912797XX3", "maturityDate": "2026-12-04T00:00:00"}]'
            ),
            "more than one maturity",
        ),
    ],
)
def test_an_answer_that_does_not_give_one_maturity_is_an_error(answer: bytes, message: str) -> None:
    with pytest.raises(PriceError, match=message):
        TreasuryDirect(Recorded(answer)).maturity("912797XX3")


# ---------------------------------------------------------------- keyless logo fetching

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
SVG_BYTES = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"></svg>'


class MappedLogoFetch:
    """Offline URL -> bytes | None | PriceError responder that records requested URLs."""

    def __init__(self, responses: dict[str, bytes | Exception]) -> None:
        self.responses = responses
        self.asked: list[str] = []

    def __call__(self, url: str) -> bytes | None:
        self.asked.append(url)
        answer = self.responses.get(url)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_keyless_logos_fetches_stock_png_and_strips_exchange_suffix() -> None:
    mapped = MappedLogoFetch(
        {
            "https://api.elbstream.com/logos/symbol/WIDG": PNG_BYTES,
        }
    )
    source = KeylessLogos(mapped)
    found = source.logo(LogoTarget("WIDG.SW", name="Widget AG", type="stock"))
    assert found == FetchedLogo(PNG_BYTES, "elbstream")
    assert mapped.asked == [
        "https://api.elbstream.com/logos/symbol/WIDG.SW",
        "https://api.elbstream.com/logos/symbol/WIDG",
    ]


def test_keyless_logos_tries_isin_before_ticker_and_skips_morningstar_fund_ids() -> None:
    mapped = MappedLogoFetch(
        {
            "https://api.elbstream.com/logos/isin/CH0000000001": SVG_BYTES,
        }
    )
    source = KeylessLogos(mapped)
    found = source.logo(
        LogoTarget(
            "CH0000000001", price_symbol="0P0000WIDG.SW", name="Swiss Equity Fund", type="fund"
        )
    )
    assert found == FetchedLogo(SVG_BYTES, "elbstream")
    assert mapped.asked == ["https://api.elbstream.com/logos/isin/CH0000000001"]

    # When ISIN misses on Elbstream and Parqet, a non-0P price_symbol is still tried.
    mapped2 = MappedLogoFetch(
        {
            "https://assets.parqet.com/logos/symbol/GADG": PNG_BYTES,
        }
    )
    found2 = KeylessLogos(mapped2).logo(
        LogoTarget("CH0000000002", price_symbol="GADG.DE", name="Gadget Corp", type="stock")
    )
    assert found2 == FetchedLogo(PNG_BYTES, "parqet")
    assert "https://api.elbstream.com/logos/isin/CH0000000002" in mapped2.asked
    assert "https://api.elbstream.com/logos/symbol/GADG.DE" in mapped2.asked
    assert "https://assets.parqet.com/logos/symbol/GADG" in mapped2.asked


@pytest.mark.parametrize(
    ("name", "expected_symbol"),
    [
        ("Vanguard FTSE All-World UCITS ETF", "VTI"),
        ("iShares Core MSCI World UCITS ETF", "BLK"),
        ("BlackRock Global Index Fund", "BLK"),
        ("UBS ETF MSCI Switzerland", "UBS"),
        ("Xtrackers MSCI World Swap UCITS ETF", "DWS"),
        ("DWS Top Dividende Fund", "DWS"),
        ("Amundi Prime Global UCITS ETF", "AMUN"),
        ("Invesco QQQ Trust", "IVZ"),
        ("SPDR S&P 500 UCITS ETF", "STT"),
        ("State Street Global Equity Index", "STT"),
        ("Fidelity Global Quality Income ETF", "ONEQ"),
        ("Schwab US Dividend Equity ETF", "SCHW"),
        ("Finpension Global 100 Strategy", "FINPENSION"),
    ],
)
def test_keyless_logos_falls_back_to_issuer_for_etfs_and_funds(
    name: str, expected_symbol: str
) -> None:
    mapped = MappedLogoFetch(
        {f"https://api.elbstream.com/logos/symbol/{expected_symbol}": SVG_BYTES}
    )
    found = KeylessLogos(mapped).logo(LogoTarget("ZZ99", name=name, type="etf"))
    assert found == FetchedLogo(SVG_BYTES, "elbstream")
    assert mapped.asked[-1] == f"https://api.elbstream.com/logos/symbol/{expected_symbol}"


def test_keyless_logos_does_not_apply_issuer_fallback_to_stocks() -> None:
    mapped = MappedLogoFetch({"https://api.elbstream.com/logos/symbol/VTI": SVG_BYTES})
    target = LogoTarget("ZZ99", name="Vanguard Bakery AG", type="stock")
    assert KeylessLogos(mapped).logo(target) is None
    unknown_etf = LogoTarget("ZZ99", name="Local Niche Index ETF", type="etf")
    assert KeylessLogos(mapped).logo(unknown_etf) is None


@pytest.mark.parametrize(
    "bad_payload",
    [
        b"",
        b"<html>not a logo</html>",
        b"\xff\xfe\xfd",
        PNG_BYTES + b"\x00" * 262144,
    ],
)
def test_keyless_logos_ignores_invalid_or_oversized_payloads_and_falls_through(
    bad_payload: bytes,
) -> None:
    mapped = MappedLogoFetch(
        {
            "https://api.elbstream.com/logos/symbol/WIDG": bad_payload,
            "https://assets.parqet.com/logos/symbol/WIDG": PNG_BYTES,
        }
    )
    found = KeylessLogos(mapped).logo(LogoTarget("WIDG", type="stock"))
    assert found == FetchedLogo(PNG_BYTES, "parqet")

    # When every provider returns invalid data, returns None.
    all_bad = MappedLogoFetch(
        {
            "https://api.elbstream.com/logos/symbol/WIDG": bad_payload,
            "https://assets.parqet.com/logos/symbol/WIDG": bad_payload,
        }
    )
    assert KeylessLogos(all_bad).logo(LogoTarget("WIDG", type="stock")) is None


def test_keyless_logos_handles_provider_errors_and_blank_symbols() -> None:
    assert KeylessLogos(MappedLogoFetch({})).logo(LogoTarget("   ")) is None

    # Primary provider error falls through to fallback provider when available.
    fallback_ok = MappedLogoFetch(
        {
            "https://api.elbstream.com/logos/symbol/WIDG": PriceError("HTTP 503"),
            "https://assets.parqet.com/logos/symbol/WIDG": SVG_BYTES,
        }
    )
    assert KeylessLogos(fallback_ok).logo(LogoTarget("WIDG", type="stock")) == FetchedLogo(
        SVG_BYTES, "parqet"
    )

    # When all providers fail with PriceError, the error propagates.
    all_fail = MappedLogoFetch(
        {
            "https://api.elbstream.com/logos/symbol/WIDG": PriceError("HTTP 503"),
            "https://assets.parqet.com/logos/symbol/WIDG": PriceError("timed out"),
        }
    )
    with pytest.raises(PriceError, match="timed out"):
        KeylessLogos(all_fail).logo(LogoTarget("WIDG", type="stock"))

    # Issuer fallback also propagates PriceError when direct lookup missed.
    issuer_fail = MappedLogoFetch(
        {
            "https://api.elbstream.com/logos/symbol/VTI": PriceError("rate limited"),
            "https://assets.parqet.com/logos/symbol/VTI": PriceError("rate limited"),
        }
    )
    with pytest.raises(PriceError, match="rate limited"):
        KeylessLogos(issuer_fail).logo(LogoTarget("ZZ99", name="Vanguard World ETF", type="etf"))


def test_default_logo_fetch_handles_200_404_5xx_and_network_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def ok_open(request: urllib.request.Request, *, timeout: float) -> Answer:
        assert request.get_header("User-agent")
        assert timeout > 0
        return Answer(PNG_BYTES)

    monkeypatch.setattr(urllib.request, "urlopen", ok_open)
    assert KeylessLogos().logo(LogoTarget("WIDG", type="stock")) == FetchedLogo(
        PNG_BYTES, "elbstream"
    )

    def not_found_open(request: urllib.request.Request, *, timeout: float) -> Answer:
        assert timeout > 0
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", Message(), BytesIO(b""))

    monkeypatch.setattr(urllib.request, "urlopen", not_found_open)
    assert KeylessLogos().logo(LogoTarget("WIDG", type="stock")) is None

    def server_error_open(request: urllib.request.Request, *, timeout: float) -> Answer:
        assert timeout > 0
        raise urllib.error.HTTPError(request.full_url, 503, "Busy", Message(), BytesIO(b""))

    monkeypatch.setattr(urllib.request, "urlopen", server_error_open)
    with pytest.raises(PriceError, match="HTTP 503"):
        KeylessLogos().logo(LogoTarget("WIDG", type="stock"))

    def down_open(_request: urllib.request.Request, *, timeout: float) -> Answer:
        assert timeout > 0
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", down_open)
    with pytest.raises(PriceError, match="no answer from the logo source"):
        KeylessLogos().logo(LogoTarget("WIDG", type="stock"))
