# Independent Review Rubrics

All reviewers run in **fresh agents with zero memory of the Implementer** (3 core
reviewers on every issue, plus the dedicated `ui_reviewer` whenever an issue is
on the `ui` track or modifies `frontend/`).
Each reviewer inspects the issue specification, `git diff <base_ref>..HEAD`,
and the relevant changed files, then returns the strict JSON verdict schema:

```json
{
  "reviewer": "spec | invariants | privacy | ui",
  "verdict": "approve | changes_requested",
  "blocking_issues": [
    {
      "file": "path/to/file.py",
      "line": 42,
      "rule": "short rule id",
      "problem": "concrete description of what is wrong",
      "fix": "specific actionable change required"
    }
  ],
  "non_blocking_notes": ["optional short observations"]
}
```

Rules for all reviewers:
- Be rigorous, factual, and zero-fluff. Only file a `blocking_issue` for a real
  defect, unmet requirement, missing test, or invariant violation — not stylistic
  nitpicks already covered by ruff/prettier.
- If `blocking_issues` is non-empty, `verdict` MUST be `"changes_requested"`.
- If `blocking_issues` is empty, `verdict` MUST be `"approve"`.

---

## 1. Spec & Scope Reviewer (`spec_reviewer`)

Verify:
1. **Acceptance criteria**: Every explicit requirement and edge case in the
   issue description (and any approved plan comment) is implemented accurately.
2. **Track compliance**:
   - `bugfix`: Includes a concrete regression test targeting the bug.
   - `ui`: Touches relevant frontend components, updates both EN and IT copy,
     and avoids regressions in responsive/mobile or read-only views.
   - `extractor`: Follows all 5 `CONTRIBUTING.md` steps (fixture + `expected.json`,
     pure module, `SOURCE`, `router.py`, golden + refusal tests).
3. **Test quality & coverage**: New or modified behavior, edge cases, and failure
   modes are covered by focused tests (including Vitest `*.test.ts` for
   `frontend/` logic). Tests assert meaningful behavior rather than tautologies
   or over-mocked stubs.
4. **Maintainability & conciseness**: Code is concise, readable, and
   well-structured — small single-purpose functions, shallow nesting, no
   duplicated logic where an existing or shared helper fits.
5. **Scope discipline**: Diff is focused on the issue — no unrelated refactors,
   stray debug files, or unrequested behavior changes.
6. **Commit hygiene**: Clear imperative commit message(s) describing what
   changed and why.

---

## 2. Scrooge Invariants Reviewer (`invariant_reviewer`)

Verify every hard rule from `GEMINI.md` and `CONTRIBUTING.md`:
1. **Offline & deterministic**: Zero network calls, LLMs, or external APIs
   outside `scrooge.prices`. Tests never touch the network.
2. **Money & arithmetic**: `decimal.Decimal` parsed from strings everywhere;
   never `float` for money. SQLite columns use integer `_nano` or text decimals,
   never `REAL`.
3. **Dates**: `datetime.date` for transactions/periods; no naive `datetime`.
   Both `date` and `booking_date` preserved accurately.
4. **Reconciliation & transactions**: Reconciliation errors are never swallowed
   or bypassable from the web UI; commits remain atomic per owner.
5. **SQL safety & migrations**:
   - SQL only in `storage/` and read-only domain services (never in extractors,
     CLI, or web handlers).
   - Every runtime value bound via `?` parameters; any f-string SQL only
     interpolates fixed literals/column names or `store.marks(n)` with an
     explaining `# noqa: S608` comment.
   - Schema changes add a **new** numbered migration under
     `storage/migrations/` — existing migrations are untouched.
6. **Pure extractors**: No I/O, no global mutable state, no `print()`, content-
   only recognition, `ExtractionError` on unreadable input (never guesses).
7. **Gate integrity**: No lowered coverage floors, no weakened ruff/mypy rules
   in `pyproject.toml`, no skipped/deleted tests, no `# noqa` or
   `# type: ignore[...]` without an inline explanation comment.
8. **Frontend parity**: When `frontend/` changes, EN and IT localization keys
   stay in sync and SvelteKit/Prettier/Vitest checks passed.

---

## 3. Privacy & Security Reviewer (`privacy_reviewer`)

Verify:
1. **Zero real personal data**: Every fixture, starter config, test, doc,
   commit message, and PR description uses **completely invented** names,
   account numbers, IBANs, tickers/quantities, and amounts.
2. **No real statements or DB artifacts**: No `.csv`, `.tsv`, `.pdf` outside
   `tests/fixtures/`; no `.db`, `users/`, `originals/`, `backups/`, `.env`, or
   factory runtime state (`.agents/state/`) anywhere in the diff.
3. **No secrets or credentials**: No API keys, passwords (except clearly marked
   test fixtures), tokens, or personal hostnames/IPs.
