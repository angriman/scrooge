"""Antigravity run_workflow script for `factory run` and `factory drain`.

Executes Mini-Plan (read-only, using `scrooge-ui` Workflow B for UI issues; skipped
if issue already has an approved factory plan) -> Implement -> Deterministic Gates
(`verify-diff`, `make check`, conditional `make web-check`) -> Independent Review
(zero shared memory: `spec`, `invariants`, `privacy`, plus dedicated `ui` reviewer
using `scrooge-ui` whenever `track == "ui"` or `frontend/` changes) -> Fix Loop
(up to `max_fix_cycles`) entirely inside each issue's self-contained local clone.

Args:
  packet_paths: list[str] — paths to work_packet.json files prepared in Phase 1
  skill_dir: str          — absolute path to .agents/skills/scrooge-factory
"""

import json
import subprocess
from pathlib import Path

first_packet = json.loads(Path(args["packet_paths"][0]).read_text(encoding="utf-8"))
skill_dir = Path(first_packet.get("runtime_dir") or args["skill_dir"])
config = json.loads((skill_dir / "config.json").read_text(encoding="utf-8"))
tracks_doc = (skill_dir / "references" / "tracks.md").read_text(encoding="utf-8")
rubrics_doc = (skill_dir / "references" / "review-rubrics.md").read_text(encoding="utf-8")
ctl_script = str(skill_dir / "scripts" / "factory_ctl.py")
_skills_path = skill_dir / "stage_skills.json"
stage_skills = json.loads(_skills_path.read_text(encoding="utf-8")) if _skills_path.is_file() else {}


def skill_block(stage_key):
    block = stage_skills.get(stage_key, "")
    return f"\n{block}\n" if block else ""

MINI_PLAN_SCHEMA = {
    "type": "object",
    "required": [
        "approach",
        "files_to_edit",
        "invariants_to_preserve",
        "test_cases",
        "edge_cases",
    ],
    "properties": {
        "approach": {"type": "string"},
        "files_to_edit": {"type": "array", "items": {"type": "string"}},
        "invariants_to_preserve": {"type": "array", "items": {"type": "string"}},
        "test_cases": {"type": "array", "items": {"type": "string"}},
        "edge_cases": {"type": "array", "items": {"type": "string"}},
    },
}

IMPL_SCHEMA = {
    "type": "object",
    "required": ["summary", "pr_title", "commit_shas", "browser_routes", "media_plan", "notes"],
    "properties": {
        "summary": {"type": "string"},
        "pr_title": {"type": "string"},
        "commit_shas": {"type": "array", "items": {"type": "string"}},
        "browser_routes": {"type": "array", "items": {"type": "string"}},
        "media_plan": {
            "type": ["object", "null"],
            "properties": {
                "route": {"type": "string"},
                "viewport": {
                    "type": "object",
                    "properties": {
                        "width": {"type": "integer"},
                        "height": {"type": "integer"},
                    },
                },
                "wait_for": {"type": "string"},
                "screenshot_selector": {"type": ["string", "null"]},
                "screenshot_caption": {"type": "string"},
                "needs_video": {"type": "boolean"},
                "video_caption": {"type": "string"},
                "actions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["type"],
                        "properties": {
                            "type": {
                                "type": "string",
                                "enum": [
                                    "wait",
                                    "hover",
                                    "click",
                                    "fill",
                                    "press",
                                    "scroll",
                                    "resize",
                                    "screenshot",
                                ],
                            },
                            "selector": {"type": "string"},
                            "value": {"type": "string"},
                            "ms": {"type": "integer"},
                            "width": {"type": "integer"},
                            "height": {"type": "integer"},
                            "y": {"type": "integer"},
                        },
                    },
                },
            },
        },
        "notes": {"type": "string"},
    },
}

