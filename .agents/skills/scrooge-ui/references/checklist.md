# Scrooge UI Audit & Design Checklist

Use this 7-dimension rubric when running `scrooge-ui-auditor` or designing new UI under `frontend/`.

## 1. Page Titles & Information Architecture
- Every top-level page renders **exactly one** visible `<h1>` (`text-heading font-medium text-ink`) in a consistent `mb-5 flex flex-wrap items-center justify-between gap-3` top bar matching its nav tab.
- Page-level range pills or primary page actions (`Record balance`, `Download as CSV`, `Holdings | Payouts`) sit cleanly in that top bar.
- First-card headings inside `HeroHeader` or summary sections use `<h2>`, never a second `<h1>`.
- Top global bar stays a single slim row (`~53px` desktop, `~57px` mobile); hide contextually irrelevant controls (e.g. owner switcher on Settings); mobile uses the 5-tab bottom bar (`pb-22` clearance on `<main>`).
- Settings sections remain grouped into clear categories (`General`, `Classification`, `Portfolio & data`) on desktop and mobile `<optgroup>`.

## 2. Card & Header Consistency
- Every primary section or list sits inside a bordered `Panel` (`rounded-panel border border-line bg-panel p-4 sm:p-5`). No naked floating `<h2>` headers above separate bordered lists.
- Related views of the same concept share one card (e.g. Securities treemap + Holdings rows separated by a hairline `border-t border-line`).
- `Panel` headers follow one grammar:
  - **Left**: `text-title font-medium text-ink` heading + optional `(i)` popover (`info` prop).
  - **Right (`actions`)**: segmented control, navigation link, headline KPI figure, or `As of` date.
  - **No filler sublabels**: omit redundant notes (`Of net worth, by type`, `Of securities`, `"Saved in scrooge.yaml"` on editable settings). Keep read-only / missing-config warnings visible.
- Side-by-side paired cards (`Allocation` & `Holdings`, `How net worth moved` & `Spending`, `Recurring` & `Who paid`) match in header height and bottom footer alignment (`flex flex-col` + `border-t border-line pt-3`).
- Charts sit directly on `bg-panel` (open canvas, no `bg-sunken` inner border frame) with a clean hairline divider footer for legends.

## 3. Visual Clutter & Copy Triage
- Never remove existing charts or visualizations when decluttering.
- Collapse empty toolbars conditionally (`{#if hasToolbarContent}`) so blank voids never appear.
- Move multi-sentence methodology explanations (TWR, Pensions, Costs, Brokers) into `(i)` popovers.
- Calm dense action columns on desktop (e.g. `RuleRow` secondary buttons revealed on `group-hover` / `group-focus-within`, always visible on mobile).
- Use curly apostrophes (`’`), typographic ellipses (`…`) on search/choice placeholders, and proper spacing around punctuation/separators (` · `, `, `).

## 4. Canonical Entity Colors
- Always source colors from `src/lib/design/data.ts` and semantic CSS tokens (`palette.css` / `night.css` / `alpine.css`):
  - Asset classes -> `assetColor()`
  - Liquidity -> `liquidityColor()`
  - People -> `personColorMap(sessionPeopleOrder)`
  - Accounts / currencies / attribution slices -> `stableColorMap()` (hashed/sorted deterministically, never dependent on current-range sort rank)
- Disambiguate colliding long instrument labels (e.g. funds sharing a prefix) with account/ISIN suffixes.
- Never hardcode hex/rgb or raw Tailwind color utilities in components (`theme.css` clears Tailwind defaults).

## 5. Alignment, Grids & Touch Targets
- Keep search inputs full width when adjacent filter rows or tables span full width.
- Pin desktop row action icons into straight vertical columns (`md:justify-between`, e.g. Category `✏️` and Account `📄` in `TransactionRow`).
- Enforce `>= 44×44px` interactive targets on mobile (`size-11` / `min-h-11`), with icon edges flush-aligned against adjacent figures (`-mr-3.5` on `size-11` with `size-3.5` icon).
- Align metadata chips/dates vertically: use structured multi-column tables when full width (single-person `Recurring`) and fixed-width date/cadence slots when paired (`min-w-22`, `min-w-18`).
- Use `tabular-nums` on all numeric figures, dates, and percentages.

## 6. Interactive & Accessibility Hygiene
- **Zero `cursor-help` hover-only tooltips**: Use clickable `ColumnHint` (`src/lib/ui/ColumnHint.svelte`) or `Panel` `info` popovers for column headers and terms.
- **Zero `window.confirm()`**: Always use `ConfirmDialog` (Bits UI `AlertDialog`, focuses Cancel on `tone="danger"`).
- **Visible keyboard focus**: Every `focus:outline-none` control must pair with `focus-visible:ring-2 focus-visible:ring-focus` (or `focus-visible:outline-2`).
- **Sparkline & chart keyboard access**: Support `ArrowLeft`, `ArrowRight`, `Home`, `End`, `Escape` + `onpointerdown` scrubbing with `aria-live="polite"`.
- **Safe navigation & performance**: Guard unsaved form state (`beforeNavigate` + `beforeunload` on Import), add `width`/`height` + `loading="lazy"` on logos, `overscroll-contain` on scrollable popovers, `content-visibility: auto` on long row lists, and `motion-reduce:transition-none` on transitions.

## 7. Responsive, Theme, i18n & Single-Person Parity
- Verify **Night** and **Alpine** themes (token contrast enforced by `tokens.test.ts`).
- Verify **Desktop (`1440×900`)** and **Mobile (`390×844`)** with `overflowX === 0`.
- Verify **Italian (`IT`)** at `390×844` (bottom nav uses compact `'Flussi'`, no wrapped tabs or clipped pills).
- Verify **Single-person mode** (`?owner=Lukas`): owner-only widgets (`Who paid`, `By person`) hide cleanly, full-width `Recurring` table renders without holes, and titles read naturally.
