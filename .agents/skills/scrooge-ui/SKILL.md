---
name: scrooge-ui
description: >-
  Methodology for auditing Scrooge's SvelteKit SPA UI/UX and designing new UI changes that match
  its modern minimal fintech design system. Use when reviewing pages for visual/IA/accessibility
  inconsistencies, spawning a UI auditor subagent, designing new components or views under
  frontend/, or verifying Night/Alpine, desktop/mobile, Italian, and single-person layouts.
---

# Scrooge UI Audit & Design Methodology

Repeatable methodology for **(A) auditing existing UI** and **(B) designing new UI changes** in
Scrooge’s SvelteKit SPA (`frontend/`, served at `/app`).

Companion references:
- Always-on invariants: `frontend/GEMINI.md`
- Design tokens & roles: `frontend/src/lib/design/README.md`
- Detailed audit & design rubric: `./references/checklist.md`
- Playwright capture + telemetry script: `./scripts/capture_ui.py`

## Hard Guardrails

1. **Synthetic data only**: Build and serve `output/demo` (`./uv run python -m tests.make_demo_db output/demo`). Never read, screenshot, or cite real user data (`users/`, personal DBs/statements).
2. **Preserve all visualizations**: Never remove charts or data views when simplifying a page unless the user explicitly asks to remove them.
3. **Propose before major changes**: Present visual findings and concrete options before applying structural or cross-page UI edits.
4. **Dedicated preview port**: Serve on `--port 8769` (never `8765`) and always restart `scrooge serve` after `make web` (it caches `src/scrooge/web/spa/index.html` at startup).
5. **Visual, concise communication**: Summarize findings and changes in plain visual language (what looks/behaves differently and what to look for), not raw class names or code symbols.

---

## Workflow A: Auditing Existing UI

Run this workflow when auditing a page, a release, or the full SPA.

### Step 1 — Build & Serve Synthetic Demo
1. Ensure the synthetic demo DB exists:
   `./uv run python -m tests.make_demo_db output/demo`
2. Build the SPA (`make web`) and start the demo server as a background daemon on port `8769`:
   `./uv run scrooge serve --config output/demo/scrooge.yaml --rules output/demo/rules.yaml --instruments output/demo/instruments.yaml --port 8769`

### Step 2 — Capture Full Visual & Telemetry Matrix
Run `./scripts/capture_ui.py` to capture Night + Alpine × Desktop (`1440×900`) + Mobile (`390×844`) across all routes, plus single-person (`?owner=Lukas`) and Italian (`IT`) mobile (`390×844`):
```bash
./uv run --with playwright python .agents/skills/scrooge-ui/scripts/capture_ui.py \
  --out <artifact_dir>/screenshots/baseline --port 8769
```
Check the telemetry summary for:
- `overflowX > 0`, console/page errors, missing `<h1>` or duplicate `<h1>`s
- Mobile header height (target `~56px`) and mobile small targets (`< 40px`)
- `<img>` tags missing `width`/`height`

### Step 3 — Delegate Parallel Independent Audits (Subagents)
Launch two specialized subagents in parallel so code-level and visual/interactive checks happen without polluting the main context:

1. **Code & Pattern Auditor** — define and invoke `scrooge-ui-auditor` (read-only):
   - Call `define_subagent` with:
     - `Name`: `"scrooge-ui-auditor"`
     - `Description`: `"Read-only UI/UX, design-system, consistency, and accessibility auditor for Scrooge frontend/"`
     - `EnableWriteTools`: `false`
     - `SystemPrompt`: Instruct it to read `frontend/GEMINI.md`, `frontend/src/lib/design/README.md`, and `.agents/skills/scrooge-ui/references/checklist.md`, then audit target files under `frontend/src/` across all 7 checklist dimensions, returning concrete file+line findings ranked by severity (High / Medium / Polish).
   - Invoke with `invoke_subagent(TypeName="scrooge-ui-auditor", Role="UI Consistency & A11y Auditor", Prompt=...)`.
2. **Live Interactive Reviewer** — invoke `browser` subagent (`Model="flash"`):
   - Navigate `http://127.0.0.1:8769/app` through desktop and `390×844` mobile, Night and Alpine, EN and IT, and `?owner=Lukas`.
   - Test live interactions: hover/click chart scrubbing, clickable `ColumnHint` & `(i)` popovers, `SidePanel` open/close focus return, `ConfirmDialog` flows, Settings groups & `RuleRow` hover reveal, and single-person mode.