REVIEW_SCHEMA = {
    "type": "object",
    "required": ["reviewer", "verdict", "blocking_issues", "non_blocking_notes"],
    "properties": {
        "reviewer": {"type": "string"},
        "verdict": {"type": "string", "enum": ["approve", "changes_requested"]},
        "blocking_issues": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["file", "rule", "problem", "fix"],
                "properties": {
                    "file": {"type": "string"},
                    "line": {"type": ["integer", "null"]},
                    "rule": {"type": "string"},
                    "problem": {"type": "string"},
                    "fix": {"type": "string"},
                },
            },
        },
        "non_blocking_notes": {"type": "array", "items": {"type": "string"}},
    },
}


def run_gates(clone_dir, base_ref):
    proc = subprocess.run(
        [
            "python3",
            ctl_script,
            "--config",
            str(skill_dir / "config.json"),
            "run-gates",
            "--repo",
            clone_dir,
            "--base",
            base_ref,
        ],
        text=True,
        capture_output=True,
        timeout=1500,
        check=False,
    )
    try:
        return json.loads(proc.stdout)
    except Exception:
        return {
            "ok": False,
            "verify_diff_ok": False,
            "make_check_ok": False,
            "web_check_ran": False,
            "web_check_ok": False,
            "needs_browser_smoke": False,
            "errors": [f"Gate runner crashed ({proc.returncode}): {(proc.stderr or proc.stdout)[-4000:]}"],
        }


def get_diff_summary(clone_dir, base_ref):
    stat = subprocess.run(
        ["git", "diff", "--stat", f"{base_ref}..HEAD"],
        cwd=clone_dir,
        text=True,
        capture_output=True,
        check=False,
    ).stdout
    log_out = subprocess.run(
        ["git", "log", "--oneline", f"{base_ref}..HEAD"],
        cwd=clone_dir,
        text=True,
        capture_output=True,
        check=False,
    ).stdout
    return f"Commits:\n{log_out}\nDiff stat:\n{stat}"


