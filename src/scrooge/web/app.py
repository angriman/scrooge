"""The web app: JSON API and built SvelteKit frontend over the database, for this machine only
unless a password is set (D18).

Every page and read route opens the database read-only; nothing is loaded from another site,
and a CSP header tells the browser so.

With a password (`web/auth.py`) every route but `/login` and `/static/` wants a signed-in
browser, and only then may the app be reached under other names than this machine's.

Over a copy of the database (`read_only`) nothing opens it to write: mutating API endpoints
return 403 and only sign-in and sign-out remain.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import html
import io
import re
import secrets
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.convertors import Convertor, register_url_convertor
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from scrooge import (
    backups,
    categories,
    classification,
    configfile,
    importing,
    months,
    networth,
    query,
    staging,
)
from scrooge import build as build_
from scrooge.prices import LogoSource, MaturitySource, PriceSource
from scrooge.storage import db, originals, store
from scrooge.web import api, auth, cache, forms, refresher, settings_api, wire

HOST = "127.0.0.1"  # where the app is served unless `scrooge.yaml` names another address
_HOSTS = (HOST, "localhost")
_SESSION = "scrooge_session"  # the cookie of a signed-in browser
# A logo opened on its own runs nothing and loads nothing: an SVG may hold a script.
_LOGO_HEADERS = {
    "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    "cache-control": "private, max-age=86400",
}
_STATIC = "/static/"  # with `/login`, all a browser that is not signed in may ask for
_APP = "/app"  # where the frontend is served, with the headers it needs
_API = "/api/"  # the JSON API (`web/api.py`): not signed in, it is told so, not sent on
# The frontend built by `make web` from frontend/ (git-ignored): `serve` gives it to
# `create_app`, at /app.
SPA = Path(__file__).parent / "spa"
# Hashed assets under /app/_app/immutable/ get a new name on every build, so browsers may keep
# them for a year; the shell's inline script hash goes into the CSP on startup, so browsers must
# revalidate it.
_IMMUTABLE_HEADERS = {"cache-control": "public, max-age=31536000, immutable"}
_SHELL_HEADERS = {"cache-control": "no-cache"}
_INLINE = re.compile(r"<script>(.*?)</script>", re.DOTALL)  # a script written in a page
_HERE = Path(__file__).parent
_HEADERS = {
    "content-security-policy": "default-src 'self'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
}
_CSV = (
    "date",
    "booking_date",
    "owner",
    "account",
    "amount",
    "currency",
    "kind",
    "category",
    "category_parent",
    "counterparty",
    "description",
    "counterparty_owner",
    "id",
)
_CSV_CATEGORY = ("category", "category_parent")  # keys, written by their labels
_CSV_TEXT = ("counterparty", "description")  # words of the statement, not the app's own
_FORMULA = ("=", "+", "-", "@", "\t", "\r")
_DIGITS = 18  # an id has no more: SQLite's integers hold 19, Python reads far more


class _IdConvertor(Convertor[int]):
    """`{number:id}`: a stored id. Longer than any the database holds is no route, so a
    page is not found, and the number is never read as an integer."""

    regex = rf"[0-9]{{1,{_DIGITS}}}"

    def convert(self, value: str) -> int:
        return int(value)

    def to_string(self, value: int) -> str:
        return str(value)


register_url_convertor("id", _IdConvertor())


class _OwnAssetsOnly:
    """Adds the headers that keep a page from loading or sending anything elsewhere: those of
    the frontend under /app, `_HEADERS` everywhere else."""

    def __init__(self, app: ASGIApp, headers: Mapping[str, str]) -> None:
        self.app = app
        self.pages = [(k.encode(), v.encode()) for k, v in _HEADERS.items()]
        self.frontend = [(k.encode(), v.encode()) for k, v in headers.items()]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        headers = self.frontend if path == _APP or path.startswith(f"{_APP}/") else self.pages

        async def add_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] += headers
            await send(message)

        await self.app(scope, receive, add_headers)


class _SignedInOnly:
    """Sends a browser that is not signed in to the page that asks for the password."""

    def __init__(
        self, app: ASGIApp, access: auth.Access | None, clock: Callable[[], datetime]
    ) -> None:
        self.app = app
        self.access = access
        self.clock = clock

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.access is None or scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        path = request.url.path
        session = request.cookies.get(_SESSION, "")
        known = self.access.known(session, self.clock())
        if known or path == "/login" or path.startswith(_STATIC):
            await self.app(scope, receive, send)
            return
        response: Response
        if path.startswith(_API):
            response = JSONResponse({"errors": ["Sign in first."]}, 401)
        elif request.method in ("GET", "HEAD"):
            asked = path + (f"?{request.url.query}" if request.url.query else "")
            response = RedirectResponse(f"/login?next={quote(asked, safe='')}", 303)
        else:
            response = PlainTextResponse("sign in first\n", status_code=401)
        await response(scope, receive, send)


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class Rules:
    """Where a remembered choice of category is saved as a rule (plan 5.4)."""

    shared: Path  # the rules both people share; each person's own file sits next to it
    people: staging.People  # what recognises each person as a counterparty

    def of(self, owner: str) -> staging.Remember:
        everyone = [pattern for patterns in self.people.values() for pattern in patterns]
        others = [p for name, patterns in self.people.items() if name != owner for p in patterns]
        own = (
            self.shared
            if len(self.people) <= 1
            else classification.personal_file(self.shared, owner)
        )
        return staging.Remember(self.shared, own, everyone, others)


@asynccontextmanager
async def _lifespan(app: Starlette) -> AsyncIterator[None]:
    async with app.state.refresher.lifespan(app):
        yield


def create_app(  # noqa: PLR0913  # the database, a clock, and one argument per key of `serve`
    database: Path,
    clock: Callable[[], datetime] = _utc_now,
    rules: Rules | None = None,
    *,
    imports: importing.Setup | None = None,
    names: Sequence[str] = (),
    password: str = "",
    read_only: bool = False,
    maturities: MaturitySource | None = None,
    price_source: PriceSource | None = None,
    logo_source: LogoSource | None = None,
    currency: str = networth.DEFAULT_CURRENCY,
    currencies: Sequence[str] = networth.DEFAULT_COLUMNS,
    frozen: Sequence[networth.FrozenAccount] = (),
    benchmarks: Sequence[str] = (),
    config_path: Path | None = None,
    instruments_path: Path | None = None,
    ui: configfile.UIPreferences | None = None,
    prices_config: configfile.PricesConfig | None = None,
    background_refresh: bool = True,
    default_owner: str = "",
    spa: Path | None = None,
    build: build_.Info | None = None,
) -> Starlette:
    """The app over `database`, whose schema is already up to date.

    Without `rules` a category can only be chosen for the rows shown, not remembered.
    `imports` is what an import reads besides the statements: with it `/api/import` accepts
    uploads, unless the database is a copy.
    `password` is the digest `auth.digest` wrote: with it every route wants a signed-in
    browser. `names` are what other devices call this machine; without a password there
    are no other devices, so they are refused (D18). `read_only` is for a copy of the
    database, which may lie where nothing can be written: mutating endpoints return 403.
    `maturities` is where `/api/import/maturities` looks up the T-bills an import stopped on:
    the one thing an import asks the network for (decided 2026-11-03).
    `currency` is what the figures are shown in until another is chosen.
    `currencies` are those the month-end table of net worth shows side by side.
    `frozen` names the accounts whose money cannot be reached (a rent deposit): with the
    pensions, net worth sets them apart from what is liquid.
    `benchmarks` are the symbols of what the investments' returns are set beside.
    `spa` is the folder of the frontend built from frontend/, served at /app: every address
    there that is not one of its files is its page.
    `build` is the version, short git SHA, and build date exposed by `/api/session`; resolved
    once at startup from `scrooge.build.current()` when omitted.
    """
    if names and not password:
        msg = "the app is not served under other names without a password"
        raise ValueError(msg)
    access = auth.Access(password) if password else None
    hosts = (*_HOSTS, *names)
    shell = _shell(spa) if spa is not None else None

    app = Starlette(
        routes=[
            Route("/", _root, name="root"),
            Route("/statements/{number:id}/original", _original, name="original"),
            Route("/system/backups/{filename}", _backup_download, name="system_backup"),
            Route("/logos/{symbol}", _logo, name="logo"),
            Route("/transactions.csv", _transactions_csv, name="transactions_csv"),
            Route("/login", _login_page, name="login"),
            Route("/login", _login, methods=["POST"]),
            Route("/logout", _logout, methods=["POST"], name="logout"),
            Mount("/static", StaticFiles(directory=_HERE / "static"), name="static"),
            Mount(f"{_API}settings", routes=settings_api.routes),  # before the rest of /api
            Mount(_API.rstrip("/"), routes=api.routes),
            Route("/app", _spa),
            Route("/app/{path:path}", _spa, name="spa"),
        ],
        middleware=[
            # A page of another site cannot reach the app under a name of its own.
            Middleware(TrustedHostMiddleware, allowed_hosts=list(hosts)),
            Middleware(_OwnAssetsOnly, headers=_headers(shell)),
            Middleware(_SignedInOnly, access=access, clock=clock),
            Middleware(GZipMiddleware, minimum_size=500),
        ],
        exception_handlers={
            query.QueryError: _unknown_name,
            staging.NothingStagedError: _unknown_name,
        },
        lifespan=_lifespan,
    )
    app.state.database = database
    app.state.clock = clock
    app.state.rules = rules
    app.state.imports = None if read_only else imports
    app.state.doctor_setup = imports
    # The category of the rows no rule matched, which wait there to be given one; "": none.
    app.state.unmatched = "" if imports is None else imports.unmatched
    app.state.maturities = maturities
    app.state.price_source = price_source
    app.state.logo_source = logo_source
    app.state.currency = currency
    app.state.currencies = tuple(currencies)
    app.state.frozen = tuple(frozen)
    app.state.benchmarks = tuple(benchmarks)
    app.state.config_path = config_path
    app.state.instruments_path = (
        instruments_path
        if instruments_path is not None
        else (None if imports is None else imports.instruments)
    )
    app.state.account_labels = dict(imports.labels) if imports is not None else {}
    app.state.ui = configfile.UIPreferences() if ui is None else ui
    app.state.prices_config = configfile.PricesConfig() if prices_config is None else prices_config
    app.state.default_owner = default_owner
    app.state.held = {}
    app.state.cache = cache.ReadCache()
    app.state.access = access
    app.state.read_only = read_only
    app.state.hosts = hosts
    app.state.spa = spa
    app.state.shell = shell
    app.state.build = build_.current() if build is None else build
    # Sent back by every mutating request: a page of another site cannot read it, so it
    # cannot make the browser change anything here.
    app.state.token = secrets.token_urlsafe(32)
    market_refresher = refresher.MarketRefresher(app, enabled=background_refresh and not read_only)
    app.state.refresher = market_refresher
    return app


def _shell(spa: Path) -> bytes | None:
    """The page of the frontend at /app, None until it is built."""
    page = spa / "index.html"
    return page.read_bytes() if page.is_file() else None


def _headers(shell: bytes | None) -> dict[str, str]:
    """The headers of the frontend at /app: `_HEADERS`, letting the scripts of `shell` run.
    Its page starts itself with one written in it, which the policy allows by its digest and
    nothing else written in a page. Its elements carry style attributes (where a chart places a
    mark, where a menu opens), which it allows too; a stylesheet still comes only from here.
    Every other route keeps `_HEADERS`."""
    if shell is None:
        return _HEADERS
    digests = [
        "'sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() + "'"
        for script in _INLINE.findall(shell.decode())
    ]
    if not digests:
        return _HEADERS
    policy = (
        f"default-src 'self'; script-src 'self' {' '.join(digests)}; "
        "style-src 'self'; style-src-attr 'unsafe-inline'; frame-ancestors 'none'"
    )
    return {**_HEADERS, "content-security-policy": policy}


def _root(request: Request) -> Response:
    """Send visitors at `/` straight to the frontend at `/app`, keeping any query string."""
    target = f"{_APP}?{request.url.query}" if request.url.query else _APP
    return RedirectResponse(target, 303)


def _spa(request: Request) -> Response:
    """A file of the frontend, or its page for any other address under /app."""
    state = request.app.state
    if state.spa is None or state.shell is None:
        msg = "The frontend at /app is not built: run 'make web'.\n"
        return PlainTextResponse(msg, status_code=404)
    asked = request.path_params.get("path", "")
    root = state.spa.resolve()
    found = (root / asked).resolve()
    if asked and found.is_relative_to(root) and found.is_file():
        if found == root / "index.html":
            return HTMLResponse(state.shell, headers=_SHELL_HEADERS)
        immutable = found.is_relative_to(root / "_app" / "immutable")
        return FileResponse(found, headers=_IMMUTABLE_HEADERS if immutable else None)
    return HTMLResponse(state.shell, headers=_SHELL_HEADERS)


def _original(request: Request) -> Response:
    """The statement file as it was imported, under the name it came with."""
    with db.reading(request.app.state.database) as conn:
        statement = months.statement(conn, request.path_params["number"])
    if statement is None:
        raise HTTPException(404)
    folder = originals.folder_of(request.app.state.database)
    original = originals.find(folder, statement.sha256, statement.filename)
    if original is None:
        raise HTTPException(404)
    name = Path(statement.filename).name
    return FileResponse(original, filename=name, media_type="application/octet-stream")


def _backup_download(request: Request) -> Response:
    """A verified backup file from `backups/`, matched strictly against `backups.found`."""
    state = request.app.state
    if state.read_only:
        raise HTTPException(403)
    asked = request.path_params["filename"]
    available = {path.name: path for path in backups.found(state.database).values()}
    found = available.get(asked)
    if found is None:
        raise HTTPException(404)
    return FileResponse(found, filename=found.name, media_type="application/vnd.sqlite3")


def _logo(request: Request) -> Response:
    """The logo of a symbol, as it was kept: the image and nothing else."""
    with db.reading(request.app.state.database) as conn:
        logo = store.logo(conn, request.path_params["symbol"])
    if logo is None:
        raise HTTPException(404)
    return Response(logo.image, media_type=logo.media_type, headers=_LOGO_HEADERS)


def _csv_cell(column: str, value: object) -> object:
    """A spreadsheet runs a cell of statement text that begins like a formula (the payer
    types the reference), so one quote before it keeps it text; amounts stay numbers."""
    if column in _CSV_TEXT and isinstance(value, str) and value.startswith(_FORMULA):
        return "'" + value
    return value


def _csv_value(row: query.Row, column: str, label: categories.Labels) -> object:
    """A row's value in `column`, a category by its label, as people read it."""
    value = getattr(row, column)
    return label(value) if column in _CSV_CATEGORY and value else value


