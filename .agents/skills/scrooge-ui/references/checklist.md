# Scrooge UI Audit & Design Checklist

Use this 7-dimension rubric when running `scrooge-ui-auditor` or designing new UI under `frontend/`.

## 1. Page Titles & Information Architecture
- The active nav tab (desktop top bar + mobile bottom bar) already names each primary route: render **exactly one** semantic `<h1 class="sr-only">` per primary route (or a visible `<h1>` on standalone routes outside the 5-tab nav such as `/import`), and only render a compact top utility bar when the page has page-level controls (`Holdings | Payouts`, range pickers).
- First-card headings inside `HeroHeader` or summary sections use `<h2>`, never a second `<h1>`; default `<EmptyState>` uses `level="h2"`.
- Top global bar stays a single slim row (`~53px` desktop, `~57px` mobile) with `0px` horizontal overflow even when optional selectors are enabled; hide contextually irrelevant controls (e.g. owner switcher on Settings); mobile uses the 5-tab bottom bar (`pb-22` clearance on `<main>`).
- Settings sections remain grouped into clear categories (`General`, `Classification`, `Portfolio & data`) with semantic `role="group"` / `aria-labelledby` on desktop and `<optgroup>` on mobile.

## 2. Card & Header Consistency
- Every primary section or list sits inside a bordered `Panel` (`rounded-panel border border-line bg-panel p-4 sm:p-5`). No naked floating `<h2>` headers above separate bordered lists.
- Related views of the same concept share one card (e.g. Securities treemap + Holdings rows separated by a hairline `border-t border-line`; Brokers + Pensions inside one `Accounts` card; Accounts timeline inside a `Panel`).
- `Panel` headers follow one grammar:
  - **Left**: `text-title font-medium text-ink` heading + optional `(i)` popover (`info` prop). Title/note wrapper uses flexible width so long subtitles never force `actions` onto a second line on desktop.
  - **Right (`actions`)**: view controls only (segmented control, range picker, primary card CTA) — never detached top-right headline numbers. Place card KPI figures left-aligned directly under the title (`text-figure`) and place drill-down links (`→`) and overflow counts in `border-t border-line pt-3` card footers.
  - **Hero cards** (`NetWorthCard`, `PerformanceHero`, `MarginDebt`, `Household payouts`) share one header grammar: title + top-right `As of <date>` or period range (`On <date>` on hover), `text-hero` balance, and compact delta + `(i)` popover (secondary breakdown metrics tucked inside the `(i)` popover).
  - **No filler sublabels**: omit redundant notes (`Of net worth, by type`, `Of securities`, `"Saved in scrooge.yaml"` / `"This browser"` on editable settings) and avoid double-boxing single-control Settings cards. Keep read-only / missing-config warnings visible without repeating the global banner.
- Side-by-side paired cards (`Allocation` & `Holdings`, `How net worth moved` & `Spending`, `Recurring` & `Who paid`) match in header height and bottom footer alignment (`flex flex-col` + `border-t border-line pt-3`).
- Charts sit directly on `bg-panel` (open canvas, no `bg-sunken` or inner border frame) with consistent Y-axis placement and a clean hairline divider footer for legends.

## 3. Visual Clutter & Copy Triage
- Never remove existing charts or visualizations when decluttering.
- Collapse empty toolbars conditionally (`{#if hasToolbarContent}`) and hide desktop-only chart legends/range controls on mobile when their chart is hidden.
- Move multi-sentence methodology explanations (TWR, Pensions, Costs, Brokers) into clickable `(i)` popovers.
- Calm dense action columns on desktop (e.g. `RuleRow` secondary buttons revealed on `group-hover` / `group-focus-within`, always visible on mobile; keep a sole action button visible at rest).
- Use curly apostrophes (`’`), typographic ellipses (`…`) on search/choice placeholders, proper spacing around punctuation/separators (` · `, `, `), and never leak internal CLI flags into UI copy.

