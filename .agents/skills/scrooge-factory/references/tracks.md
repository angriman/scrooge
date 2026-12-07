# Scrooge Work Tracks

Every factory issue is classified into one of four tracks. Follow the track's
exact procedure in addition to all rules in `GEMINI.md` and `CONTRIBUTING.md`.

## Code & Test Quality (All Tracks)

- **Concise, well-maintainable code**: Write clean, idiomatic code with small,
  single-purpose functions, shallow nesting, and early returns. Reuse existing
  helpers and patterns instead of duplicating logic, and avoid unnecessary
  complexity or over-engineering.
- **Tests required**: Every code change must include focused tests covering the
  new or modified behavior, edge cases, and failure modes (Python `pytest` /
  Hypothesis under `tests/`, and Vitest `*.test.ts` when changing `frontend/`
  logic).

---

## Track 1: `feature` (Backend / Domain / CLI)

1. Read `GEMINI.md` and `CONTRIBUTING.md` first, plus the existing modules and
   tests adjacent to the requested change.
2. Keep domain logic in read-only services (`src/scrooge/*.py`) and persistence
   in `src/scrooge/storage/`. Keep `dbcli.py` and `web/` handlers thin.
3. Follow Scrooge data invariants strictly:
   - Money is `decimal.Decimal` (never `float`); SQLite stores `_nano` integer
     billionths or text decimals (never `REAL`).
   - Dates are `datetime.date`; no naive `datetime`.
   - Hand-written parameterized SQL (`?` placeholders) only.
   - Any schema change requires a **new** numbered migration under
     `src/scrooge/storage/migrations/` — never edit an existing migration.
4. Write unit tests (and Hypothesis property tests where invariants apply) in
   `tests/`. Maintain 90% global branch coverage and **100%** on `validation.py`,
   `staging.py`, `marketdata.py`, and `storage/`.
5. Run `make check` until completely green.

---

## Track 2: `bugfix` (Repro-First)

1. **Reproduce before fixing**:
   - For backend/logic bugs: write a focused failing test in `tests/` (or
     `frontend/src/**/*.test.ts`) that reproduces the bug and confirm it fails.
   - For **UI / visual / layout / interaction bugs** (layout jumps, hover
     states, overflow, alignment, toggles, dialogs, side panels, charts):
     write a small JSON capture plan (with `route`, `screenshot_selector`,
     `measure_selectors`, and interaction `actions`) and run Playwright against
     synthetic `make dev-db` (never `users/`):
     ```sh
     python3 <runtime_dir>/scripts/factory_ctl.py capture-media \
       --repo <clone_dir> --plan <run_dir>/repro/plan.json \
       --out-dir <run_dir>/repro --prefix before --no-upload
     ```
     Open `<run_dir>/repro/before.png` with `read_file` and inspect the
     returned `measurements` (bounding boxes, `overflowX`, computed styles,
     `console_errors`) so your root-cause diagnosis is grounded in actual
     rendered pixels. (Keeping `<run_dir>/repro/before.png` also lets Phase 3
     render a Before/After table on the PR automatically!)
2. Identify the root cause (not a superficial band-aid) and apply the smallest
   clean fix consistent with Scrooge's architecture.
3. Verify the reproduction test now passes (and for UI bugs, re-run
   `capture-media` with `--prefix verify --no-upload` to confirm the pixel
   measurements / visual issue is actually fixed), add edge-case assertions, and
   run `make check` (plus `make web-check` if frontend was touched).
4. In the final summary, state the root cause and name the regression test added.

---

## Track 3: `ui` (SvelteKit Frontend & Web API)

1. **Mandatory `scrooge-ui` Design Review Before Coding**:
   Read `.agents/skills/scrooge-ui/SKILL.md` (Workflow B),
   `.agents/skills/scrooge-ui/references/checklist.md` (all 7 dimensions),
   `frontend/GEMINI.md`, and `frontend/src/lib/design/README.md` first — both
   during planning (`factory plan` / mini-plan) and before editing `frontend/`.
   Design every new view, card, control, dialog, and polish change against all
   7 checklist dimensions (page shell & `<h1 class="sr-only">`, unified `Panel`
   header/footer grammar, open-canvas charts, canonical entity colors via
   `data.ts`/`palettes.ts`, `44×44px` mobile hit targets, clickable `ColumnHint`
   & `ConfirmDialog` & `SidePanel` hygiene, Night/Alpine + Desktop/Mobile +
   EN/IT + single-person parity).
2. Check existing API endpoints in `src/scrooge/web/api.py` / `settings_api.py`
   and wire serialization in `src/scrooge/web/wire.py`. Keep handlers thin and
   delegate calculations to domain services.
3. Update SvelteKit 5 components under `frontend/src/` using existing primitives
   in `frontend/src/lib/ui/` and semantic design tokens (`frontend/src/lib/design/`)
   — never hardcode hex/rgb or raw Tailwind colors.
4. **EN/IT Localization (Mandatory)**: Every user-visible string added or
   changed in `frontend/` must be localized in **both** English (`en.ts`) and
   Italian (`it.ts`) with matching keys, curly `’`, typographic `…`, and concise
   `390px` mobile labels — never hardcode raw display strings.
5. Respect read-only mode (`serve: {read_only: true}`) and authentication
   boundaries: mutating endpoints must continue returning `403` (or `404` for
   `/import`) in read-only mode, and UI must hide/disable mutating controls.
6. Format and verify:
   - `cd frontend && npm run format`
   - `make web-check` (Prettier check, `svelte-check`, Vitest)
   - `make web` (confirm production SPA builds cleanly into `src/scrooge/web/spa/`)
   - `make check` (full Python gate)
7. In the final output JSON, populate `browser_routes` and `media_plan` with the
   exact `/app/...` routes and UI states that the independent `ui_reviewer` and
   Phase 3 media capture should visually verify against synthetic `make dev-db`.

---

## Track 4: `extractor` (New Bank / Broker / Pension Source)

Follow `CONTRIBUTING.md` ("Adding a source") strictly in order:

1. **Redacted fixture first**:
   - Create `tests/fixtures/<name>/` with a **completely invented** redacted
     statement file (invented names, account numbers, IBANs, dates/amounts —
     NEVER real user data). For a text-layer PDF, store its text layer as
     `statement.txt`.
   - Write `tests/fixtures/<name>/expected.json` by hand specifying the exact
     expected transactions, dates (`date` and `booking_date`), balances, and
     period.
2. **Pure extractor module**:
   - Create `src/scrooge/extractors/<name>.py` with pure
     `extract(content: str, source_file: str) -> Extraction`.
   - No I/O, no network, no global state, no `print()`.
   - Reuse helpers in `src/scrooge/extractors/common.py`.
   - Report period (`start`, `end`) and stated balances/totals for
     reconciliation (or explicitly declare `unreconciled` if the export omits
     balances).
   - Raise `ExtractionError` on anything unreadable or malformed — never guess.
3. **Declare `SOURCE` (or `CertificateSource`)** as the last statement of the
   module, using content-only recognition (`recognises=...`, never filename).
4. **Register** in `src/scrooge/router.py` (`SOURCES` or `CERTIFICATES`).
5. **Tests**:
   - Create `tests/extractors/test_<name>.py` using `assert_matches_golden`.
   - Add dedicated tests for every row kind in the format and every refusal /
     `ExtractionError` branch.
   - Verify `tests/extractors/test_sources.py` passes (ensures no cross-source
     recognition collisions) and full `make check` passes.