def _transactions_csv(request: Request) -> Response:
    """Every row matching the filter, with its exact amount."""
    parsed = forms.transactions_filter(request.query_params)
    if parsed.errors:
        return PlainTextResponse("\n".join(parsed.errors) + "\n", status_code=400)
    with db.reading(request.app.state.database) as conn:
        rows = query.run(
            conn, parsed.wanted, known_owners=api.configured_owners(request.app.state)
        ).rows
        label = store.category_labels(conn, language=api.language_of(request))
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(_CSV)
    writer.writerows(
        [_csv_cell(column, _csv_value(row, column, label)) for column in _CSV] for row in rows
    )
    headers = {"content-disposition": 'attachment; filename="transactions.csv"'}
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8", headers=headers)


async def _sent(request: Request) -> dict[str, list[str]]:
    """The fields of a form post, each with all its values; anything else is refused."""
    _own_origin(request)
    try:
        body = (await request.body()).decode()
    except UnicodeDecodeError:
        raise HTTPException(400) from None
    fields = parse_qs(body, keep_blank_values=True)
    _own_token(request, fields.get("token", [""])[-1])
    return fields


def _own_origin(request: Request) -> None:
    # These pages ask for no referrer, so the browser says `Origin: null` for their own forms:
    # that says nothing either way, and the token is what decides.
    origin = request.headers.get("origin", "null")
    if origin != "null" and urlsplit(origin).hostname not in request.app.state.hosts:
        raise HTTPException(403)