async def run_single_reviewer(
    stage_key,
    reviewer_label,
    issue,
    track,
    clone_dir,
    base_ref,
    diff_summary,
    mini_plan=None,
    run_dir=None,
    browser_routes=None,
):
    stage_cfg = config["stages"][stage_key]
    stage_skills_block = skill_block(stage_key)
    plan_context = ""
    if mini_plan and stage_key in {"spec_reviewer", "ui_reviewer"}:
        plan_context = (
            f"\nMini-plan agreed before coding (verify key edge cases, UI patterns, and tests were covered):\n"
            f"{json.dumps(mini_plan, indent=2)}\n"
        )
    if stage_key == "ui_reviewer":
        routes_list = browser_routes or ["/app"]
        ui_review_dir = Path(run_dir) / "ui-review" if run_dir else Path(clone_dir).parent / "ui-review"
        prompt = f"""You are the independent `{reviewer_label}` UI/UX reviewer for Scrooge issue #{issue['number']}.
You have NO prior context from the Implementer. Your job is to independently audit the UI change using the `scrooge-ui` skill.

Repository clone (READ-ONLY — NEVER edit files inside `{clone_dir}`): {clone_dir}
Base ref: {base_ref}
Issue #{issue['number']}: {issue['title']}
Track: {track}
Affected routes reported: {json.dumps(routes_list)}

Issue description:
{issue.get('body', '')}
{plan_context}
{diff_summary}

Review rubric (follow Section 4 `ui_reviewer` strictly):
{rubrics_doc}

Instructions:
1. **Read the `scrooge-ui` skill and design-system docs first**:
   - `{clone_dir}/.agents/skills/scrooge-ui/SKILL.md`
   - `{clone_dir}/.agents/skills/scrooge-ui/references/checklist.md`
   - `{clone_dir}/frontend/GEMINI.md`
   - `{clone_dir}/frontend/src/lib/design/README.md`
2. Run `git -C {clone_dir} diff {base_ref}..HEAD` and inspect every touched file under `{clone_dir}/frontend/` (plus any touched web endpoints if relevant) across **all 7 dimensions** of `checklist.md`:
   - Page Titles & IA (`<h1 class="sr-only">` vs visible `<h1>`, `<h2>` cards, single-row top bar, Settings groups)
   - Card & Header Consistency (`Panel` framing, header/actions/KPI/footer rhythm, open-canvas charts, no filler sublabels)
   - Visual Clutter & Copy Triage (keep all visualizations, clickable `(i)` popovers, calmed desktop row actions, typographic `’`/`…`, no leaked CLI flags)
   - Canonical Entity Colors (`data.ts`/`palettes.ts`/semantic tokens only — zero hardcoded hex/rgb or raw Tailwind colors)
   - Alignment, Grids & Touch Targets (full-width search inputs, aligned inline row icons, `>= 44×44px` mobile hit targets, `tabular-nums`, `overflow-x-auto`)
   - Interactive & Accessibility Hygiene (zero `cursor-help` -> use `ColumnHint`, zero `window.confirm()` -> use `ConfirmDialog`, `SidePanel` dismiss/switch rules, `focus-visible:ring-2 focus-visible:ring-focus` on `focus:outline-none`, `aria-busy` vs transient `disabled`, `width`/`height` on `<img>`, `overscroll-contain`, `motion-reduce:transition-none`)
   - Responsive, Theme, i18n, Single-Person & Read-Only Parity (Night + Alpine, Desktop `1440×900` + Mobile `390×844`, EN + IT lockstep in `en.ts`/`it.ts` with concise Italian mobile labels, `?owner=` single-person view, `read_only` mode).
3. **Visual & DOM telemetry check against synthetic `make dev-db`** (never touch `users/`, never modify `{clone_dir}`):
   - Write small capture plan JSONs under `{ui_review_dir}/` and run:
     `python3 {skill_dir}/scripts/factory_ctl.py capture-media --repo {clone_dir} --plan {ui_review_dir}/<name>.json --out-dir {ui_review_dir} --prefix <name> --port 0 --no-upload`
   - Capture the primary changed route in at least:
     - Night Desktop (`viewport: {{"width": 1440, "height": 900}}`, `theme: "night"`)
     - Alpine Desktop (`viewport: {{"width": 1440, "height": 900}}`, `theme: "alpine"`)
     - Mobile (`viewport: {{"width": 390, "height": 844}}`, `theme: "night"`, and `locale: "it"` if UI copy changed)
   - Inspect the captured PNGs with `read_file` and check returned `measurements` (`overflowX`) and `console_errors`.
   - If Playwright/Chromium is unavailable in the sandbox, do NOT fail solely on missing Playwright — complete the full 7-dimension code/design-system/SSR audit and note in `non_blocking_notes` that screenshot capture was skipped.
4. Return strict JSON verdict with `reviewer: "{reviewer_label}"`. Every real UI/UX, design-system, accessibility, visual, contrast, overflow, i18n, or read-only/single-person defect MUST be listed in `blocking_issues` with exact file/line/rule/problem/fix.
{stage_skills_block}"""
    else:
        prompt = f"""You are the independent `{reviewer_label}` reviewer for Scrooge issue #{issue['number']}.
You have NO prior context from the implementer. Inspect the actual git diff and files in `{clone_dir}`.

Repository clone (READ-ONLY — NEVER edit, write, or commit files inside `{clone_dir}`): {clone_dir}
Base ref: {base_ref}
Issue #{issue['number']}: {issue['title']}
Track: {track}

Issue description:
{issue.get('body', '')}
{plan_context}
{diff_summary}

Review rubric (follow strictly for `{stage_key}`):
{rubrics_doc}

Instructions:
1. Run `git -C {clone_dir} diff {base_ref}..HEAD` and inspect the changed files directly.
2. Read `{clone_dir}/GEMINI.md` and `{clone_dir}/CONTRIBUTING.md` if verifying any invariant.
3. Return the strict JSON verdict with `reviewer: "{reviewer_label}"`.
{stage_skills_block}"""
    if stage_cfg.get("engine", "antigravity") != "antigravity":
        prompt_file = Path(clone_dir).parent / f"prompt_{stage_key}.txt"
        prompt_file.write_text(prompt, encoding="utf-8")
        proc = subprocess.run(
            [
                "python3",
                ctl_script,
                "--config",
                str(skill_dir / "config.json"),
                "run-external-stage",
                "--adapter",
                stage_cfg["engine"],
                "--prompt-file",
                str(prompt_file),
                "--cwd",
                clone_dir,
            ],
            text=True,
            capture_output=True,
            timeout=700,
            check=False,
        )
        data = json.loads(proc.stdout)
        out = data.get("output")
        if isinstance(out, dict) and "verdict" in out:
            return out
        return {
            "reviewer": reviewer_label,
            "verdict": "changes_requested",
            "blocking_issues": [
                {
                    "file": ".",
                    "rule": "external-reviewer-error",
                    "problem": f"External adapter {stage_cfg['engine']} did not return valid review JSON.",
                    "fix": "Inspect adapter output or switch stage back to antigravity.",
                }
            ],
            "non_blocking_notes": [],
        }

    return await agent(
        prompt,
        schema=REVIEW_SCHEMA,
        role=f"{reviewer_label.title()} Reviewer #{issue['number']}",
        model=stage_cfg["model"],
    )


