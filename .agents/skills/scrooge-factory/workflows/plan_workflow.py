"""Antigravity run_workflow script for `factory plan`.

Args:
  packet_paths: list[str] — paths to work_packet.json files prepared in Phase 1
  skill_dir: str          — absolute path to .agents/skills/scrooge-factory
"""

import json
from pathlib import Path

first_packet = json.loads(Path(args["packet_paths"][0]).read_text(encoding="utf-8"))
runtime_dir = Path(first_packet.get("runtime_dir") or args["skill_dir"])
config = json.loads((runtime_dir / "config.json").read_text(encoding="utf-8"))
tracks_doc = (runtime_dir / "references" / "tracks.md").read_text(encoding="utf-8")

PLAN_SCHEMA = {
    "type": "object",
    "required": [
        "summary",
        "track",
        "affected_files",
        "scrooge_invariants_checked",
        "test_strategy",
        "ui_browser_checks",
        "open_questions",
        "markdown_comment",
    ],
    "properties": {
        "summary": {"type": "string"},
        "track": {"type": "string"},
        "affected_files": {"type": "array", "items": {"type": "string"}},
        "scrooge_invariants_checked": {"type": "array", "items": {"type": "string"}},
        "test_strategy": {"type": "string"},
        "ui_browser_checks": {"type": "array", "items": {"type": "string"}},
        "open_questions": {"type": "array", "items": {"type": "string"}},
        "markdown_comment": {"type": "string"},
    },
}

CRITIQUE_SCHEMA = {
    "type": "object",
    "required": ["approved", "issues", "refined_markdown_comment"],
    "properties": {
        "approved": {"type": "boolean"},
        "issues": {"type": "array", "items": {"type": "string"}},
        "refined_markdown_comment": {"type": "string"},
    },
}

planner_model = config["stages"]["planner"]["model"]
reviewer_model = config["stages"]["plan_reviewer"]["model"]


async def plan_one(packet_path_str):
    packet_path = Path(packet_path_str)
    packet = json.loads(packet_path.read_text(encoding="utf-8"))
    issue = packet["issue"]
    issue_num = issue["number"]
    clone_dir = packet["clone_dir"]
    run_dir = Path(packet["run_dir"])
    track = packet["track"]

    try:
        comments_block = "\n\n".join(
            f"- @{c['author']} ({c['created_at']}):\n{c['body']}"
            for c in issue.get("comments", [])
        ) or "(none)"

        planner_prompt = f"""Plan Scrooge issue #{issue_num} (read-only research — DO NOT edit files).

Repository clone (read-only): {clone_dir}
Track: {track}

Issue #{issue_num}: {issue['title']}
Labels: {', '.join(issue.get('labels', []))}

Description:
{issue.get('body', '')}

Existing comments:
{comments_block}

Instructions:
1. Read `{clone_dir}/GEMINI.md` and `{clone_dir}/CONTRIBUTING.md`.
2. Inspect the relevant source files and tests in `{clone_dir}`. Never access any path outside `{clone_dir}`.
3. For UI / visual / layout / interaction bugs (jumps, hover states, clipping, overflow, alignment, toggles, charts, modals, side panels), capture the live broken state against synthetic `make dev-db` before planning:
   - Write a small JSON plan (`route`, `screenshot_selector`, `measure_selectors`, `actions`) to `{run_dir}/repro/plan.json`.
   - Run `python3 {runtime_dir}/scripts/factory_ctl.py capture-media --repo {clone_dir} --plan {run_dir}/repro/plan.json --out-dir {run_dir}/repro --prefix before --no-upload`.
   - Open `{run_dir}/repro/before.png` with `read_file` and inspect the returned `measurements` JSON (bounding boxes, `overflowX`, computed styles, `console_errors`) to ground your plan in real rendered behavior.
4. Follow the `{track}` track rules below:
{tracks_doc}
5. Produce a clear, concrete implementation plan ready to post as a GitHub issue comment (`markdown_comment`). Include:
   - Goal & Track (`{track}`)
   - Exact files to create/modify and design approach
   - Scrooge invariants impacted (Decimal/`_nano`, offline, migrations, reconciliation, EN/IT localization, coverage floors)
   - Test plan (unit, golden/refusal, browser smoke routes if UI)
   - Open questions or risks (empty list if none)
"""

        draft = await agent(
            planner_prompt,
            schema=PLAN_SCHEMA,
            role=f"Planner #{issue_num}",
            model=planner_model,
        )

        critique_prompt = f"""Review this implementation plan for Scrooge issue #{issue_num} against `{clone_dir}/GEMINI.md` and `{clone_dir}/CONTRIBUTING.md`.

Issue title: {issue['title']}
Track: {track}

Proposed plan markdown:
{draft['markdown_comment']}

Check for:
- Violating Scrooge hard rules (editing existing migrations, floats for money, network outside scrooge.prices, real user data, weakening tests/coverage, missing EN/IT copy for UI)
- Missing edge cases or missing regression/golden tests
- Unnecessary scope creep

If the plan is solid, set `approved: true` and return the polished markdown in `refined_markdown_comment`.
If anything is missing or risky, fix it directly in `refined_markdown_comment` and list the adjustments in `issues`.
"""

        critique = await agent(
            critique_prompt,
            schema=CRITIQUE_SCHEMA,
            role=f"Plan Reviewer #{issue_num}",
            model=reviewer_model,
        )

        final_md = critique["refined_markdown_comment"].strip() or draft["markdown_comment"].strip()
        plan_file = run_dir / "plan.md"
        plan_file.write_text(final_md + "\n", encoding="utf-8")

        result = {
            "ok": True,
            "issue": issue_num,
            "track": track,
            "plan_file": str(plan_file),
            "open_questions": draft.get("open_questions", []),
            "critique_notes": critique.get("issues", []),
        }
        (run_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        log(f"Issue #{issue_num}: plan ready ({plan_file})")
        return result
    except Exception as exc:
        err = {"ok": False, "issue": issue_num, "error": str(exc)}
        (run_dir / "result.json").write_text(json.dumps(err, indent=2), encoding="utf-8")
        log(f"Issue #{issue_num}: plan FAILED — {exc}")
        return err


phase("Research & Plan")
results = await parallel(args["packet_paths"], plan_one)
print(json.dumps(results, indent=2))
