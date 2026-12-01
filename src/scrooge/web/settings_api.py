"""The JSON of the settings page of the app (`/api/settings`): the rules every import applies
and the categories, to see and to change (`settings.py`).

The lists are read like every other route of `web/api.py`; what changes something is refused
like every change there: from another site, without the token of these pages, or on a copy of
the database. Trying a pattern changes nothing, but runs what the address says: it too wants
the token (`X-Token`), so that no other site can make a browser run one, and is allowed on a
copy. Without the place of the rules (`create_app`'s `rules`) there is nothing to show or
change but the built-in categories.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import State
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from scrooge import categories, configfile, networth, query, settings, staging, yamlfiles
from scrooge.errors import ConfigError
from scrooge.storage import db, store
from scrooge.web import wire
from scrooge.web.api import _origin_and_token, _refused, _sent, language_of, logos

# What a change refused answers: what was asked cannot be done as it is.
_REFUSED = (settings.SettingsError, staging.StagingError, ConfigError)


def _shared(request: Request) -> list[Path]:
    """The rules both people share, first wins; none without a place for rules."""
    state = request.app.state
    if state.rules is None:
        return []
    return list(state.imports.rules) if state.imports is not None else [state.rules.shared]


def _people(request: Request) -> list[str]:
    rules = request.app.state.rules
    return [] if rules is None else list(rules.people)


def _categories_file(request: Request) -> Path | None:
    rules = request.app.state.rules
    return None if rules is None else rules.shared.with_name(categories.FILE)


def _editable(request: Request) -> bool:
    state = request.app.state
    return state.rules is not None and not state.read_only


def _rules(request: Request) -> Response:
    """Every rule `owner`'s imports try (everyone's without it), in the order they are tried,
    with how many committed rows each would match on its own; and the categories a rule can
    give."""
    people = _people(request)
    owner = request.query_params.get("owner") or None
    if owner is not None and owner not in people:
        return _refused((f"{owner} is nobody the config names.",))
    shared = _shared(request)
    files = settings.rule_files(shared, people, owner) if shared else []
    with db.reading(request.app.state.database) as conn:
        listed, problems = settings.rules(conn, files, owner)
        found = query.choices(conn, language=language_of(request))
    return JSONResponse(
        {
            "people": people,
            "files": [{"key": file.key, "owner": file.owner} for file in files],
            "rules": [wire.listed_rule(rule, found.label) for rule in listed],
            "leaves": wire.choices(found)["leaves"],
            "editable": _editable(request),
            "errors": [wire.sentence(ConfigError(problem)) for problem in problems],
        }
    )


def _test(request: Request) -> Response:
    """The committed rows of `owner` (of everyone) that the pattern `match` matches in
    `direction`, newest first, as a rule with it would: nothing is saved. Tried for a while
    (`settings.BUDGET`); what time left untried is said in `errors`."""
    _origin_and_token(request, request.headers.get("x-token", ""))
    params = request.query_params
    owner = params.get("owner") or None
    if owner is not None and owner not in _people(request):
        return _refused((f"{owner} is nobody the config names.",))
    with db.reading(request.app.state.database) as conn:
        try:
            tried = settings.try_pattern(
                conn,
                params.get("match", ""),
                direction=params.get("direction", ""),
                owner=owner,
                budget=settings.BUDGET,
            )
        except settings.SettingsError as exc:
            return _refused((wire.sentence(exc),))
        label = store.category_labels(conn, language=language_of(request))
    cut = f"It took too long: only the {tried.tried} newest rows were tried."
    return JSONResponse(
        {
            "count": tried.count,
            "rows": [wire.transaction(row, None, label) for row in tried.rows],
            "errors": [] if tried.complete else [cut],
        }
    )


class _UnreadableError(Exception):
    """What was sent is not what the route takes; the message says what it takes."""


async def _change(request: Request, act: Callable[[dict[str, object]], object]) -> Response:
    """Make a change of the settings page with what was sent, once it is known to come from
    these pages: `act` returns what the answer adds to `errors`."""
    sent = await _sent(request)
    if request.app.state.rules is None:  # nowhere to write it down
        raise HTTPException(404)
    if sent is None:
        return _refused(("Send the change as JSON.",))
    try:
        done = await run_in_threadpool(act, sent)
    except _UnreadableError as exc:
        return _refused((str(exc),))
    except _REFUSED as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    except sqlite3.IntegrityError:
        return JSONResponse({"errors": ["The database already has a category of that name."]}, 409)
    return JSONResponse({**(done if isinstance(done, dict) else {}), "errors": []})


def _text(sent: dict[str, object], name: str) -> str:
    value = sent.get(name, "")
    if not isinstance(value, str):
        msg = f"Send '{name}' as text."
        raise _UnreadableError(msg)
    return value


def _file(request: Request, key: str) -> settings.RulesFile:
    """The configured rules file named `key`, or an error when none has that key."""
    files = settings.rule_files(_shared(request), _people(request), None)
    found = next((file for file in files if file.key == key), None)
    if found is None:
        msg = f"There is no rules file {key or 'named'} here."
        raise _UnreadableError(msg)
    return found


def _seen(request: Request, sent: dict[str, object]) -> settings.Seen:
    """The rule a change is about: its file, its place there, and its lines as shown."""
    file = _file(request, _text(sent, "file"))
    position = sent.get("position")
    if not isinstance(position, int) or isinstance(position, bool):
        msg = "Send the place of the rule in its file as a number."
        raise _UnreadableError(msg)
    return settings.Seen(file.path, position, _text(sent, "version"))


async def _edit_rule(request: Request) -> Response:
    """Give a rule another pattern, category or direction: `{"file", "position", "version",
    "match", "category", "direction"}`."""

    def act(sent: dict[str, object]) -> None:
        settings.edit_rule(
            _seen(request, sent),
            match=_text(sent, "match"),
            category=_text(sent, "category"),
            direction=_text(sent, "direction"),
            categories_file=_categories_file(request),
        )

    return await _change(request, act)


async def _remove_rule(request: Request) -> Response:
    """Take a rule out of its file: `{"file", "position", "version"}`."""

    def act(sent: dict[str, object]) -> None:
        settings.remove_rule(_seen(request, sent), _categories_file(request))

    return await _change(request, act)


async def _move_rule(request: Request) -> Response:
    """Move a rule one place up (`"by": -1`) or down (1) in its file, past the rule there as
    the page showed it (`"beside"`, its `version`)."""

    def act(sent: dict[str, object]) -> None:
        by = sent.get("by")
        steps = by if isinstance(by, int) and not isinstance(by, bool) else 0
        beside = _text(sent, "beside")
        settings.move_rule(_seen(request, sent), steps, beside, _categories_file(request))

    return await _change(request, act)


async def _move_rule_file(request: Request) -> Response:
    """Move a rule to another rules file: `{"file", "position", "version", "to"}`. Moving to
    the shared rules puts it first so it comes ahead of catch-all rules; moving to a person's
    own rules puts it last, after their existing overrides and before the shared ones."""

    def act(sent: dict[str, object]) -> None:
        seen = _seen(request, sent)
        target = _file(request, _text(sent, "to"))
        settings.move_rule_to(
            seen,
            target.path,
            _categories_file(request),
            first=target.owner is None,
        )

    return await _change(request, act)


def _listed_categories(request: Request) -> Response:
    """The taxonomy and what `categories.yaml` adds, with the committed rows of each, and the
    top-level expense categories a new one can go under."""
    file = _categories_file(request)
    extras = categories.load(file) if file else ()
    language = language_of(request)
    label = categories.Labels.of(extras, language=language)
    with db.reading(request.app.state.database) as conn:
        listed = settings.listed_categories(conn, file, language=language)
    unmatched: str = request.app.state.unmatched
    return JSONResponse(
        {
            "categories": [wire.listed_category(category) for category in listed],
            "groups": [label(group) for group in categories.groups(extras)],
            "unmatched": label(categories.key(unmatched)) if unmatched else None,
            "editable": _editable(request),
            "unmatched_editable": _config_editable(request),
            "errors": [],
        }
    )


def _places(request: Request) -> settings.Places:
    state = request.app.state
    files = settings.rule_files(_shared(request), _people(request), None)
    return settings.Places(
        state.database,
        state.rules.shared.with_name(categories.FILE),
        [file.path for file in files],
        state.unmatched,
    )


def _writing(request: Request, act: Callable[[sqlite3.Connection], object]) -> object:
    conn = db.connect(request.app.state.database)
    try:
        return act(conn)
    finally:
        conn.close()


async def _add_category(request: Request) -> Response:
    """One more category: `{"name", "side", "group"}`, an expense (`expenses`) under `group`
    or a group of its own, or income (`income`)."""

    def act(sent: dict[str, object]) -> object:
        def add(conn: sqlite3.Connection) -> object:
            added = staging.add_category(
                conn,
                _places(request).categories_file,
                name=_text(sent, "name"),
                side=_text(sent, "side"),
                group=_text(sent, "group"),
            )
            return {"name": added.name}

        return _writing(request, add)

    return await _change(request, act)


def _rows_after(
    request: Request,
    change: Callable[..., int],
    fields: dict[str, str],
) -> Callable[[dict[str, object]], object]:
    """What a change of a category does with what was sent: `fields` maps each argument of
    `change` to the field it is sent in. The answer says how many rows it concerned."""

    def act(sent: dict[str, object]) -> object:
        given = {argument: _text(sent, field) for argument, field in fields.items()}

        def run(conn: sqlite3.Connection) -> object:
            rows = change(conn, _places(request), now=request.app.state.clock(), **given)
            return {"rows": rows}

        return _writing(request, run)

    return act


async def _rename_category(request: Request) -> Response:
    """Call an added category otherwise, on its rows and in its rules too: `{"name", "to"}`."""
    fields = {"name": "name", "to": "to"}
    return await _change(request, _rows_after(request, settings.rename_category, fields))


async def _merge_category(request: Request) -> Response:
    """Give the rows and rules of one category another: `{"name", "into"}`."""
    fields = {"name": "name", "into": "into"}
    return await _change(request, _rows_after(request, settings.merge_category, fields))


async def _move_category(request: Request) -> Response:
    """Put an added expense category under another top-level category: `{"name", "under"}`."""
    fields = {"name": "name", "under": "under"}
    return await _change(request, _rows_after(request, settings.move_category, fields))


async def _remove_category(request: Request) -> Response:
    """Take out an added category nothing gives: `{"name"}`."""

    def act(sent: dict[str, object]) -> object:
        return _writing(
            request,
            lambda conn: settings.remove_category(conn, _places(request), name=_text(sent, "name")),
        )

    return await _change(request, act)


def _config_editable(request: Request) -> bool:
    state = request.app.state
    return state.config_path is not None and not state.read_only


async def _change_config(
    request: Request, act: Callable[[dict[str, object], Path], object]
) -> Response:
    """Validate CSRF/read-only and config presence, then run `act(sent, config_path)`."""
    sent = await _sent(request)
    config_path: Path | None = request.app.state.config_path
    if config_path is None:
        raise HTTPException(404)
    if sent is None:
        return _refused(("Send the change as JSON.",))
    try:
        done = await run_in_threadpool(act, sent, config_path)
    except _UnreadableError as exc:
        return _refused((str(exc),))
    except _REFUSED as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return JSONResponse({**(done if isinstance(done, dict) else {}), "errors": []})


def _sync_people(
    state: State,
    people: dict[str, list[re.Pattern[str]]],
    default_owner: str | None = None,
) -> None:
    """Keep live `rules`, `imports`, and `default_owner` aligned under `yamlfiles.LOCK`."""
    if state.rules is not None:
        state.rules = replace(state.rules, people=people)
    if state.imports is not None:
        state.imports = replace(state.imports, people=people)
    if default_owner is not None:
        state.default_owner = default_owner


def _configured_people(
    request: Request,
) -> tuple[Mapping[str, Sequence[re.Pattern[str]]] | None, list[str]]:
    state = request.app.state
    if state.rules is not None:
        return state.rules.people, []
    if state.config_path is not None:
        try:
            return configfile.read_owners(state.config_path), []
        except ConfigError as exc:
            return None, [wire.sentence(exc)]
    return None, []


def _listed_people(request: Request) -> Response:
    """Every person in the config or database, with their counterparty patterns and accounts."""
    state = request.app.state
    patterns, errors = _configured_people(request)
    with db.reading(state.database) as conn:
        listed = settings.listed_people(conn, patterns)
    return JSONResponse(
        {
            "people": [wire.listed_person(person) for person in listed],
            "default_owner": state.default_owner or None,
            "editable": _config_editable(request),
            "errors": errors,
        }
    )


def _test_person_pattern(request: Request) -> Response:
    """Test a counterparty regex against committed rows and optional `sample` text."""
    _origin_and_token(request, request.headers.get("x-token", ""))
    params = request.query_params
    match = params.get("match", "")
    sample = params.get("sample", "")
    with db.reading(request.app.state.database) as conn:
        try:
            tested = settings.try_counterparty_pattern(
                conn,
                match,
                sample=sample,
                budget=settings.BUDGET,
            )
        except settings.SettingsError as exc:
            return _refused((wire.sentence(exc),))
        label = store.category_labels(conn, language=language_of(request))
    errors: list[str] = []
    if not tested.tried.complete:
        errors.append(f"It took too long: only the {tested.tried.tried} newest rows were tried.")
    if not tested.sample_complete:
        errors.append("It took too long to test the sample text.")
    return JSONResponse(
        {
            "count": tested.tried.count,
            "rows": [wire.transaction(row, None, label) for row in tested.tried.rows],
            "sample_matched": tested.sample_matched,
            "errors": errors,
        }
    )


async def _set_default_owner(request: Request) -> Response:
    """Set the default import `owner` in `scrooge.yaml` and in-memory state."""

    def act(sent: dict[str, object], config_path: Path) -> dict[str, object]:
        try:
            owner = configfile.validate_owner_name(sent.get("owner"), where="owner")
        except ConfigError as exc:
            raise _UnreadableError(wire.sentence(exc)) from None
        with yamlfiles.LOCK:
            chosen = configfile.update_owner(config_path, owner)
            request.app.state.default_owner = chosen
        return {"default_owner": chosen}

    return await _change_config(request, act)


async def _add_person(request: Request) -> Response:
    """Add a person and optional counterparty regex patterns to `owners` in `scrooge.yaml`."""

    def act(sent: dict[str, object], config_path: Path) -> dict[str, object]:
        try:
            name = configfile.validate_owner_name(sent.get("name"), where="name")
            raw_patterns = sent.get("patterns", [])
            patterns = configfile.normalize_patterns(raw_patterns, where="patterns")
        except ConfigError as exc:
            raise _UnreadableError(wire.sentence(exc)) from None
        with yamlfiles.LOCK:
            updated = configfile.add_owner(config_path, name, patterns)
            _sync_people(request.app.state, updated)
        return {"name": name, "patterns": list(patterns)}

    return await _change_config(request, act)


async def _update_person(request: Request) -> Response:
    """Replace counterparty regex patterns for a configured person in `scrooge.yaml`."""

    def act(sent: dict[str, object], config_path: Path) -> dict[str, object]:
        if "patterns" not in sent:
            msg = "Send 'patterns' as a list of regex patterns."
            raise _UnreadableError(msg)
        try:
            name = configfile.validate_owner_name(sent.get("name"), where="name")
            patterns = configfile.normalize_patterns(sent["patterns"], where="patterns")
        except ConfigError as exc:
            raise _UnreadableError(wire.sentence(exc)) from None
        with yamlfiles.LOCK:
            updated = configfile.update_owner_patterns(config_path, name, patterns)
            _sync_people(request.app.state, updated)
        return {"name": name, "patterns": list(patterns)}

    return await _change_config(request, act)


async def _remove_person(request: Request) -> Response:
    """Remove an unreferenced person from `owners` in `scrooge.yaml`."""

    def act(sent: dict[str, object], config_path: Path) -> dict[str, object]:
        try:
            name = configfile.validate_owner_name(sent.get("name"), where="name")
        except ConfigError as exc:
            raise _UnreadableError(wire.sentence(exc)) from None
        state = request.app.state
        with yamlfiles.LOCK:
            with db.reading(state.database) as conn:
                committed, staged, accounts = settings.owner_usage(conn, name)
            if committed:
                unit = "statement" if committed == 1 else "statements"
                msg = f"{name} has {committed} committed {unit} and cannot be removed"
                raise settings.SettingsError(msg)
            if staged:
                unit = "statement" if staged == 1 else "statements"
                msg = f"{name} has {staged} staged {unit}: discard them first"
                raise settings.SettingsError(msg)
            if accounts:
                unit = "account" if accounts == 1 else "accounts"
                msg = f"{name} still has {accounts} {unit} in the database and cannot be removed"
                raise settings.SettingsError(msg)
            updated, next_default = configfile.remove_owner(config_path, name)
            _sync_people(state, updated, next_default)
        return {"name": name, "default_owner": next_default or None}

    return await _change_config(request, act)


async def _update_unmatched(request: Request) -> Response:
    """Set or clear the `unmatched` fallback category in `scrooge.yaml` and live app state."""

    def act(sent: dict[str, object], config_path: Path) -> dict[str, object]:
        if "unmatched" not in sent:
            msg = "Send 'unmatched' as a category name or null."
            raise _UnreadableError(msg)
        raw = sent["unmatched"]
        if raw is not None and not isinstance(raw, str):
            msg = "Send 'unmatched' as a category name or null."
            raise _UnreadableError(msg)
        state = request.app.state
        cat_file = _categories_file(request)
        if cat_file is None and state.imports is not None:
            cat_file = state.imports.categories_file
        extras = categories.load(cat_file) if cat_file else ()
        if isinstance(raw, str) and raw.strip():
            key = categories.key(raw)
            if key not in categories.names(extras):
                msg = f"There is no category {raw!r}."
                raise _UnreadableError(msg)
        with yamlfiles.LOCK:
            updated_key = configfile.update_unmatched(config_path, raw, extras=extras)
            state.unmatched = updated_key
            if state.imports is not None:
                state.imports = replace(state.imports, unmatched=updated_key)
        label = categories.Labels.of(extras, language=language_of(request))
        return {"unmatched": label(updated_key) if updated_key else None}

    return await _change_config(request, act)


_CURRENCY_KEYS = frozenset({"currency", "table_currencies"})


def _parse_currency_updates(
    sent: dict[str, object],
) -> tuple[str | configfile.UnsetType, tuple[str, ...] | configfile.UnsetType]:
    if not sent:
        msg = "Send 'currency' or 'table_currencies' to update."
        raise _UnreadableError(msg)
    unknown = sorted(key for key in sent if key not in _CURRENCY_KEYS)
    if unknown:
        msg = f"Unknown currency setting(s): {', '.join(unknown)}."
        raise _UnreadableError(msg)
    currency: str | configfile.UnsetType = configfile.UNSET
    if "currency" in sent:
        try:
            currency = configfile.normalize_currency(sent["currency"], where="currency")
        except ConfigError as exc:
            raise _UnreadableError(wire.sentence(exc)) from None
    table_currencies: tuple[str, ...] | configfile.UnsetType = configfile.UNSET
    if "table_currencies" in sent:
        try:
            table_currencies = configfile.normalize_currencies(
                sent["table_currencies"], where="table_currencies"
            )
        except ConfigError as exc:
            raise _UnreadableError(wire.sentence(exc)) from None
    return currency, table_currencies


def _currencies(request: Request) -> Response:
    """The currencies offered, the default, the month-end table columns, and the language."""
    state = request.app.state
    return JSONResponse(
        {
            "currency": state.currency,
            "currencies": list(networth.CURRENCIES),
            "table_currencies": list(state.currencies),
            "language": language_of(request),
            "languages": list(categories.LANGUAGES),
            "editable": _config_editable(request),
            "errors": [],
        }
    )


async def _update_currencies(request: Request) -> Response:
    """Update default `currency` and/or month-end `currencies` in `scrooge.yaml` and live state."""

    def act(sent: dict[str, object], config_path: Path) -> dict[str, object]:
        currency, table_currencies = _parse_currency_updates(sent)
        state = request.app.state
        with yamlfiles.LOCK:
            next_currency, next_currencies = configfile.update_currencies(
                config_path,
                currency=currency,
                currencies=table_currencies,
            )
            state.currency = next_currency
            state.currencies = next_currencies
        return {
            "currency": next_currency,
            "currencies": list(networth.CURRENCIES),
            "table_currencies": list(next_currencies),
            "editable": True,
        }

    return await _change_config(request, act)


def _listed_logos(request: Request) -> Response:
    """Every non-bill holding instrument and the logos stored for them."""
    state = request.app.state
    with db.reading(state.database) as conn:
        listed = settings.listed_logos(conn)
        found = logos(request, conn)
    return JSONResponse(
        {
            "instruments": [wire.listed_logo(item) for item in listed],
            "logos": found,
            "editable": not state.read_only,
            "errors": [],
        }
    )


_PREFERENCE_KEYS = frozenset(
    {
        "currency_display",
        "top_bar_selectors",
        "cashflow_salary_metrics",
        "investments_compare",
    }
)


def _preferences(request: Request) -> Response:
    """Current UI display preferences from `scrooge.yaml` and whether they can be edited."""
    return JSONResponse(
        {
            "ui": wire.ui_preferences(request.app.state.ui, editable=_config_editable(request)),
            "errors": [],
        }
    )


def _parse_preference_updates(
    sent: dict[str, object],
) -> tuple[
    configfile.CurrencyDisplay | configfile.UnsetType,
    bool | configfile.UnsetType,
    bool | configfile.UnsetType,
    tuple[str, ...] | configfile.UnsetType,
]:
    if not sent:
        msg = "Send at least one preference to update."
        raise _UnreadableError(msg)
    unknown = sorted(key for key in sent if key not in _PREFERENCE_KEYS)
    if unknown:
        msg = f"Unknown preference(s): {', '.join(unknown)}."
        raise _UnreadableError(msg)

    display: configfile.CurrencyDisplay | configfile.UnsetType = configfile.UNSET
    if "currency_display" in sent:
        raw_display = sent["currency_display"]
        if raw_display == "symbol":
            display = "symbol"
        elif raw_display == "code":
            display = "code"
        else:
            msg = "Send 'currency_display' as 'symbol' or 'code'."
            raise _UnreadableError(msg)

    top_bar = _optional_bool(sent, "top_bar_selectors")
    salary = _optional_bool(sent, "cashflow_salary_metrics")

    compare: tuple[str, ...] | configfile.UnsetType = configfile.UNSET
    if "investments_compare" in sent:
        try:
            compare = configfile.normalize_compare_tickers(
                sent["investments_compare"],
                where="investments_compare",
            )
        except ConfigError as exc:
            raise _UnreadableError(wire.sentence(exc)) from None
    return display, top_bar, salary, compare


def _optional_bool(sent: dict[str, object], name: str) -> bool | configfile.UnsetType:
    if name not in sent:
        return configfile.UNSET
    value = sent[name]
    if not isinstance(value, bool):
        msg = f"Send '{name}' as true or false."
        raise _UnreadableError(msg)
    return value


async def _update_preferences(request: Request) -> Response:
    """Update one or more UI display preferences in `scrooge.yaml` and in-memory app state."""
    sent = await _sent(request)
    config_path: Path | None = request.app.state.config_path
    if config_path is None:
        raise HTTPException(404)
    if sent is None:
        return _refused(("Send the preferences to update as JSON.",))
    try:
        display, top_bar, salary, compare = _parse_preference_updates(sent)
    except _UnreadableError as exc:
        return _refused((str(exc),))

    def act() -> configfile.UIPreferences:
        with yamlfiles.LOCK:
            updated = configfile.update_ui(
                config_path,
                currency_display=display,
                top_bar_selectors=top_bar,
                cashflow_salary_metrics=salary,
                investments_compare=compare,
            )
            request.app.state.ui = updated
            return updated

    try:
        updated = await run_in_threadpool(act)
    except ConfigError as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return JSONResponse(
        {
            "ui": wire.ui_preferences(updated, editable=True),
            "errors": [],
        }
    )


routes = [
    Route("/rules", _rules, name="api_settings_rules"),
    Route("/rules/test", _test, name="api_settings_rules_test"),
    Route("/rules/edit", _edit_rule, methods=["POST"], name="api_settings_rules_edit"),
    Route("/rules/remove", _remove_rule, methods=["POST"], name="api_settings_rules_remove"),
    Route("/rules/move", _move_rule, methods=["POST"], name="api_settings_rules_move"),
    Route("/rules/file", _move_rule_file, methods=["POST"], name="api_settings_rules_file"),
    Route("/categories", _listed_categories, name="api_settings_categories"),
    Route(
        "/categories/unmatched",
        _update_unmatched,
        methods=["POST"],
        name="api_settings_categories_unmatched",
    ),
    Route("/categories/add", _add_category, methods=["POST"], name="api_settings_add"),
    Route("/categories/rename", _rename_category, methods=["POST"], name="api_settings_rename"),
    Route("/categories/merge", _merge_category, methods=["POST"], name="api_settings_merge"),
    Route("/categories/move", _move_category, methods=["POST"], name="api_settings_move"),
    Route("/categories/remove", _remove_category, methods=["POST"], name="api_settings_remove"),
    Route("/people", _listed_people, name="api_settings_people"),
    Route("/people/test", _test_person_pattern, name="api_settings_people_test"),
    Route(
        "/people/default",
        _set_default_owner,
        methods=["POST"],
        name="api_settings_people_default",
    ),
    Route("/people/add", _add_person, methods=["POST"], name="api_settings_people_add"),
    Route("/people/update", _update_person, methods=["POST"], name="api_settings_people_update"),
    Route("/people/remove", _remove_person, methods=["POST"], name="api_settings_people_remove"),
    Route("/currencies", _currencies, methods=["GET"], name="api_settings_currencies"),
    Route(
        "/currencies",
        _update_currencies,
        methods=["POST"],
        name="api_settings_currencies_update",
    ),
    Route("/logos", _listed_logos, name="api_settings_logos"),
    Route("/preferences", _preferences, methods=["GET"], name="api_settings_preferences"),
    Route(
        "/preferences",
        _update_preferences,
        methods=["POST"],
        name="api_settings_preferences_update",
    ),
]
