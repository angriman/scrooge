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

from scrooge import (
    backups,
    benchmark,
    categories,
    classification,
    configfile,
    costbasis,
    doctor,
    importing,
    marketdata,
    networth,
    query,
    settings,
    staging,
    yamlfiles,
)
from scrooge.errors import ConfigError
from scrooge.models import Kind
from scrooge.storage import db, store
from scrooge.web import wire
from scrooge.web.api import (
    _origin_and_token,
    _refused,
    _sent,
    _writable,
    can_fetch_prices,
    language_of,
    logos,
    price_freshness,
    prices_status_payload,
)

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
        listed, problems = settings.rules(conn, files, owner, known_owners=people)
        found = query.choices(conn, language=language_of(request))
    labels, _ = _configured_account_labels(request)
    accounts = sorted(
        {*found.accounts, *(name.strip() for name in labels.values() if name.strip())}
    )
    return JSONResponse(
        {
            "people": people,
            "files": [{"key": file.key, "owner": file.owner} for file in files],
            "rules": [wire.listed_rule(rule, found.label) for rule in listed],
            "leaves": wire.choices(found)["leaves"],
            "accounts": accounts,
            "kinds": [kind.value for kind in settings.RULE_KINDS],
            "editable": _editable(request),
            "errors": [wire.sentence(ConfigError(problem)) for problem in problems],
        }
    )


def _test(request: Request) -> Response:
    """The committed rows of `owner` (of everyone) that the pattern `match` matches in
    `direction` (and `account`, when given), newest first, as a rule with it would: nothing is
    saved. Tried for a while (`settings.BUDGET`); what time left untried is said in `errors`."""
    _origin_and_token(request, request.headers.get("x-token", ""))
    params = request.query_params
    people = _people(request)
    owner = params.get("owner") or None
    if owner is not None and owner not in people:
        return _refused((f"{owner} is nobody the config names.",))
    with db.reading(request.app.state.database) as conn:
        try:
            tried = settings.try_pattern(
                conn,
                params.get("match", ""),
                direction=params.get("direction", ""),
                owner=owner,
                account=params.get("account", ""),
                budget=settings.BUDGET,
                known_owners=people,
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


def _optional_text(sent: dict[str, object], name: str) -> str | None:
    value = sent.get(name)
    if value is None:
        return None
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


def _bool(sent: dict[str, object], name: str, *, default: bool) -> bool:
    value = sent.get(name, default)
    if not isinstance(value, bool):
        msg = f"Send '{name}' as true or false."
        raise _UnreadableError(msg)
    return value


def _rule_context(request: Request, conn: sqlite3.Connection) -> settings.RuleContext:
    state = request.app.state
    return settings.RuleContext(
        conn=conn,
        database=state.database,
        shared=_shared(request),
        people=state.rules.people,
        now=state.clock(),
        unmatched=state.unmatched,
    )


def _allow_target(request: Request, target: settings.RulesFile) -> None:
    """Refuse adding or moving rules into a personal file when only one person is configured."""
    if target.owner is not None and len(_people(request)) <= 1 and _shared(request):
        msg = "personal rules files are only used when more than one person is configured"
        raise settings.SettingsError(msg)


def _parse_kind(sent: dict[str, object]) -> Kind | None:
    raw = sent.get("kind")
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str):
        msg = "Send 'kind' as text or null."
        raise _UnreadableError(msg)
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        parsed: Kind | None = Kind(cleaned)
    except ValueError:
        parsed = None
    if parsed not in settings.RULE_KINDS:
        allowed = ", ".join(kind.value for kind in settings.RULE_KINDS)
        msg = f"Unknown kind {raw!r}; expected one of {allowed}."
        raise _UnreadableError(msg)
    return parsed


async def _add_rule(request: Request) -> Response:
    """Add a rule to a configured rules file: `{"file", "match", "category", "direction",
    "account", "kind", "first", "apply"}`."""

    def act(sent: dict[str, object]) -> object:
        target = _file(request, _text(sent, "file"))
        _allow_target(request, target)
        rule = settings.NewRule(
            match=_text(sent, "match"),
            category=_text(sent, "category"),
            direction=_text(sent, "direction"),
            first=_bool(sent, "first", default=False),
            account=_text(sent, "account"),
            kind=_parse_kind(sent),
        )
        apply_existing = _bool(sent, "apply", default=True)
        categories_file = _categories_file(request)
        if not apply_existing:
            settings.add_rule(target.path, rule, categories_file)
            return {"rows": 0}
        return _writing(
            request,
            lambda conn: {
                "rows": settings.add_rule(
                    target.path, rule, categories_file, reapply=_rule_context(request, conn)
                )
            },
        )

    return await _change(request, act)