async def process_issue(packet_path_str):
    packet = json.loads(Path(packet_path_str).read_text(encoding="utf-8"))
    issue = packet["issue"]
    issue_num = issue["number"]
    track = packet["track"]
    clone_dir = packet["clone_dir"]
    run_dir = Path(packet["run_dir"])
    base_ref = f"origin/{packet['base_branch']}"
    max_cycles = int(packet.get("max_fix_cycles", config["max_fix_cycles"]))

    try:
        comments_block = "\n\n".join(
            f"- @{c['author']} ({c['created_at']}):\n{c['body']}"
            for c in issue.get("comments", [])
        ) or "(none)"

        stack_note = ""
        if packet.get("parent_issue"):
            stack_note = (
                f"\nStacked branch context: This branch forks from prerequisite issue #{packet['parent_issue']} "
                f"(`{base_ref}`). Build cleanly on top of its changes without duplicating or reverting them. "
                f"Your diff and reviewers will evaluate `{base_ref}..HEAD` while gates test the combined tree.\n"
            )

        marker = config.get("comment_marker", "<!-- scrooge-factory -->")
        has_approved_plan = any(
            marker in (c.get("body") or "") for c in issue.get("comments", [])
        )
        run_mini_plan = bool(packet.get("needs_mini_plan", True)) and not has_approved_plan
        mini_plan = None
        mini_plan_block = ""
        if not run_mini_plan:
            reason = "approved plan comment already present" if has_approved_plan else packet.get("mini_plan_reason", "small focused issue")
            log(f"Issue #{issue_num}: skipping mini-plan ({reason})")
        if run_mini_plan:
            mini_plan_path = run_dir / "mini_plan.json"
            if mini_plan_path.exists():
                log(f"Issue #{issue_num}: reusing existing mini_plan.json")
                mini_plan = json.loads(mini_plan_path.read_text(encoding="utf-8"))
            else:
                log(f"Issue #{issue_num}: generating read-only mini-plan ({packet.get('mini_plan_reason', 'large scope')})")
                ui_mini_plan_step = (
                    f"3. **Mandatory `scrooge-ui` Design Skill (UI Track)**: Read `{clone_dir}/.agents/skills/scrooge-ui/SKILL.md` (Workflow B), "
                    f"`{clone_dir}/.agents/skills/scrooge-ui/references/checklist.md` (all 7 dimensions), `{clone_dir}/frontend/GEMINI.md`, and "
                    f"`{clone_dir}/frontend/src/lib/design/README.md`. Design every component, `Panel` header/footer, color token, touch target (`>= 44×44px` mobile), "
                    f"accessible control (`ColumnHint`/`ConfirmDialog`/`SidePanel`/focus), EN/IT copy, Night/Alpine, single-person, and read-only detail against that checklist "
                    f"and list the concrete `scrooge-ui` invariants in `invariants_to_preserve`.\n"
                    if track == "ui"
                    else f"3. If inspecting the code shows `frontend/` will be touched, read and apply `{clone_dir}/.agents/skills/scrooge-ui/SKILL.md` (Workflow B), "
                    f"`{clone_dir}/.agents/skills/scrooge-ui/references/checklist.md`, `{clone_dir}/frontend/GEMINI.md`, and `{clone_dir}/frontend/src/lib/design/README.md`.\n"
                )
                mini_plan = await agent(
                    f"""Create a concise, read-only implementation mini-plan for Scrooge issue #{issue_num} in `{clone_dir}`.
DO NOT edit any files.

Issue #{issue_num}: {issue['title']}
Track: {track}
Labels: {', '.join(issue.get('labels', []))}
{stack_note}
Description:
{issue.get('body', '')}

Comments:
{comments_block}

Instructions:
1. Read `{clone_dir}/GEMINI.md` (and `{clone_dir}/CONTRIBUTING.md` if adding an extractor or SQL).
2. Inspect the exact files, callers, and adjacent tests in `{clone_dir}`.
{ui_mini_plan_step}4. If this issue involves a UI / visual / layout / interaction bug (height jumps, hover states, overflow, clipping, toggles, dialogs, side panels, chart rendering), reproduce it visually against synthetic `make dev-db` first:
   - Write a small JSON plan (`route`, `theme`, `viewport`, `screenshot_selector`, `measure_selectors`, `actions`) to `{run_dir}/repro/plan.json`.
   - Run `python3 {skill_dir}/scripts/factory_ctl.py capture-media --repo {clone_dir} --plan {run_dir}/repro/plan.json --out-dir {run_dir}/repro --prefix before --port 0 --no-upload`.
   - Inspect `{run_dir}/repro/before.png` with `read_file` and check the exact DOM `measurements` (bounding boxes, `overflowX`, `console_errors`) so the plan fixes the exact measured root cause. (Leave `{run_dir}/repro/before.png` in place so PR publish can embed Before/After!)
5. Follow the `{track}` track rules:
{tracks_doc}
6. Return a tight, concrete mini-plan: architecture approach, exact files to edit, Scrooge invariants (including `scrooge-ui` checklist constraints if UI) to preserve, exact test cases (including failing repro test first if bugfix), and edge cases.
{skill_block("planner")}""",
                    schema=MINI_PLAN_SCHEMA,
                    role=f"Mini-Planner #{issue_num}",
                    model=config["stages"]["planner"]["model"],
                )
                mini_plan_path.write_text(
                    json.dumps(mini_plan, indent=2), encoding="utf-8"
                )
            mini_plan_block = (
                f"\nMini-plan (follow unless inspecting code reveals a better minimal fix — explain any deviation in `notes`):\n"
                f"{json.dumps(mini_plan, indent=2)}\n"
            )

        impl_standing = f"""You are the Scrooge Implementer working ONLY inside `{clone_dir}` on branch `{packet['branch']}`.

Hard rules:
- Never access files outside `{clone_dir}` and never touch `users/` or real statements.
- Never call `gh` or push to remote — commit cleanly to the local git branch `{packet['branch']}`.
- Read `{clone_dir}/GEMINI.md` and `{clone_dir}/CONTRIBUTING.md` before coding.
- Whenever touching `frontend/` (or when `track == "ui"`), read and strictly follow `{clone_dir}/.agents/skills/scrooge-ui/SKILL.md` (Workflow B), `{clone_dir}/.agents/skills/scrooge-ui/references/checklist.md`, `{clone_dir}/frontend/GEMINI.md`, and `{clone_dir}/frontend/src/lib/design/README.md`.
- Write concise, well-maintainable code: keep functions small and single-purpose with shallow nesting and early returns, reuse existing helpers instead of duplicating logic, and avoid unnecessary complexity.
- Always write focused tests alongside your changes covering new/modified behavior, edge cases, and failure modes (Python `pytest` under `tests/`, and Vitest `*.test.ts` when changing `frontend/` logic).
- Follow the `{track}` track strictly:
{tracks_doc}
- Before finishing each turn, ensure all changes are committed (`git status` clean), `make check` passes, and if `frontend/` changed, `cd frontend && npm run format` and `make web-check` pass.
{skill_block("implementer")}"""
        impl = agent(
            impl_standing,
            role=f"Implementer #{issue_num}",
            model=config["stages"]["implementer"]["model"],
        )

        initial_turn = f"""Implement GitHub Issue #{issue_num}: {issue['title']}

Track: {track}
Labels: {', '.join(issue.get('labels', []))}
{stack_note}
Description:
{issue.get('body', '')}

Comments (including any approved plan):
{comments_block}
{mini_plan_block}
Deliver clean, minimal, well-tested commits on branch `{packet['branch']}`.
If this is a UI / visual / layout / interaction bug and `{run_dir}/repro/before.png` does not exist yet:
- Before editing, capture a baseline via `python3 {skill_dir}/scripts/factory_ctl.py capture-media --repo {clone_dir} --plan {run_dir}/repro/plan.json --out-dir {run_dir}/repro --prefix before --no-upload` (with `measure_selectors` and interaction `actions`), inspect `{run_dir}/repro/before.png` via `read_file`, and after fixing re-run with `--prefix verify --no-upload` to verify the measurements/visual fix.
If `frontend/` is touched:
- Populate `browser_routes` with the affected `/app/...` routes.
- Populate `media_plan` for automated Playwright PR screenshot & interaction GIF capture against `make dev-db`:
  - `route`: exact URL path (e.g. `"/app"`, `"/app/transactions?view=categories"`, `"/app/settings/appearance"`).
  - `screenshot_selector`: optional CSS selector to frame the changed card/section (or `null` for full viewport).
  - `screenshot_caption`: concise 1-line description of what the screenshot shows.
  - `needs_video`: set `true` whenever the change involves interactions (hover states, tooltips, toggles, switches, dialogs, side panels, theme switching, animations); `false` for purely static copy/layout tweaks.
  - `actions`: concrete Playwright steps (`hover`, `click`, `fill`, `press`, `scroll`, `resize`, `wait`, `screenshot`) using reliable selectors (`button:has-text("...")`, `[aria-label="..."]`, etc.) to demonstrate the interaction smoothly (and put a `{{"type": "screenshot"}}` step at the best frame if the change is inside a toggled view/dialog/side panel).
If `frontend/` is NOT touched, set `media_plan` to `null`.
"""
        impl_out = await impl(initial_turn, IMPL_SCHEMA)

        gates = {}
        reviews = []
        status = "blocked"
        blocking_diagnostics = []
        cycles_used = 0

        for cycle in range(1, max_cycles + 1):
            cycles_used = cycle
            log(f"Issue #{issue_num} — cycle {cycle}/{max_cycles}: running deterministic gates")
            gates = run_gates(clone_dir, base_ref)

            if not gates.get("ok"):
                blocking_diagnostics = gates.get("errors", ["Deterministic gates failed."])
                if cycle < max_cycles:
                    fix_prompt = (
                        f"Deterministic gates failed on cycle {cycle}. Fix every issue below, "
                        f"verify locally, and commit cleanly:\n\n"
                        + "\n\n".join(blocking_diagnostics)
                    )
                    impl_out = await impl(fix_prompt, IMPL_SCHEMA)
                    continue
                break

            is_ui_change = (track == "ui") or bool(gates.get("web_check_ran"))
            reviewer_specs = [
                ("spec_reviewer", "spec"),
                ("invariant_reviewer", "invariants"),
                ("privacy_reviewer", "privacy"),
            ]
            if is_ui_change:
                reviewer_specs.append(("ui_reviewer", "ui"))
            log(
                f"Issue #{issue_num} — cycle {cycle}/{max_cycles}: running {len(reviewer_specs)} independent reviewers "
                f"({', '.join(spec[1] for spec in reviewer_specs)})"
            )
            diff_summary = get_diff_summary(clone_dir, base_ref)
            reviews = await parallel(
                reviewer_specs,
                lambda spec: run_single_reviewer(
                    spec[0],
                    spec[1],
                    issue,
                    track,
                    clone_dir,
                    base_ref,
                    diff_summary,
                    mini_plan=mini_plan,
                    run_dir=run_dir,
                    browser_routes=impl_out.get("browser_routes"),
                ),
            )

            all_blocking = []
            for rev in reviews:
                if rev.get("verdict") != "approve" or rev.get("blocking_issues"):
                    for b in rev.get("blocking_issues", []):
                        loc = f"{b['file']}:{b['line']}" if b.get("line") else b["file"]
                        all_blocking.append(
                            f"[{rev['reviewer']}/{b['rule']}] {loc} — {b['problem']} (Fix: {b['fix']})"
                        )
                    if not rev.get("blocking_issues"):
                        all_blocking.append(f"[{rev['reviewer']}] Requested changes without itemized findings.")

            if not all_blocking:
                status = "approved"
                blocking_diagnostics = []
                log(f"Issue #{issue_num}: APPROVED on cycle {cycle}")
                break

            blocking_diagnostics = all_blocking
            if cycle < max_cycles:
                log(f"Issue #{issue_num}: {len(all_blocking)} blocking finding(s) -> requesting fix")
                fix_prompt = (
                    f"Independent reviewers requested changes on cycle {cycle}. "
                    f"Address every blocking finding below, re-run checks, and commit cleanly:\n\n"
                    + "\n".join(f"- {item}" for item in all_blocking)
                )
                impl_out = await impl(fix_prompt, IMPL_SCHEMA)

        del impl

        result = {
            "ok": True,
            "issue": issue_num,
            "branch": packet["branch"],
            "track": track,
            "status": status,
            "cycles_used": cycles_used,
            "pr_title": impl_out.get("pr_title") or issue["title"],
            "summary": impl_out.get("summary", ""),
            "commit_shas": impl_out.get("commit_shas", []),
            "browser_routes": impl_out.get("browser_routes", []),
            "media_plan": impl_out.get("media_plan"),
            "needs_browser_smoke": bool(gates.get("needs_browser_smoke")),
            "gates": {
                "verify_diff_ok": bool(gates.get("verify_diff_ok")),
                "make_check_ok": bool(gates.get("make_check_ok")),
                "web_check_ran": bool(gates.get("web_check_ran")),
                "web_check_ok": bool(gates.get("web_check_ok")),
            },
            "reviews": reviews,
            "blocking_diagnostics": blocking_diagnostics,
        }
        (run_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result
    except Exception as exc:
        err = {
            "ok": False,
            "issue": issue_num,
            "branch": packet["branch"],
            "track": track,
            "status": "blocked",
            "blocking_diagnostics": [f"Workflow exception: {exc}"],
        }
        (run_dir / "result.json").write_text(json.dumps(err, indent=2), encoding="utf-8")
        log(f"Issue #{issue_num}: ERROR — {exc}")
        return err


phase("Implement, Verify & Independent Review")
results = await parallel(args["packet_paths"], process_issue)
print(json.dumps(results, indent=2))
