# Scrooge Frontend — UI/UX Rules & Design Invariants

Applies to all SvelteKit SPA work under `frontend/` (served at `/app`).
For token layers and roles, see `src/lib/design/README.md`.
For the full UI audit, subagent review, and new-feature design workflow, load the `scrooge-ui`
skill (`.agents/skills/scrooge-ui/SKILL.md`).

## Aesthetic Direction

**Modern minimal fintech** (obsidian cool-slate **Night** + crisp daylight **Alpine**):
high data-to-ink ratio, vendored `IBM Plex Sans`, tabular numerals everywhere, unified `1px`
`border-line` surfaces, and open-canvas charts (no box-in-box frames).

## Non-Negotiable UI/UX Invariants

- **Keep all visualizations**: Never remove existing charts or data views (e.g. Allocation donut,
  treemap, Sankey, sparklines) when simplifying or decluttering a page.
- **Unified page title bars**: Every top-level page leads with the same top bar
  (`mb-5 flex flex-wrap items-center justify-between gap-3`) containing a visible
  `<h1 class="text-heading font-medium text-ink">` matching its nav tab on the left and the
  page’s primary range picker or action button on the right. First-card labels underneath use `<h2>`.
- **Unified card & header grammar**:
  - Every primary section or list sits inside a `1px` `border-line` `Panel` (do not pair a
    bordered card with a floating naked `<h2>` list for the same subject — e.g. Securities +
    Holdings share one card; Accounts sits in a `Panel`).
  - `Panel` headers follow one layout: visible left-aligned `h2` title + optional `(i)` popover
    for methodology notes; right-aligned `actions` slot for controls, links, headline KPIs, or
    `As of` dates.
  - Drop redundant filler sublabels (`Of net worth, by type`, `Of securities`, `"Saved in
scrooge.yaml"` on editable settings). Never hide a top summary card’s title with `sr-only`.
  - Side-by-side paired cards must align in header rhythm and footer structure (`flex flex-col`
    with matching `border-t border-line pt-3` footers where applicable).
- **Canonical entity colors**: Assign range-independent colors for asset classes, people,
  accounts, and instruments via `src/lib/design/data.ts` (`assetColor`, `personColorMap`,
  `stableColorMap`). Never color entities purely by current-range rank.
- **Alignment & touch targets**:
  - Keep search inputs full width when adjacent filter chips or tables span full width.
  - Pin desktop row action icons into straight vertical columns (`md:justify-between`); keep
    mobile interactive targets at least `44×44px` (`size-11` / `min-h-11`) while aligning icon
    edges flush with adjacent figures.
  - Use aligned table columns for full-width lists and fixed-width metadata slots for paired
    lists so chips and pills never zig-zag vertically.
- **Accessible, clickable interactions**:
  - Never use non-clickable `cursor-help` tooltips on column headers or labels — use clickable
    `ColumnHint` / Bits UI `Popover` triggers.
  - Never use native `window.confirm()` — always use `ConfirmDialog` (Bits UI `AlertDialog`).
  - Every `focus:outline-none` control must include `focus-visible:ring-2 focus-visible:ring-focus`
    (or `focus-visible:outline-2`).
  - Add `width`/`height` on `<img>`, `overscroll-contain` on scrollable popovers,
    `motion-reduce:transition-none` on transitions, and keyboard arrow scrubbing on sparklines.
- **EN + IT parity**: Keep `en.ts` and `it.ts` in lockstep, use typographic apostrophes (`’`) and
  ellipses (`…`), and verify Italian mobile (`390px`) labels never wrap or overflow.

## Preview, Verification & Reporting

- **Synthetic demo only**: Verify against synthetic demo data (`make demo` -> `output/demo`),
  never real user data.
- **Dedicated preview port**: Serve local previews on a non-default port (e.g. `--port 8769`,
  never colliding with `8765`). Always restart `scrooge serve` after `make web` because it caches
  `src/scrooge/web/spa/index.html` at startup.
- **Verification matrix**: Visually check Night + Alpine, Desktop (`1440×900`) + Mobile
  (`390×844`), Italian (`IT`) mobile, and single-person (`?owner=...`) views.
- **User summaries**: When proposing changes, summarizing edits, or sharing a live preview,
  describe changes **visually and concisely** (what changes on screen and what to look for), not
  as a list of code identifiers. Propose structural or visual redesigns before editing.