### Step 4 — Visual Inspection & Proposal
1. Inspect key screenshots directly with `read_file` (above-the-fold desktop Night & Alpine, full pages, Italian `390px` mobile, single-person view).
2. Synthesize findings into a concise visual audit grouped by the 7 dimensions in `./references/checklist.md`:
   - Page Titles & IA
   - Card & Header Consistency
   - Visual Clutter & Copy Triage
   - Canonical Entity Colors
   - Alignment, Grid & Touch Targets
   - Interactive & Accessibility Hygiene
   - Responsive, Theme, i18n & Single-Person Parity
3. Propose concrete options (with a clear recommendation) and wait for user approval before editing.

---

## Workflow B: Designing & Implementing New UI Changes

Follow this workflow whenever adding a new page, card, chart, filter, dialog, or polish pass.

### Step 1 — Design Against the Pattern Before Coding
Check your design against `./references/checklist.md`:
1. **Page shell**: Does each primary route keep a semantic `<h1 class="sr-only">` (since the active nav tab already names it) and render a compact top utility bar only when page-level controls exist (or a visible `<h1>` on standalone routes outside the 5-tab nav like `/import`)?
2. **Card framing**: Is every primary section/list wrapped in `Panel` (`border border-line bg-panel`)? Are related visual + tabular views of the same subject unified inside one card (like `Securities` treemap + `HoldingsList`, or Brokers + Pensions inside one `Accounts` card) instead of split into a card + naked `<h2>` list?
3. **Header & footer rhythm**: Left = visible `h2` title + optional `(i)` popover (`info` prop on `Panel`). Right (`actions`) = view controls only (never detached top-right headline numbers); place card KPIs left-aligned directly under the title (`text-figure`), and place drill-down `→` links and overflow counts in `border-t border-line pt-3` card footers. Hero cards place `As of <date>` / period range top-right. No redundant filler sublabels. Paired side-by-side cards use `flex flex-col` with matching `border-t border-line pt-3` footers where appropriate.
4. **Open-canvas charts**: Draw charts directly on `bg-panel` with a hairline divider legend — never wrap charts in a nested `bg-sunken` border box.
5. **Canonical colors**: Route all entity colors through `src/lib/design/data.ts` & `palettes.ts` (`assetColor`, `personColorMap`, `stableColorMap`), never ad-hoc hex/Tailwind palette values or rank-only indices.
6. **Controls & alignment**:
   - Use `ColumnHint` (`src/lib/ui/ColumnHint.svelte`) for column-header explanations — never `cursor-help` hover-only `title`.
   - Use `ConfirmDialog` (`src/lib/ui/ConfirmDialog.svelte`) — never `window.confirm()`.
   - Use `Notice`, `Button`, `Segmented`, `Dialog`, `SidePanel`, `Field` from `src/lib/ui/`.
   - Keep desktop inline row action icons close to the value they act on (`md:justify-start gap-1`, dimmed at rest and revealed on hover/focus); enforce `44×44px` mobile hit targets (`size-11` / `min-h-11`) flush-aligned with adjacent numbers.
7. **Localization**: Add every user-facing string to both `en.ts` and `it.ts` in lockstep (curly `’`, typographic `…`, concise mobile labels for `390px`).

### Step 2 — Implement in Focused Batches
- Group changes cleanly (Tokens/Primitives -> Primary Views -> Secondary Views & Tests).
- Read existing `*.test.ts` files for touched components before altering DOM structure or copy, and add/update unit tests alongside every behavior change.

### Step 3 — Verify & Compare Before/After
1. Run full frontend gates and rebuild:
   `cd frontend && npm run format && cd .. && make web-check && make web`
2. Restart `scrooge serve` on port `8769` so the newly hashed SPA bundle is loaded.
3. Capture after-screenshots with diff against baseline:
   ```bash
   ./uv run --with playwright python .agents/skills/scrooge-ui/scripts/capture_ui.py \
     --out <artifact_dir>/screenshots/after \
     --baseline <artifact_dir>/screenshots/baseline \
     --port 8769
   ```
4. Visually inspect the updated screenshots via `read_file` across Night/Alpine, Desktop/Mobile, IT mobile, and single-person mode — fix any misalignment immediately.
5. Share a concise **visual** summary (what changed on screen + what to look for on `http://127.0.0.1:8769/app`).
