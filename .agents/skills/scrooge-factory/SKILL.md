---
name: scrooge-factory
description: >-
  Chat-triggered software factory for angriman/scrooge. Use when the user asks to
  run factory commands (factory init, factory status, factory plan, factory run,
  factory drain, factory respond, factory audit) or automate GitHub Issues into
  verified, independently reviewed Pull Requests.
---

# Scrooge Software Factory

Automates work on `angriman/scrooge` from GitHub Issues to verified, independently
reviewed Pull Requests using a strict **3-phase architecture** that keeps all
GitHub/remote git operations in the parent chat turn and runs the multi-agent
engineering loop inside Antigravity `run_workflow` over self-contained,
privacy-isolated local clones.

All scripts and references live relative to this skill directory:
- Helper CLI: `./scripts/factory_ctl.py` (stdlib Python 3.9+, zero dependencies)
- Media capture: `./scripts/capture_media.mjs` (Playwright + optional `ffmpeg`)
- Config: `./config.json`
- Workflows: `./workflows/{dag,plan,implement,respond,audit}_workflow.py`
- References: `./references/{tracks,review-rubrics,browser-smoke}.md`

Let `SKILL_DIR` be the absolute directory containing this `SKILL.md`, and
`CTL="python3 $SKILL_DIR/scripts/factory_ctl.py --workspace $WORKSPACE"`.

## Hard Safety Rules (Never Violate)

1. **Zero access to real user data**: Never read, copy, or reference `users/`,
   real statements, real SQLite databases, `.env`, or `Makefile.local`. Run clones
   are created via `git clone --no-local` so git-ignored personal data physically
   cannot enter any worker sandbox.
2. **Never commit factory runtime state**: Everything under `.agents/state/`
   (clones, work packets, logs, Playwright tools) is strictly git-ignored and
   blocked by `verify-diff`. Never stage or push factory state, logs, or other
   local `.agents/` files.
3. **Autosubmit only after green CI**: Never merge a PR inside `run_workflow` (Phase 2),
   never merge Draft/blocked PRs or stacked PRs targeting non-`main` branches, and never
   merge without passing CI checks. In Phase 3 (`publish-pr` / `publish-respond`), when
   `auto_merge: true` in `config.json`, `factory_ctl.py` automatically schedules background
   squash-merge once CI passes (preferring GitHub native `--auto`, falling back to a detached
   background watcher logged under `.agents/state/scrooge-factory/logs/auto-merge-pr-<N>.log`).
   Pass `--no-auto-merge` to leave a PR open for manual merge.
4. **3-phase boundary**: Never call `gh` or push/fetch remotes inside a
   `run_workflow` script. All GitHub API calls and remote `git` fetches/pushes
   happen in Phase 1 and Phase 3 from the parent chat turn.
5. **Never strand `factory:in-progress`**: If Phase 2 fails unexpectedly or is
   aborted, restore the issue's previous queue label (or apply `factory:blocked`
   with a short diagnostic note) before finishing the turn.

---

## Commands

### `factory init`
Bootstrap labels on GitHub, check local prerequisites, and optionally install media capture tools:
1. Run `$CTL init-labels` (creates the 5 `factory:*` labels idempotently).
2. Run `$CTL preflight` (checks `gh`, `git`, `uv`/`./uv`, `tesseract`, `node`/`npm`, `playwright`, `ffmpeg`).
3. If `playwright_installed` is `false` and `npm` is available, run `$CTL setup-media` to install Playwright + Chromium into git-ignored `.agents/state/scrooge-factory/tools/`.
4. Report the readiness table concisely to the user.

### `factory status`
Show the live queue and open factory PRs:
1. Run `$CTL status`.
2. Present a compact markdown table grouped into:
   - `factory:plan` (awaiting plan)
   - `factory:ready` (queued for implementation)
   - `factory:in-progress` (active)
   - `factory:needs-review` & open `factory/issue-*` PRs (with CI status + unresolved human comment count)
   - `factory:blocked` (needing human input)

### `factory plan [#N | --all]`
Generate and post an implementation plan comment for human approval (writes no code):
1. **Phase 1 (Intake)**:
   - Single issue: `$CTL prepare-run --issue <N> --mode plan`
   - All `factory:plan` issues: `$CTL fetch-queue --mode plan --limit 5`, then `prepare-run --issue <N> --mode plan` for each.
   - This transitions `factory:plan` -> `factory:in-progress` (keeping `factory:plan` noted in the packet) and outputs `work_packet.json` paths.