## 4. Canonical Entity Colors
- Always source colors from `src/lib/design/data.ts`, `palettes.ts`, and semantic CSS tokens (`palette.css` / `palettes.css` / `night.css` / `alpine.css`):
  - Asset classes -> `assetColor()` (configurable across presets and per-asset overrides)
  - Liquidity -> `liquidityColor()`
  - People -> `personColorMap(sessionPeopleOrder)`
  - Accounts / currencies / spending categories / attribution slices -> `stableColorMap()` (hashed/sorted deterministically with palette- & override-aware collision reservations, never dependent on current-range sort rank)
- Disambiguate colliding long instrument labels (e.g. funds sharing a prefix) by shortening the prefix before appending an account/ISIN suffix so legend truncation never clips the discriminator.
- Keep color swatches at full opacity (no washed-out alpha on unselected swatches) and ensure tinted surfaces (such as treemap tiles) maintain `>= 4.5:1` WCAG AA contrast for caption text in both Night and Alpine.
- Never hardcode hex/rgb or raw Tailwind color utilities in components (`theme.css` clears Tailwind defaults).

## 5. Alignment, Grids & Touch Targets
- Keep search inputs full width when adjacent filter rows or tables span full width.
- Keep inline row action icons close to the value they act on (`md:justify-start gap-1`, subtly dimmed at rest on desktop and revealed on row hover/focus) so they never look attached to the adjacent column.
- Enforce `>= 44×44px` interactive targets on mobile (`size-11` / `min-h-11`), with icon edges flush-aligned against adjacent figures (`-mr-3.5` on `size-11` with `size-3.5` icon).
- Align metadata chips/dates vertically: use structured multi-column tables when full width (single-person `Recurring`) and fixed-width date/cadence slots when paired; wrap wide multi-column tables in `overflow-x-auto`.
- Use `tabular-nums` on all numeric figures, dates, and percentages.

## 6. Interactive & Accessibility Hygiene
- **Zero `cursor-help` hover-only tooltips**: Use clickable `ColumnHint` (`src/lib/ui/ColumnHint.svelte`, with a concise trigger `aria-label`) or `Panel` `info` popovers for column headers and terms.
- **Zero `window.confirm()`**: Always use `ConfirmDialog` (Bits UI `AlertDialog`, focuses Cancel on `tone="danger"`).
- **`SidePanel` interaction**: Dismisses on `Escape` and outside click; clicking another `[aria-haspopup="dialog"]` trigger switches in place; clicking inside nested dialogs, dialog overlays, selects, or popovers keeps the underlying `SidePanel` open.
- **Visible & preserved keyboard focus**: Every `focus:outline-none` control must pair with `focus-visible:ring-2 focus-visible:ring-focus` (or `focus-visible:outline-2`). Use `aria-busy` + in-flight guards rather than transient HTML `disabled` on live-saving buttons so focus never drops to `<body>`. Use Bits UI `RadioGroup` for multi-option radio sets (roving `tabindex` + arrow keys).
- **Sparkline & chart keyboard access**: Support `ArrowLeft`, `ArrowRight`, `Home`, `End`, `Escape` + `onpointerdown` scrubbing with a single persistent `aria-live="polite"` formatted readout (never nest focusable controls inside `<svg role="img">`).
- **Safe navigation & performance**: Guard unsaved form state (`beforeNavigate` + `beforeunload` on Import), add `width`/`height` + `loading="lazy"` on logos, `overscroll-contain` on scrollable popovers/lists, `content-visibility: auto` on long row lists, and `motion-reduce:transition-none` on transitions.

## 7. Responsive, Theme, i18n & Single-Person Parity
- Verify **Night** and **Alpine** themes (token contrast enforced by `tokens.test.ts`).
- Verify **Desktop (`1440×900`)** and **Mobile (`390×844`)** with `overflowX === 0`.
- Verify **Italian (`IT`)** at `390×844` (bottom nav uses compact `'Flussi'`, no wrapped tabs or clipped pills).
- Verify **Single-person mode** (`?owner=Lukas`): owner-only widgets (`Who paid`, `By person`) hide cleanly, full-width `Recurring` table renders without holes, and titles read naturally.