async def _edit_rule(request: Request) -> Response:
    """Give a rule another pattern, category, direction, account scope or kind override:
    `{"file", "position", "version", "match", "category", "direction", "account"?, "kind"?,
    "apply"}`."""

    def act(sent: dict[str, object]) -> object:
        seen = _seen(request, sent)
        match = _text(sent, "match")
        category = _text(sent, "category")
        direction = _text(sent, "direction")
        account: str | settings.KeepType = (
            _text(sent, "account") if "account" in sent else settings.KEEP
        )
        kind: Kind | settings.KeepType | None = (
            _parse_kind(sent) if "kind" in sent else settings.KEEP
        )
        apply_existing = _bool(sent, "apply", default=True)
        categories_file = _categories_file(request)
        if not apply_existing:
            settings.edit_rule(
                seen,
                match=match,
                category=category,
                direction=direction,
                account=account,
                kind=kind,
                categories_file=categories_file,
            )
            return {"rows": 0}
        return _writing(
            request,
            lambda conn: {
                "rows": settings.edit_rule(
                    seen,
                    match=match,
                    category=category,
                    direction=direction,
                    account=account,
                    kind=kind,
                    categories_file=categories_file,
                    reapply=_rule_context(request, conn),
                )
            },
        )

    return await _change(request, act)


async def _remove_rule(request: Request) -> Response:
    """Take a rule out of its file: `{"file", "position", "version"}`."""

    def act(sent: dict[str, object]) -> object:
        seen = _seen(request, sent)
        categories_file = _categories_file(request)
        return _writing(
            request,
            lambda conn: {
                "rows": settings.remove_rule(
                    seen, categories_file, reapply=_rule_context(request, conn)
                )
            },
        )

    return await _change(request, act)


async def _move_rule(request: Request) -> Response:
    """Move a rule one place up (`"by": -1`) or down (1) in its file, past the rule there as
    the page showed it (`"beside"`, its `version`)."""

    def act(sent: dict[str, object]) -> object:
        seen = _seen(request, sent)
        by = sent.get("by")
        steps = by if isinstance(by, int) and not isinstance(by, bool) else 0
        beside = _text(sent, "beside")
        categories_file = _categories_file(request)
        return _writing(
            request,
            lambda conn: {
                "rows": settings.move_rule(
                    seen, steps, beside, categories_file, reapply=_rule_context(request, conn)
                )
            },
        )

    return await _change(request, act)


async def _move_rule_file(request: Request) -> Response:
    """Move a rule to another rules file: `{"file", "position", "version", "to"}`. Moving to
    the shared rules puts it first so it comes ahead of catch-all rules; moving to a person's
    own rules puts it last, after their existing overrides and before the shared ones."""

    def act(sent: dict[str, object]) -> object:
        seen = _seen(request, sent)
        target = _file(request, _text(sent, "to"))
        _allow_target(request, target)
        categories_file = _categories_file(request)
        return _writing(
            request,
            lambda conn: {
                "rows": settings.move_rule_to(
                    seen,
                    target.path,
                    categories_file,
                    first=target.owner is None,
                    reapply=_rule_context(request, conn),
                )
            },
        )

    return await _change(request, act)


async def _consolidate_rules(request: Request) -> Response:
    """Move every rule from the single configured person's personal file into the main rules
    file and remove the personal file."""

    def act(_sent: dict[str, object]) -> dict[str, object]:
        people = _people(request)
        shared = _shared(request)
        if len(people) != 1:
            msg = "rules can only be consolidated when a single person is configured"
            raise settings.SettingsError(msg)
        if not shared:
            msg = "there is no main rules file to move rules into"
            raise settings.SettingsError(msg)
        personal = classification.personal_file(shared[0], people[0])
        moved = settings.consolidate_rules(personal, shared[0], _categories_file(request))
        return {"moved": moved}

    return await _change(request, act)