2. **Phase 2 (`run_workflow`)**:
   - Call `run_workflow(ScriptPath="$SKILL_DIR/workflows/plan_workflow.py", Description="Plan Scrooge issue(s)", Args={"packet_paths": [...], "skill_dir": "$SKILL_DIR"})`.
3. **Phase 3 (Publish)**:
   - For each returned plan: write the markdown plan to `<run_dir>/plan.md` and run `$CTL post-plan --issue <N> --file <run_dir>/plan.md` (posts comment tagged `<!-- scrooge-factory -->`, removes `factory:plan` and `factory:in-progress`).
   - Run `$CTL cleanup-run --issue <N>` for each issue.
   - Report clickable links to the posted plan comments and remind the user to add `factory:ready` once approved.

### `factory run #N [#M ...]` / `factory drain [--max K]`
Full autonomous pipeline: **(Automatic DAG when 2+ issues)** -> **Conditional Mini-Plan** (read-only; always uses `scrooge-ui` Workflow B & 7-dimension checklist for UI issues; skips small focused tweaks or issues with an approved `factory plan` comment) -> Implement -> Deterministic Gates -> Independent Review (3 core reviewers: `spec`, `invariants`, `privacy`, plus a 4th independent `ui` reviewer powered by `scrooge-ui` whenever `track == "ui"` or `frontend/` changes) -> Fix Loop (up to 3 cycles) -> Conditional Fast Browser Smoke -> PR:

#### Single issue (`factory run #N`):
1. **Phase 1 (Intake)**:
   - `$CTL prepare-run --issue <N> --mode implement`
   - Transitions labels to `factory:in-progress`, creates a self-contained local clone at `.agents/state/scrooge-factory/runs/issue-<N>/repo` on branch `factory/issue-<N>-<slug>`, wires `.local/` (`uv`, `python`, `ocr`) and `frontend/node_modules`, and writes `work_packet.json`.
2. **Phase 2 (`run_workflow`)**:
   - Call `run_workflow(ScriptPath="$SKILL_DIR/workflows/implement_workflow.py", Description="Implement & review Scrooge issue #N", Args={"packet_paths": [...], "skill_dir": "$SKILL_DIR"})`.
3. **Phase 3 (Visual Preview + Publish)**:
   - Run `$CTL publish-pr --run-dir <run_dir>` (or `publish-wave` for multi-issue batches):
     - For approved PRs touching `frontend/`, automatically builds synthetic `make dev-db`, runs Playwright + `ffmpeg` (`scripts/capture_media.mjs`) to capture a 2× retina `after.png` and (when `media_plan.needs_video` is true) a smooth cursor-tracked `interaction.gif`, uploads them to the auto-pruned orphan `pr-media` branch, and embeds them inline under `## Visual Preview` in the PR description.
     - Pushes the branch, creates/updates the Ready PR (or Draft PR if `blocked`), updates issue labels (`factory:needs-review` or `factory:blocked`), and schedules background auto-merge after CI for approved PRs targeting `main` (unless `--no-auto-merge` or `auto_merge: false`).
   - Run `$CTL cleanup-run --issue <N>`.

#### Multiple issues (`factory run #A #B ...` or `factory drain [--max K]`):
Whenever **2 or more issues** are queued, ALWAYS build and display a validated **Execution DAG** before starting any implementation work:
1. **DAG Discovery (Automatic)**:
   - Phase 1: `$CTL prepare-dag --issues <A> <B> ...` (or `$CTL prepare-dag --mode ready` for `factory drain`). Parses explicit `Depends on #N` / `Blocked by #N` references and prepares a clean read-only clone.
   - Phase 2: Call `run_workflow(ScriptPath="$SKILL_DIR/workflows/dag_workflow.py", Description="Build multi-issue execution DAG", Args={"packet_path": "<dag_packet.json>", "skill_dir": "$SKILL_DIR"})`.
   - Clean up the temporary DAG clone (`$CTL cleanup-run --run-dir <dag_run_dir>`) after reading `dag_plan.json`.
   - Render the **Mermaid DAG**, wave breakdown, any `blocked_external` issues, and any `deferred_multi_parent` diamond joins cleanly in chat before executing Wave 1.