def _own_token(request: Request, sent: str) -> None:
    # bytes: any text can be compared
    if not secrets.compare_digest(sent.encode(), request.app.state.token.encode()):
        raise HTTPException(403)


def _next(asked: str) -> str:
    """Where to go once signed in: a page of this app, never an address elsewhere."""
    return asked if asked.startswith("/") and not asked.startswith(("//", "/\\")) else _APP


def _login_html(token: str, then: str, error: str) -> str:
    alert = f'\n    <p class="error" role="alert">{html.escape(error)}</p>' if error else ""
    escaped_token = html.escape(token, quote=True)
    escaped_next = html.escape(then, quote=True)
    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <meta name="darkreader-lock">\n'
        "  <title>Sign in · Scrooge</title>\n"
        '  <link rel="icon" href="/static/icons/icon-32.png" sizes="32x32" type="image/png">\n'
        '  <link rel="icon" href="/static/icons/icon.svg" type="image/svg+xml">\n'
        '  <link rel="apple-touch-icon" href="/static/icons/apple-touch-icon.png">\n'
        '  <link rel="stylesheet" href="/static/login.css">\n'
        "</head>\n"
        "<body>\n"
        "  <main>\n"
        '    <div class="brand" translate="no">'
        '<img src="/static/icons/icon.svg" alt="" width="24" height="24">'
        "<span>scrooge</span></div>\n"
        f"    <h1>Sign in</h1>{alert}\n"
        '    <form method="post" action="/login" class="login">\n'
        f'      <input type="hidden" name="token" value="{escaped_token}">\n'
        f'      <input type="hidden" name="next" value="{escaped_next}">\n'
        '      <label>Password <input type="password" name="password"'
        ' autocomplete="current-password" required autofocus></label>\n'
        "      <button>Sign in</button>\n"
        "    </form>\n"
        "  </main>\n"
        "</body>\n"
        "</html>\n"
    )