def _listed_categories(request: Request) -> Response:
    """The taxonomy of `categories.yaml` (plus built-in system categories), with the committed
    rows of each, and the top-level expense categories a new one can go under."""
    file = _categories_file(request)
    extras = categories.load(file) if file else categories.seed()
    language = language_of(request)
    label = categories.Labels.of(extras, language=language)
    with db.reading(request.app.state.database) as conn:
        listed = settings.listed_categories(conn, file, language=language)
    unmatched: str = request.app.state.unmatched
    return JSONResponse(
        {
            "categories": [wire.listed_category(category) for category in listed],
            "groups": [label(group) for group in categories.groups(extras)],
            "system_groups": [label(group) for group in categories.SYSTEM_EXPENSE_GROUPS],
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
    (existing or new) or a group of its own, income (`income`), or between accounts
    (`transfer`)."""

    def act(sent: dict[str, object]) -> object:
        def add(conn: sqlite3.Connection) -> object:
            added = staging.add_category(
                conn,
                _places(request).categories_file,
                name=_text(sent, "name"),
                side=_text(sent, "side"),
                group=_text(sent, "group"),
                allow_new_group=True,
            )
            return {"name": added.name}

        return _writing(request, add)

    return await _change(request, act)


async def _edit_category(request: Request) -> Response:
    """Rename and/or move an editable category in one transaction: `{"name", "to"?, "under"?}`."""

    def act(sent: dict[str, object]) -> object:
        name = _text(sent, "name")
        to = _optional_text(sent, "to")
        under = _optional_text(sent, "under")

        def run(conn: sqlite3.Connection) -> object:
            rows = settings.edit_category(
                conn,
                _places(request),
                name=name,
                to=to,
                under=under,
                now=request.app.state.clock(),
            )
            return {"rows": rows}

        return _writing(request, run)

    return await _change(request, act)


def _rows_after(
    request: Request,
    change: Callable[..., int],
    fields: dict[str, str],
    *,
    count_key: str = "rows",
) -> Callable[[dict[str, object]], object]:
    """What a change of a category or group does with what was sent: `fields` maps each argument
    of `change` to the field it is sent in. The answer says how many items it concerned."""

    def act(sent: dict[str, object]) -> object:
        given = {argument: _text(sent, field) for argument, field in fields.items()}

        def run(conn: sqlite3.Connection) -> object:
            count = change(conn, _places(request), now=request.app.state.clock(), **given)
            return {count_key: count}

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


async def _rename_group(request: Request) -> Response:
    """Rename an editable expense group without touching its leaves: `{"name", "to"}`."""
    fields = {"name": "name", "to": "to"}
    return await _change(
        request, _rows_after(request, settings.rename_group, fields, count_key="categories")
    )


async def _merge_group(request: Request) -> Response:
    """Move all leaves of an editable expense group into another group: `{"name", "into"}`."""
    fields = {"name": "name", "into": "into"}
    return await _change(
        request, _rows_after(request, settings.merge_group, fields, count_key="categories")
    )


def _step(sent: dict[str, object]) -> int:
    by = sent.get("by")
    if isinstance(by, bool) or not isinstance(by, int) or by not in {-1, 1}:
        msg = "Send 'by' as -1 (up) or 1 (down)."
        raise _UnreadableError(msg)
    return by


async def _reorder_category(request: Request) -> Response:
    """Move an editable category one place up (`"by": -1`) or down (`1`) within its group or
    side: `{"name", "side", "by"}`."""

    def act(sent: dict[str, object]) -> object:
        name = _text(sent, "name")
        side = _text(sent, "side")
        if side not in categories.CATEGORY_SIDES:
            msg = "Send 'side' as 'expenses', 'income' or 'transfer'."
            raise _UnreadableError(msg)
        by = _step(sent)
        return _writing(
            request,
            lambda conn: {
                "rows": settings.reorder_category(
                    conn,
                    _places(request),
                    name=name,
                    side=side,
                    by=by,
                    now=request.app.state.clock(),
                )
            },
        )

    return await _change(request, act)


async def _reorder_group(request: Request) -> Response:
    """Move an editable expense group one place up (`"by": -1`) or down (`1`) among editable
    expense groups: `{"name", "by"}`."""

    def act(sent: dict[str, object]) -> object:
        name = _text(sent, "name")
        by = _step(sent)
        return _writing(
            request,
            lambda conn: {
                "categories": settings.reorder_group(
                    conn,
                    _places(request),
                    name=name,
                    by=by,
                    now=request.app.state.clock(),
                )
            },
        )

    return await _change(request, act)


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
        extras = categories.load(cat_file) if cat_file else categories.seed()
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
        "securities_show_options",
        "investments_compare",
        "asset_palette",
        "asset_colors",
        "onboarding_completed",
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


def _optional_currency_display(
    sent: dict[str, object],
) -> configfile.CurrencyDisplay | configfile.UnsetType:
    if "currency_display" not in sent:
        return configfile.UNSET
    raw = sent["currency_display"]
    if raw == "symbol":
        return "symbol"
    if raw == "code":
        return "code"
    msg = "Send 'currency_display' as 'symbol' or 'code'."
    raise _UnreadableError(msg)


def _optional_bool(sent: dict[str, object], name: str) -> bool | configfile.UnsetType:
    if name not in sent:
        return configfile.UNSET
    value = sent[name]
    if not isinstance(value, bool):
        msg = f"Send '{name}' as true or false."
        raise _UnreadableError(msg)
    return value


def _parse_preference_updates(sent: dict[str, object]) -> configfile.UIUpdate:
    if not sent:
        msg = "Send at least one preference to update."
        raise _UnreadableError(msg)
    unknown = sorted(key for key in sent if key not in _PREFERENCE_KEYS)
    if unknown:
        msg = f"Unknown preference(s): {', '.join(unknown)}."
        raise _UnreadableError(msg)

    compare: tuple[str, ...] | configfile.UnsetType = configfile.UNSET
    palette: configfile.AssetPalette | configfile.UnsetType = configfile.UNSET
    colors: dict[str, int] | configfile.UnsetType = configfile.UNSET
    try:
        if "investments_compare" in sent:
            compare = configfile.normalize_compare_tickers(
                sent["investments_compare"],
                where="investments_compare",
            )
        if "asset_palette" in sent:
            palette = configfile.normalize_asset_palette(
                sent["asset_palette"],
                where="asset_palette",
            )
        if "asset_colors" in sent:
            colors = dict(
                configfile.normalize_asset_colors(
                    sent["asset_colors"],
                    where="asset_colors",
                )
            )
    except ConfigError as exc:
        raise _UnreadableError(wire.sentence(exc)) from None
    return configfile.UIUpdate(
        currency_display=_optional_currency_display(sent),
        top_bar_selectors=_optional_bool(sent, "top_bar_selectors"),
        cashflow_salary_metrics=_optional_bool(sent, "cashflow_salary_metrics"),
        securities_show_options=_optional_bool(sent, "securities_show_options"),
        investments_compare=compare,
        asset_palette=palette,
        asset_colors=colors,
        onboarding_completed=_optional_bool(sent, "onboarding_completed"),
    )


async def _update_preferences(request: Request) -> Response:
    """Update one or more UI display preferences in `scrooge.yaml` and in-memory app state."""
    sent = await _sent(request)
    config_path: Path | None = request.app.state.config_path
    if config_path is None:
        raise HTTPException(404)
    if sent is None:
        return _refused(("Send the preferences to update as JSON.",))
    try:
        changes = _parse_preference_updates(sent)
    except _UnreadableError as exc:
        return _refused((str(exc),))

    def act() -> configfile.UIPreferences:
        with yamlfiles.LOCK:
            updated = configfile.update_ui(config_path, changes)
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


def _instruments_editable(request: Request) -> bool:
    state = request.app.state
    return state.instruments_path is not None and not state.read_only


async def _change_instruments(
    request: Request, act: Callable[[dict[str, object], Path], object]
) -> Response:
    """Validate CSRF/read-only and instruments path presence, then run `act(sent, path)`."""
    sent = await _sent(request)
    instruments_path: Path | None = request.app.state.instruments_path
    if instruments_path is None:
        raise HTTPException(404)
    if sent is None:
        return _refused(("Send the change as JSON.",))
    try:
        done = await run_in_threadpool(act, sent, instruments_path)
    except _UnreadableError as exc:
        return _refused((str(exc),))
    except _REFUSED as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return JSONResponse({**(done if isinstance(done, dict) else {}), "errors": []})


def _configured_account_labels(request: Request) -> tuple[dict[str, str], list[str]]:
    state = request.app.state
    if state.imports is not None:
        return dict(state.imports.labels), []
    if state.account_labels:
        return dict(state.account_labels), []
    if state.config_path is not None:
        try:
            return configfile.read_account_labels(state.config_path), []
        except ConfigError as exc:
            return {}, [wire.sentence(exc)]
    return {}, []


def _accounts(request: Request) -> Response:
    """Configured `account_labels` and `frozen` entries, plus known DB accounts and IDs."""
    state = request.app.state
    labels, errors = _configured_account_labels(request)
    configured_people, _ = _configured_people(request)
    with db.reading(state.database) as conn:
        booked = settings.listed_booked_accounts(conn)
        account_ids = settings.listed_account_ids(conn)
        db_people = [person.name for person in query.people(conn)]
        notes = networth.frozen_notes(conn, state.frozen)
    owners = list(dict.fromkeys([*(configured_people or ()), *db_people]))
    return JSONResponse(
        {
            "labels": [wire.account_label(key, value) for key, value in labels.items()],
            "frozen": [wire.frozen_account(entry) for entry in state.frozen],
            "frozen_notes": notes,
            "accounts": [wire.booked_account(acct) for acct in booked],
            "account_ids": [wire.known_account_id(item) for item in account_ids],
            "owners": owners,
            "editable": _config_editable(request),
            "errors": errors,
        }
    )


_LABEL_ITEM_KEYS = frozenset({"account_id", "label"})


def _parse_account_labels(sent: dict[str, object]) -> dict[str, str]:
    unknown = sorted(key for key in sent if key != "labels")
    if unknown or "labels" not in sent:
        msg = "Send 'labels' as a list of {account_id, label} entries."
        raise _UnreadableError(msg)
    raw = sent["labels"]
    pairs: list[tuple[object, object]] | Mapping[object, object]
    if isinstance(raw, Mapping):
        pairs = raw
    elif isinstance(raw, list):
        pairs = []
        for item in raw:
            if not isinstance(item, dict) or set(item) != _LABEL_ITEM_KEYS:
                msg = "Each account label entry must have 'account_id' and 'label'."
                raise _UnreadableError(msg)
            pairs.append((item["account_id"], item["label"]))
    else:
        msg = "Send 'labels' as a list of {account_id, label} entries."
        raise _UnreadableError(msg)
    try:
        return configfile.normalize_account_labels(pairs, where="account_labels")
    except ConfigError as exc:
        raise _UnreadableError(wire.sentence(exc)) from None


async def _update_account_labels(request: Request) -> Response:
    """Replace `account_labels` in `scrooge.yaml` and sync live app/import state."""

    def act(sent: dict[str, object], config_path: Path) -> dict[str, object]:
        parsed = _parse_account_labels(sent)
        state = request.app.state
        with yamlfiles.LOCK:
            updated = configfile.update_account_labels(config_path, parsed)
            state.account_labels = dict(updated)
            if state.imports is not None:
                state.imports = replace(state.imports, labels=dict(updated))
        return {"labels": [wire.account_label(key, value) for key, value in updated.items()]}

    return await _change_config(request, act)


_FROZEN_ITEM_KEYS = frozenset({"account", "owner"})


def _parse_frozen(sent: dict[str, object]) -> tuple[networth.FrozenAccount, ...]:
    unknown = sorted(key for key in sent if key != "frozen")
    if unknown or "frozen" not in sent:
        msg = "Send 'frozen' as a list of {account, owner} entries."
        raise _UnreadableError(msg)
    raw = sent["frozen"]
    if not isinstance(raw, list):
        msg = "Send 'frozen' as a list of {account, owner} entries."
        raise _UnreadableError(msg)
    entries: list[networth.FrozenAccount] = []
    for item in raw:
        if (
            not isinstance(item, dict)
            or not set(item) <= _FROZEN_ITEM_KEYS
            or "account" not in item
        ):
            msg = "Each frozen entry must specify 'account' and optional 'owner'."
            raise _UnreadableError(msg)
        account = item["account"]
        owner = item.get("owner")
        if not isinstance(account, str):
            msg = "Send each frozen 'account' as text."
            raise _UnreadableError(msg)
        if owner is not None and not isinstance(owner, str):
            msg = "Send each frozen 'owner' as text or null."
            raise _UnreadableError(msg)
        cleaned_owner = owner.strip() if isinstance(owner, str) and owner.strip() else None
        entries.append(networth.FrozenAccount(account, cleaned_owner))
    try:
        return configfile.normalize_frozen(entries, where="frozen")
    except ConfigError as exc:
        raise _UnreadableError(wire.sentence(exc)) from None


async def _update_frozen(request: Request) -> Response:
    """Replace `frozen` accounts in `scrooge.yaml` and update live net-worth liquidity state."""

    def act(sent: dict[str, object], config_path: Path) -> dict[str, object]:
        entries = _parse_frozen(sent)
        state = request.app.state
        with yamlfiles.LOCK:
            updated = configfile.update_frozen(config_path, entries)
            state.frozen = updated
        with db.reading(state.database) as conn:
            notes = networth.frozen_notes(conn, updated)
        return {
            "frozen": [wire.frozen_account(entry) for entry in updated],
            "frozen_notes": notes,
        }

    return await _change_config(request, act)


def _benchmarks(request: Request) -> Response:
    """Configured Yahoo Finance benchmark tickers, defaults, and built-in presets."""
    state = request.app.state
    errors: list[str] = []
    if state.config_path is not None:
        try:
            _, configured = configfile.read_benchmarks(state.config_path)
        except ConfigError as exc:
            configured = False
            errors.append(wire.sentence(exc))
    else:
        configured = tuple(state.benchmarks) != benchmark.DEFAULT
    return JSONResponse(
        {
            "benchmarks": list(state.benchmarks),
            "defaults": list(benchmark.DEFAULT),
            "configured": configured,
            "presets": [wire.baseline_spec(spec) for spec in benchmark.PRESETS],
            "editable": _config_editable(request),
            "errors": errors,
        }
    )


_BENCHMARK_KEYS = frozenset({"benchmarks", "reset"})


def _parse_benchmarks_update(sent: dict[str, object]) -> tuple[str, ...] | None:
    if not sent:
        msg = "Send 'benchmarks' or {'reset': true}."
        raise _UnreadableError(msg)
    unknown = sorted(key for key in sent if key not in _BENCHMARK_KEYS)
    if unknown:
        msg = f"Unknown benchmark setting(s): {', '.join(unknown)}."
        raise _UnreadableError(msg)
    reset = sent.get("reset", False)
    if not isinstance(reset, bool):
        msg = "Send 'reset' as true or false."
        raise _UnreadableError(msg)
    if reset:
        if "benchmarks" in sent:
            msg = "Send either 'benchmarks' or 'reset', not both."
            raise _UnreadableError(msg)
        return None
    if "benchmarks" not in sent:
        msg = "Send 'benchmarks' as a list of Yahoo Finance ticker symbols."
        raise _UnreadableError(msg)
    try:
        return configfile.normalize_benchmarks(sent["benchmarks"], where="benchmarks")
    except ConfigError as exc:
        raise _UnreadableError(wire.sentence(exc)) from None


async def _update_benchmarks(request: Request) -> Response:
    """Update or reset `benchmarks` in `scrooge.yaml` and live app state."""

    def act(sent: dict[str, object], config_path: Path) -> dict[str, object]:
        parsed = _parse_benchmarks_update(sent)
        state = request.app.state
        with yamlfiles.LOCK:
            updated = configfile.update_benchmarks(config_path, parsed)
            state.benchmarks = updated
        return {"benchmarks": list(updated), "configured": parsed is not None}

    return await _change_config(request, act)


def _instruments(request: Request) -> Response:
    """Configured `instruments.yaml` entries, known DB instruments, and manual cost bases."""
    state = request.app.state
    errors: list[str] = []
    entries: dict[str, classification.Instrument] = {}
    if state.instruments_path is not None:
        try:
            entries = classification.read_instruments(state.instruments_path)
        except ConfigError as exc:
            errors.append(wire.sentence(exc))
    with db.reading(state.database) as conn:
        known = settings.listed_instruments(conn)
        manual_costs = costbasis.list_detailed_costs(
            conn,
            entries=entries,
            show_options=state.ui.securities_show_options,
        )
    return JSONResponse(
        {
            "entries": [wire.instrument_entry(sym, item) for sym, item in entries.items()],
            "known": [wire.known_instrument(item) for item in known],
            "costs": [wire.manual_cost(item) for item in manual_costs],
            "tabs": list(classification.ASSET_TAB_ORDER),
            "editable": _instruments_editable(request),
            "errors": errors,
        }
    )


_INSTRUMENT_KEYS = frozenset(
    {"symbol", "previous_symbol", "tab", "ticker", "maturity", "price_symbol", "unpriced"}
)


def _parse_instrument_save(
    sent: dict[str, object],
) -> tuple[str, str | None, classification.Instrument]:
    unknown = sorted(key for key in sent if key not in _INSTRUMENT_KEYS)
    if unknown:
        msg = f"Unknown instrument field(s): {', '.join(unknown)}."
        raise _UnreadableError(msg)
    try:
        symbol = classification.normalize_instrument_symbol(sent.get("symbol"), where="symbol")
        raw_prev = sent.get("previous_symbol")
        prev = (
            None
            if raw_prev is None
            else classification.normalize_instrument_symbol(raw_prev, where="previous_symbol")
        )
        item = classification.normalize_instrument(
            symbol,
            tab=sent.get("tab"),
            ticker=sent.get("ticker"),
            maturity=sent.get("maturity"),
            price_symbol=sent.get("price_symbol"),
            unpriced=sent.get("unpriced", False),
        )
    except ConfigError as exc:
        raise _UnreadableError(wire.sentence(exc)) from None
    return symbol, prev, item


async def _save_instrument(request: Request) -> Response:
    """Add or update one instrument entry in `instruments.yaml`."""

    def act(sent: dict[str, object], path: Path) -> dict[str, object]:
        symbol, prev, item = _parse_instrument_save(sent)
        updated = classification.upsert_instrument(path, symbol, item, previous_symbol=prev)
        return {
            "entry": wire.instrument_entry(symbol, updated[symbol]),
            "entries": [wire.instrument_entry(sym, val) for sym, val in updated.items()],
        }

    return await _change_instruments(request, act)


async def _remove_instrument(request: Request) -> Response:
    """Remove one instrument entry from `instruments.yaml`."""

    def act(sent: dict[str, object], path: Path) -> dict[str, object]:
        unknown = sorted(key for key in sent if key != "symbol")
        if unknown or "symbol" not in sent:
            msg = "Send 'symbol' to remove."
            raise _UnreadableError(msg)
        try:
            symbol = classification.normalize_instrument_symbol(sent.get("symbol"), where="symbol")
        except ConfigError as exc:
            raise _UnreadableError(wire.sentence(exc)) from None
        updated = classification.remove_instrument(path, symbol)
        return {
            "symbol": symbol,
            "entries": [wire.instrument_entry(sym, val) for sym, val in updated.items()],
        }

    return await _change_instruments(request, act)


def _doctor_setup(request: Request) -> importing.Setup | None:
    """What `doctor.examine` inspects alongside the database."""
    state = request.app.state
    live: importing.Setup | None = state.imports
    if live is not None:
        return live
    configured: importing.Setup | None = state.doctor_setup
    if configured is not None:
        return configured
    if state.rules is not None:
        instruments: Path = (
            state.instruments_path
            if state.instruments_path is not None
            else state.rules.shared.with_name("instruments.yaml")
        )
        return importing.Setup(
            [state.rules.shared],
            instruments,
            state.rules.people,
            state.account_labels,
            state.unmatched,
        )
    return None


def _backup_entries(database: Path) -> list[wire.JSON]:
    """Verified backups of `database`, newest first, without creating `backups/`."""
    found = backups.found(database)
    return [
        wire.backup_entry(moment, path, path.stat().st_size)
        for moment, path in sorted(found.items(), reverse=True)
    ]


def _system_market_data(
    request: Request, checks: tuple[doctor.Check, ...]
) -> tuple[wire.JSON, wire.JSON]:
    """Structured market-data freshness and refresh settings for Settings -> System; skipped
    safely when DB/schema checks failed."""
    state = request.app.state
    prices_check = next((item for item in checks if item.name == "prices"), None)
    if prices_check is None or prices_check.said.startswith("not looked at:"):
        empty_fresh = marketdata.Freshness(latest_day=None, problems=())
        return (
            wire.price_freshness(empty_fresh, can_fetch=False),
            wire.prices_status(
                config=state.prices_config,
                fresh=empty_fresh,
                state=None,
                refreshing=bool(state.refresher.refreshing),
                editable=_config_editable(request),
                can_fetch=False,
            ),
        )
    with db.reading(state.database) as conn:
        fresh = price_freshness(request, conn)
        refresh_state = store.read_market_refresh_state(conn)
    can_fetch = can_fetch_prices(request)
    return (
        wire.price_freshness(fresh, can_fetch=can_fetch),
        wire.prices_status(
            config=state.prices_config,
            fresh=fresh,
            state=refresh_state,
            refreshing=bool(state.refresher.refreshing),
            editable=_config_editable(request),
            can_fetch=can_fetch,
        ),
    )


def _system(request: Request) -> Response:
    """Read-only setup health checks (`doctor.examine`) and verified backups (`backups.found`)."""
    state = request.app.state
    errors: list[str] = []
    if state.config_path is not None:
        try:
            configfile.read_owners(state.config_path)
        except ConfigError as exc:
            errors.append(wire.sentence(exc))
    checks = doctor.examine(
        state.database,
        _doctor_setup(request),
        state.clock().date(),
        currencies=networth.CURRENCIES,
    )
    read_only = bool(state.read_only)
    prices_body, market_data_body = _system_market_data(request, checks)
    return JSONResponse(
        {
            "checks": [wire.doctor_check(item) for item in checks],
            "prices": prices_body,
            "market_data": market_data_body,
            "backups": _backup_entries(state.database),
            "retention": {
                "daily": backups.DAILY,
                "weekly": backups.WEEKLY,
                "monthly": backups.MONTHLY,
            },
            "read_only": read_only,
            "can_backup": not read_only,
            "can_download": not read_only,
            "errors": errors,
        }
    )


_MARKET_DATA_KEYS = frozenset({"auto_refresh", "refresh_interval", "auto_logos"})


def _parse_market_data_updates(
    sent: dict[str, object],
) -> tuple[
    bool | configfile.UnsetType,
    configfile.RefreshInterval | configfile.UnsetType,
    bool | configfile.UnsetType,
]:
    if not sent:
        msg = "Send at least one market-data setting to update."
        raise _UnreadableError(msg)
    unknown = sorted(key for key in sent if key not in _MARKET_DATA_KEYS)
    if unknown:
        msg = f"Unknown market-data setting(s): {', '.join(unknown)}."
        raise _UnreadableError(msg)
    auto_refresh = _optional_bool(sent, "auto_refresh")
    auto_logos = _optional_bool(sent, "auto_logos")
    refresh_interval: configfile.RefreshInterval | configfile.UnsetType = configfile.UNSET
    if "refresh_interval" in sent:
        try:
            refresh_interval = configfile.normalize_refresh_interval(
                sent["refresh_interval"], where="refresh_interval"
            )
        except ConfigError as exc:
            raise _UnreadableError(wire.sentence(exc)) from None
    return auto_refresh, refresh_interval, auto_logos


async def _update_market_data(request: Request) -> Response:
    """Update `prices` background refresh settings in `scrooge.yaml` and live app state."""
    sent = await _sent(request)
    state = request.app.state
    config_path: Path | None = state.config_path
    if config_path is None:
        return JSONResponse({"errors": ["No scrooge.yaml config file is configured."]}, 409)
    if sent is None:
        return _refused(("Send the market-data settings to update as JSON.",))
    try:
        auto_refresh, refresh_interval, auto_logos = _parse_market_data_updates(sent)
    except _UnreadableError as exc:
        return _refused((str(exc),))

    def act() -> tuple[configfile.PricesConfig, configfile.PricesConfig]:
        with yamlfiles.LOCK:
            previous: configfile.PricesConfig = state.prices_config
            updated = configfile.update_prices_config(
                config_path,
                auto_refresh=auto_refresh,
                refresh_interval=refresh_interval,
                auto_logos=auto_logos,
            )
            state.prices_config = updated
            return previous, updated

    try:
        previous, updated = await run_in_threadpool(act)
    except ConfigError as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    state.refresher.notify_config_changed(
        auto_refresh_enabled=not previous.auto_refresh and updated.auto_refresh
    )
    try:
        with db.reading(state.database) as conn:
            market_data = prices_status_payload(request, conn)
    except sqlite3.Error:
        market_data = wire.prices_status(
            config=updated,
            fresh=marketdata.Freshness(latest_day=None, problems=()),
            state=None,
            refreshing=bool(state.refresher.refreshing),
            editable=_config_editable(request),
            can_fetch=can_fetch_prices(request),
        )
    return JSONResponse({"market_data": market_data, "errors": []})


async def _take_backup(request: Request) -> Response:
    """Create a verified SQLite backup and prune older backups according to retention."""
    _writable(request, request.headers.get("x-token", ""))
    state = request.app.state
    now = state.clock()
    try:
        made = await run_in_threadpool(backups.take, state.database, now)
    except backups.BackupError as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return JSONResponse(
        {
            "backup": wire.backup_entry(now, made.path, made.path.stat().st_size),
            "pruned": len(made.removed),
            "damage": list(made.damage),
            "errors": [],
        }
    )


routes = [
    Route("/rules", _rules, name="api_settings_rules"),
    Route("/rules/test", _test, name="api_settings_rules_test"),
    Route("/rules/add", _add_rule, methods=["POST"], name="api_settings_rules_add"),
    Route("/rules/edit", _edit_rule, methods=["POST"], name="api_settings_rules_edit"),
    Route("/rules/remove", _remove_rule, methods=["POST"], name="api_settings_rules_remove"),
    Route("/rules/move", _move_rule, methods=["POST"], name="api_settings_rules_move"),
    Route("/rules/file", _move_rule_file, methods=["POST"], name="api_settings_rules_file"),
    Route(
        "/rules/consolidate",
        _consolidate_rules,
        methods=["POST"],
        name="api_settings_rules_consolidate",
    ),
    Route("/categories", _listed_categories, name="api_settings_categories"),
    Route(
        "/categories/unmatched",
        _update_unmatched,
        methods=["POST"],
        name="api_settings_categories_unmatched",
    ),
    Route("/categories/add", _add_category, methods=["POST"], name="api_settings_add"),
    Route("/categories/edit", _edit_category, methods=["POST"], name="api_settings_edit"),
    Route("/categories/rename", _rename_category, methods=["POST"], name="api_settings_rename"),
    Route("/categories/merge", _merge_category, methods=["POST"], name="api_settings_merge"),
    Route("/categories/move", _move_category, methods=["POST"], name="api_settings_move"),
    Route(
        "/categories/reorder",
        _reorder_category,
        methods=["POST"],
        name="api_settings_category_reorder",
    ),
    Route("/categories/remove", _remove_category, methods=["POST"], name="api_settings_remove"),
    Route(
        "/categories/groups/rename",
        _rename_group,
        methods=["POST"],
        name="api_settings_group_rename",
    ),
    Route(
        "/categories/groups/merge",
        _merge_group,
        methods=["POST"],
        name="api_settings_group_merge",
    ),
    Route(
        "/categories/groups/reorder",
        _reorder_group,
        methods=["POST"],
        name="api_settings_group_reorder",
    ),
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
    Route("/accounts", _accounts, methods=["GET"], name="api_settings_accounts"),
    Route(
        "/accounts/labels",
        _update_account_labels,
        methods=["POST"],
        name="api_settings_accounts_labels",
    ),
    Route(
        "/accounts/frozen",
        _update_frozen,
        methods=["POST"],
        name="api_settings_accounts_frozen",
    ),
    Route("/benchmarks", _benchmarks, methods=["GET"], name="api_settings_benchmarks"),
    Route(
        "/benchmarks",
        _update_benchmarks,
        methods=["POST"],
        name="api_settings_benchmarks_update",
    ),
    Route("/instruments", _instruments, methods=["GET"], name="api_settings_instruments"),
    Route(
        "/instruments/save",
        _save_instrument,
        methods=["POST"],
        name="api_settings_instruments_save",
    ),
    Route(
        "/instruments/remove",
        _remove_instrument,
        methods=["POST"],
        name="api_settings_instruments_remove",
    ),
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
    Route("/system", _system, methods=["GET"], name="api_settings_system"),
    Route(
        "/system/market-data",
        _update_market_data,
        methods=["POST"],
        name="api_settings_system_market_data",
    ),
    Route("/system/backup", _take_backup, methods=["POST"], name="api_settings_system_backup"),
]