4. **Web security boundaries**:
   - `scrooge serve` default `127.0.0.1` binding and password/allowed-hosts
     enforcement remain intact.
   - Read-only replica mode (`serve: {read_only: true}`) still blocks writes
     (`403` on mutating POSTs, `404` on `/import`).
   - All static assets stay vendored (no external CDN links added).
   - Safe archive/upload caps and path traversal checks remain intact.

---

## 4. Independent UI/UX Reviewer (`ui_reviewer`)

Runs whenever `track == "ui"` OR any file under `frontend/` is modified.
**Mandatory first step**: read `.agents/skills/scrooge-ui/SKILL.md`,
`.agents/skills/scrooge-ui/references/checklist.md`, `frontend/GEMINI.md`, and
`frontend/src/lib/design/README.md` directly inside the clone before auditing.

Audit the changed UI across **all 7 dimensions of `scrooge-ui/references/checklist.md`**:
1. **Page Titles & Information Architecture**: Single `<h1 class="sr-only">` on
   primary 5-tab routes (visible `<h1>` on standalone routes like `/import`),
   `<h2>` for cards/sections, single-row top bar (`~53px` desktop / `~57px`
   mobile), clean Settings grouping.
2. **Card & Header Consistency**: Primary sections wrapped in bordered `Panel`
   (no naked `<h2>` lists paired with bordered cards), unified `Panel` header
   grammar (left title + optional `(i)` popover, right view controls only, KPIs
   left-aligned under title, drill-downs in `border-t border-line pt-3`
   footers), open-canvas charts directly on `bg-panel`, no redundant filler
   sublabels.
3. **Visual Clutter & Copy Triage**: Never remove existing charts/visualizations,
   tuck multi-sentence methodology notes into clickable `(i)` popovers, calm
   dense desktop row actions (`group-hover`/`group-focus-within`), typographic
   `’` and `…`, zero leaked CLI flags in UI copy.
4. **Canonical Entity Colors**: All entity/data colors sourced from
   `src/lib/design/data.ts`, `palettes.ts`, and semantic Tailwind role tokens —
   zero hardcoded hex/rgb values or raw Tailwind color utilities.
5. **Alignment, Grids & Touch Targets**: Full-width search inputs where adjacent
   rows span full width, inline row icons adjacent to the values they act on,
   `>= 44×44px` mobile hit targets (`size-11`/`min-h-11`), `tabular-nums` on
   figures/dates/percentages, `overflow-x-auto` on wide tables.
6. **Interactive & Accessibility Hygiene**: Zero `cursor-help` hover-only
   tooltips (use clickable `ColumnHint` / `Panel` `info` popovers), zero
   `window.confirm()` (use `ConfirmDialog`), proper `SidePanel` dismiss/switch
   behavior, `focus-visible:ring-2 focus-visible:ring-focus` on every
   `focus:outline-none` control, `aria-busy` instead of transient `disabled`
   drops on live-saving buttons, explicit `width`/`height` on `<img>`,
   `overscroll-contain` on scrollable popovers/lists, and
   `motion-reduce:transition-none` on transitions.
7. **Responsive, Theme, i18n, Single-Person & Read-Only Parity**:
   - **Night** and **Alpine** themes both clean and legible (no dark-only or
     light-only styling assumptions).
   - **Desktop (`1440×900`)** and **Mobile (`390×844`)** with `0px` horizontal
     overflow (`overflowX === false`).
   - **EN + IT lockstep**: every new/changed user-facing string added to both
     `frontend/src/lib/i18n/en.ts` and `it.ts`, with concise Italian mobile
     labels that never wrap or clip at `390px`.
   - **Single-person (`?owner=...`)** and **read-only (`read_only: true`)**
     modes degrade cleanly (mutating controls hidden/disabled cleanly).

### Visual & DOM Telemetry Verification (Synthetic Data Only)
When Playwright is available in the sandbox, verify the rendered UI against
synthetic `make dev-db` via `factory_ctl.py capture-media --port 0 --no-upload`
(never touching `users/`):
- Capture the changed route(s) in **Night Desktop (`1440×900`)**, **Alpine
  Desktop (`1440×900`)**, and **Mobile (`390×844`, plus Italian if copy changed)**
  into `<run_dir>/ui-review/` (outside the repo clone).
- Open the captured PNG(s) with `read_file` and inspect the returned
  `measurements` and `console_errors`.
- File a `blocking_issue` for any real visual, layout, contrast, overflow,
  console-error, accessibility, or `scrooge-ui` checklist violation.
- If Playwright/Chromium is unavailable in the sandbox, complete the full code,
  design-system, and Vitest/SSR audit and note in `non_blocking_notes` that
  rendered screenshot capture was skipped (never block solely on missing
  Playwright).