def _login_form(request: Request, then: str, error: str = "", status: int = 200) -> Response:
    if request.app.state.access is None:
        raise HTTPException(404)
    page = _login_html(request.app.state.token, _next(then), error)
    return HTMLResponse(page, status_code=status)


def _login_page(request: Request) -> Response:
    return _login_form(request, request.query_params.get("next", _APP))


async def _login(request: Request) -> Response:
    fields = await _sent(request)
    state = request.app.state
    then = fields.get("next", [_APP])[-1]
    if state.access is None:
        raise HTTPException(404)
    password = fields.get("password", [""])[-1]
    try:
        # Off the event loop: working a digest out takes a moment, on purpose.
        session = await run_in_threadpool(state.access.enter, password, state.clock())
    except auth.TooSoonError as exc:
        return _login_form(request, then, wire.sentence(exc), 429)
    if session is None:
        return _login_form(request, then, "That is not the password.", 401)
    response = RedirectResponse(_next(then), 303)
    response.set_cookie(
        _SESSION,
        session,
        max_age=int(auth.LIFETIME.total_seconds()),
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return response


async def _logout(request: Request) -> Response:
    await _sent(request)
    access = request.app.state.access
    if access is None:
        raise HTTPException(404)
    access.leave(request.cookies.get(_SESSION, ""))
    response = RedirectResponse("/login", 303)
    response.delete_cookie(_SESSION)
    return response


def _unknown_name(request: Request, exc: Exception) -> Response:
    if request.url.path.startswith(_API):
        return JSONResponse({"errors": [wire.sentence(exc)]}, 404)
    return PlainTextResponse(f"{exc}\n", status_code=404)
