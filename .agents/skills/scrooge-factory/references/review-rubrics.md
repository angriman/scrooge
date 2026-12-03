# Independent Review Rubrics

All three reviewers run in **fresh agents with zero memory of the Implementer**.
Each reviewer inspects the issue specification, `git diff origin/main..HEAD`,
and the relevant changed files, then returns the strict JSON verdict schema:

```json
{
  "reviewer": "spec | invariants | privacy",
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
