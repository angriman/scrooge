# Scrooge Software Factory (`scrooge-factory`)

An Antigravity project skill that automates `angriman/scrooge` work from GitHub Issues to verified, independently reviewed Pull Requests — while preserving Scrooge's privacy, determinism, and coverage invariants.

Antigravity auto-discovers this skill from `.agents/skills/scrooge-factory/SKILL.md` as soon as you pull the repository. All runtime clones, work packets, logs, and browser tools stay in git-ignored `.agents/state/scrooge-factory/`.

## Architecture

The factory enforces a strict **3-phase boundary**:

1. **Phase 1 — Intake (parent chat):** Fetches GitHub issues/PRs via `gh`, transitions `factory:*` labels, and creates a self-contained local clone via `git clone --no-local` inside `.agents/state/scrooge-factory/runs/`. Because `git clone` copies only git-tracked files, personal `users/`, statements, databases, `.env`, and `Makefile.local` physically cannot enter any agent sandbox.
2. **Phase 2 — Multi-agent engineering loop (`run_workflow`, 100% offline):**
   - **Automatic DAG & waves** when 2+ issues are queued (`dag_workflow.py`): detects explicit (`Depends on #N`, `Blocked by #N`) and semantic dependencies, applies transitive reduction, defers diamond joins, and schedules clean single-parent stacked PR waves.
   - **Conditional Mini-Plan:** Runs a fast read-only plan for cross-stack, architectural, UI design, or extractor issues (applying `scrooge-ui` Workflow B & checklist on UI issues); skips for small focused fixes or issues that already have an approved `factory plan` comment.
   - **Visual UI bug reproduction:** For visual/interactive UI bugs, captures a `before.png` and per-step DOM measurements (`boundingBox`, `overflowX`, computed styles) against synthetic `make dev-db` before touching code.
   - **Deterministic gates (`factory_ctl.py run-gates`):** Enforces git hygiene, zero hardcoded `/Users/` paths, append-only migrations, no lowered coverage floors or unexplained `# noqa`/`# type: ignore`, full `make check` (90% global / 100% strict-cover), and offline frontend `format:check`, `check`, `test`, and `build` when `frontend/` is touched.
   - **Independent zero-memory reviewers:** `spec` (`flash`), `invariant` (`pro`), and `privacy` (`flash`) review every diff from scratch — plus a dedicated 4th **`ui` reviewer (`pro`)** powered by `.agents/skills/scrooge-ui/` (7-dimension design-system/a11y audit + Night/Alpine/Mobile visual check against synthetic `make dev-db`) whenever `track == "ui"` or `frontend/` is modified. Any blocking finding triggers an automated fix cycle (up to `max_fix_cycles: 3`).
3. **Phase 3 — Visual Preview & Publish (parent chat):**
   - For approved PRs touching `frontend/`, builds synthetic `make dev-db`, runs headless Playwright + optional `ffmpeg` (`scripts/capture_media.mjs`) to capture a 2× retina `after.png` (plus Before/After comparison when reproduced and a smooth 12fps cursor-tracked `interaction.gif` when interactions changed), uploads assets to an auto-pruned orphan `pr-media` branch, and embeds them inline under `## Visual Preview`.
   - Pushes the branch, opens a Ready PR (or Draft PR if blocked), transitions labels (`factory:needs-review` or `factory:blocked`), schedules background squash-merge once GitHub CI passes for approved PRs targeting `main` (preferring GitHub native auto-merge and falling back to a detached background CI watcher under `.agents/state/scrooge-factory/logs/`), and cleans up the clone.

## Prerequisites

1. **GitHub CLI authenticated:**
   ```sh
   gh auth login
   ```
2. **Scrooge Python + OCR + frontend tooling:**
   ```sh
   make sync
   make ocr
   (cd frontend && npm ci)
   ```
3. **Optional — PR visual previews (screenshots + animated interaction GIFs):**
   ```sh
   # Install Playwright + Chromium into git-ignored .agents/state/scrooge-factory/tools/
   python3 .agents/skills/scrooge-factory/scripts/factory_ctl.py --workspace . setup-media

   # Optional: install ffmpeg for 12fps interaction GIFs (without it, 2x PNG screenshots still work)
   brew install ffmpeg   # macOS
   # or: sudo apt install ffmpeg   # Debian/Ubuntu
   ```
4. **Antigravity project settings:**
   - Open this repo in Antigravity — `.agents/skills/scrooge-factory` is loaded automatically.
   - For unattended `factory drain` runs, allow terminal commands / `git` & `gh` in Phase 1 & 3 (or disable project Sandbox Mode) and optionally enable **Keep computer awake**.

## Chat Commands

Say any of these directly in Antigravity chat:

| Command | What it does |
| --- | --- |
| `factory init` | Creates/verifies the 5 `factory:*` GitHub labels, checks prerequisites, and installs Playwright media tools if missing. |
| `factory status` | Shows queued issues (`factory:plan`, `factory:ready`, `factory:in-progress`, `factory:blocked`) and open `factory/issue-*` PRs with CI and unresolved review counts. |
| `factory plan #N` / `factory plan --all` | Posts a read-only implementation plan comment (with optional visual repro for UI bugs) for human approval. |
| `factory run #N [#M ...]` | Runs the full pipeline on one or more issues (automatically builds an execution DAG and stacked PR waves for 2+ issues). |
| `factory drain [--max K]` | Builds the execution DAG across all `factory:ready` issues and drains them wave by wave. |
| `factory respond [#PR \| --all]` | Addresses unresolved human PR review comments and failed CI checks on open factory PRs. |
| `factory audit [focus]` | Read-only codebase sweep proposing ranked candidate issues (only creates GitHub issues you explicitly select). |

## Configuration

Edit [config.json](./config.json) to tune behavior:

- `max_parallel_issues`: Max concurrent issues per wave (default `3`).
- `max_fix_cycles`: Max implementer <-> reviewer retry cycles before opening a Draft PR (default `3`).
- `auto_merge` / `auto_merge_method` / `auto_merge_timeout_sec` / `auto_merge_poll_sec` / `auto_merge_grace_sec`: Controls automatic background squash-merge after CI passes on approved PRs targeting `main` (default `true`, `"squash"`, 30m timeout, 15s poll, 120s grace for CI registration). Pass `--no-auto-merge` to `publish-pr`/`publish-wave`/`publish-respond` for one-off manual review, or run `factory_ctl.py auto-merge --pr <N> --background` directly.
- `pr_media_enabled` / `pr_media_branch` / `pr_media_keep`: Controls automatic Playwright visual previews (stored on orphan branch `pr-media`, pruned to newest `30` issues).
- `stages`: Per-stage engine and model (`inherit`, `pro`, `flash`). Every stage defaults to native Antigravity (`"engine": "antigravity"`), and any stage can be switched to an external CLI (`claude`, `codex`, `gemini`) via `external_cli_adapters`.

## Testing the Factory Control Plane

The control plane has its own zero-dependency `unittest` suite (separate from Scrooge's `pytest` suite):

```sh
python3 -m unittest discover -s .agents/skills/scrooge-factory/tests -v
```