2. **Wave-by-Wave Stacked Execution**:
   Track `completed[issue_num] = {"status": ..., "branch": ..., "pr_url": ...}` across waves.
   For each wave `w` in `dag_plan["waves"]` (respecting `max_parallel_issues` chunking within a wave):
   - Filter wave entries:
     - If `parent_issue is None`: base is `main`.
     - If `parent_issue` is set and `completed[parent_issue]["status"] == "approved"`: base is `completed[parent_issue]["branch"]` (stacked PR targeting the parent's pushed branch!).
     - If `parent_issue` was **blocked/failed**: skip this descendant, leave its queue label untouched (do NOT build on broken code), and note `skipped (parent #P blocked)` in the final summary.
   - **Wave Phase 1**: Run `$CTL prepare-run --issue <N> --mode implement [--base-branch <parent_branch> --parent-issue <P> --parent-pr-url <parent_pr_url>]` for every eligible issue in the wave.
   - **Wave Phase 2**: Run `implement_workflow.py` once with all `packet_paths` in that wave (they run concurrently in isolated clones, each diffing strictly against its own `origin/<base_branch>`!).
   - **Wave Phase 3**: For each approved issue in the wave, run conditional [browser-smoke.md](./references/browser-smoke.md) if `needs_browser_smoke == true`, then `$CTL publish-pr --run-dir <run_dir>` (which automatically passes `--base <parent_branch>` for stacked PRs and links the parent PR in the description), record `completed[N]`, and run `$CTL cleanup-run --issue <N>`.
3. Present a consolidated wave-by-wave summary table with clickable PR links, stack structure, gate results, and any skipped/deferred/blocked issues.

### `factory respond [#PR | --all]`
Address human PR review comments and/or failed GitHub Actions checks on open factory PRs:
1. **Phase 1 (Intake)**:
   - Single PR: `$CTL prepare-respond --pr <PR>`
   - All open factory PRs needing action: `$CTL fetch-open-prs --needs-action`, then `prepare-respond --pr <PR>` for each.
   - Writes `pr_packet.json` (unresolved human threads, non-factory PR comments, failed CI logs) and creates a local clone checked out to the PR's head branch.
2. **Phase 2 (`run_workflow`)**:
   - Call `run_workflow(ScriptPath="$SKILL_DIR/workflows/respond_workflow.py", Description="Address PR feedback & CI", Args={"packet_paths": [...], "skill_dir": "$SKILL_DIR"})`.
3. **Phase 3 (Verify UI if touched + Push & Reply)**:
   - If `status == "approved"` and `needs_browser_smoke == true`: follow [browser-smoke.md](./references/browser-smoke.md).
   - Run `$CTL publish-respond --run-dir <run_dir>` (pushes new commits, posts structured summary comment replying to each addressed thread/CI check, keeps `factory:needs-review` or transitions to `factory:blocked`, and schedules background auto-merge after CI when `status == "approved"` and the PR targets `main`).
   - Run `$CTL cleanup-run --run-dir <run_dir>`.

### `factory audit [focus]`
Read-only codebase sweep that proposes concrete candidate issues (never writes code or files issues without user approval):
1. **Phase 1 (Intake)**:
   - Run `$CTL prepare-audit --focus <focus|all>` (creates a clean read-only local clone of `origin/main` and fetches open GitHub issue titles to avoid duplicates).
2. **Phase 2 (`run_workflow`)**:
   - Call `run_workflow(ScriptPath="$SKILL_DIR/workflows/audit_workflow.py", Description="Audit Scrooge codebase", Args={"packet_path": "<audit_packet.json>", "skill_dir": "$SKILL_DIR"})`.
3. **Phase 3 (Human Selection)**:
   - Run `$CTL cleanup-run --run-dir <run_dir>`.
   - Present the ranked candidate issues in chat. Only create GitHub issues (via `gh issue create`, unlabeled unless the user asks for `factory:plan` or `factory:ready`) for the exact numbers the user explicitly selects.

---

## Switching a Stage to an External CLI (Optional)

By default every stage runs natively inside Antigravity (`"engine": "antigravity"` in `config.json`). To run a stage (for example `invariant_reviewer`) with an external CLI (`claude`, `codex`, or `gemini`) later, update its entry in `config.json` (e.g. `{"engine": "claude"}`). `factory_ctl.py run-external-stage` provides the subprocess adapter.

## Dynamic Stage Skills (Optional)

Stages in `config.json` may list external skill names under `"skills"` resolved from `"skill_sources"` (by default `~/.gemini/config/plugins/pstack/skills`). During Phase 1 (`_stage_runtime`), `factory_ctl.py` resolves configured skills once, strips frontmatter/port notes, and stages `runtime/stage_skills.json` so Phase 2 workflows stay fully inside `run_dir` without touching `$HOME`. Uninstalled skills are skipped cleanly (`factory init` / `preflight` reports loaded vs. missing skills; use `factory_ctl.py load-stage-skills --stage <stage>` to inspect a single stage).
