"""Antigravity run_workflow script for `factory run` and `factory drain`.

Executes Mini-Plan (read-only, skipped if issue already has an approved factory
plan) -> Implement -> Deterministic Gates (`verify-diff`, `make check`,
conditional `make web-check`) -> 3-Way Independent Review (zero shared memory)
-> Fix Loop (up to `max_fix_cycles`) entirely inside each issue's self-contained
local clone.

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
    stage_key, reviewer_label, issue, track, clone_dir, base_ref, diff_summary, mini_plan=None
):
    stage_cfg = config["stages"][stage_key]
    plan_context = ""
    if mini_plan and stage_key == "spec_reviewer":
        plan_context = (
            f"\nMini-plan agreed before coding (verify key edge cases and tests were covered):\n"
            f"{json.dumps(mini_plan, indent=2)}\n"
        )
    prompt = f"""You are the independent `{reviewer_label}` reviewer for Scrooge issue #{issue['number']}.
You have NO prior context from the implementer. Inspect the actual git diff and files in `{clone_dir}`.

Repository clone: {clone_dir}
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
"""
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
3. If this issue involves a UI / visual / layout / interaction bug (height jumps, hover states, overflow, clipping, toggles, dialogs, side panels, chart rendering), reproduce it visually against synthetic `make dev-db` first:
   - Write a small JSON plan (`route`, `screenshot_selector`, `measure_selectors`, `actions`) to `{run_dir}/repro/plan.json`.
   - Run `python3 {skill_dir}/scripts/factory_ctl.py capture-media --repo {clone_dir} --plan {run_dir}/repro/plan.json --out-dir {run_dir}/repro --prefix before --no-upload`.
   - Inspect `{run_dir}/repro/before.png` with `read_file` and check the exact DOM `measurements` (bounding boxes, `overflowX`, `console_errors`) so the plan fixes the exact measured root cause. (Leave `{run_dir}/repro/before.png` in place so PR publish can embed Before/After!)
4. Follow the `{track}` track rules:
{tracks_doc}
5. Return a tight, concrete mini-plan: architecture approach, exact files to edit, Scrooge invariants to preserve, exact test cases (including failing repro test first if bugfix), and edge cases.
""",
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
- Write concise, well-maintainable code: keep functions small and single-purpose with shallow nesting and early returns, reuse existing helpers instead of duplicating logic, and avoid unnecessary complexity.
- Always write focused tests alongside your changes covering new/modified behavior, edge cases, and failure modes (Python `pytest` under `tests/`, and Vitest `*.test.ts` when changing `frontend/` logic).
- Follow the `{track}` track strictly:
{tracks_doc}
- Before finishing each turn, ensure all changes are committed (`git status` clean), `make check` passes, and if `frontend/` changed, `cd frontend && npm run format` and `make web-check` pass.
"""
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

            log(f"Issue #{issue_num} — cycle {cycle}/{max_cycles}: running 3 independent reviewers")
            diff_summary = get_diff_summary(clone_dir, base_ref)
            reviewer_specs = [
                ("spec_reviewer", "spec"),
                ("invariant_reviewer", "invariants"),
                ("privacy_reviewer", "privacy"),
            ]
            reviews = await parallel(
                reviewer_specs,
                lambda spec: run_single_reviewer(
                    spec[0], spec[1], issue, track, clone_dir, base_ref, diff_summary, mini_plan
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
