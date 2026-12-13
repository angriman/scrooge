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
_skills_path = runtime_dir / "stage_skills.json"
stage_skills = json.loads(_skills_path.read_text(encoding="utf-8")) if _skills_path.is_file() else {}


def skill_block(stage_key):
    block = stage_skills.get(stage_key, "")
    return f"\n{block}\n" if block else ""


planner_skills_block = skill_block("planner")
plan_reviewer_skills_block = skill_block("plan_reviewer")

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

        ui_planning_instructions = ""
        if track == "ui":
            ui_planning_instructions = f"""
3. **Mandatory `scrooge-ui` Design Skill (UI Track)**:
   - Read `{clone_dir}/.agents/skills/scrooge-ui/SKILL.md` (Workflow B — Step 1: Design Against the Pattern Before Coding), `{clone_dir}/.agents/skills/scrooge-ui/references/checklist.md` (all 7 dimensions), `{clone_dir}/frontend/GEMINI.md`, and `{clone_dir}/frontend/src/lib/design/README.md`.
   - Ground every UI design decision in that 7-dimension checklist and include a dedicated `## UI/UX Design Plan (scrooge-ui)` section in `markdown_comment` covering: page shell & `<h1 class="sr-only">` vs visible `<h1>`, `Panel` header/actions/KPI/footer grammar, open-canvas charts, canonical entity colors (`data.ts`/`palettes.ts`/semantic tokens only), alignment & `44×44px` mobile hit targets, accessible controls (`ColumnHint`, `ConfirmDialog`, `SidePanel`, focus rings, `aria-busy`), and Night/Alpine + Desktop (`1440×900`)/Mobile (`390×844`) + EN/IT + single-person + read-only parity.
"""
        else:
            ui_planning_instructions = f"""
3. **Conditional `scrooge-ui` Design Skill**:
   - If your code inspection reveals this issue will touch `frontend/`, ALSO read and apply `{clone_dir}/.agents/skills/scrooge-ui/SKILL.md` (Workflow B), `{clone_dir}/.agents/skills/scrooge-ui/references/checklist.md`, `{clone_dir}/frontend/GEMINI.md`, and `{clone_dir}/frontend/src/lib/design/README.md`, and include a `## UI/UX Design Plan (scrooge-ui)` section in `markdown_comment`.
"""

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
{ui_planning_instructions.strip()}
4. For UI / visual / layout / interaction bugs (jumps, hover states, clipping, overflow, alignment, toggles, charts, modals, side panels), capture the live broken state against synthetic `make dev-db` before planning:
   - Write a small JSON plan (`route`, `theme`, `viewport`, `screenshot_selector`, `measure_selectors`, `actions`) to `{run_dir}/repro/plan.json`.
   - Run `python3 {runtime_dir}/scripts/factory_ctl.py capture-media --repo {clone_dir} --plan {run_dir}/repro/plan.json --out-dir {run_dir}/repro --prefix before --port 0 --no-upload`.
   - Open `{run_dir}/repro/before.png` with `read_file` and inspect the returned `measurements` JSON (bounding boxes, `overflowX`, computed styles, `console_errors`) to ground your plan in real rendered behavior.
5. Follow the `{track}` track rules below:
{tracks_doc}
6. Produce a clear, concrete implementation plan ready to post as a GitHub issue comment (`markdown_comment`). Include:
   - Goal & Track (`{track}`)
   - Exact files to create/modify and design approach
   - UI/UX Design Plan (`scrooge-ui` 7-dimension checklist) whenever UI/`frontend/` is touched
   - Scrooge invariants impacted (Decimal/`_nano`, offline, migrations, reconciliation, EN/IT localization, coverage floors)
   - Test plan (unit, golden/refusal, Night/Alpine + Desktop/Mobile + IT visual verification if UI)
   - Open questions or risks (empty list if none)
{planner_skills_block}"""

        draft = await agent(
            planner_prompt,
            schema=PLAN_SCHEMA,
            role=f"Planner #{issue_num}",
            model=planner_model,
        )

        is_ui_plan = track == "ui" or any(
            str(path).startswith("frontend/") for path in draft.get("affected_files", [])
        )
        ui_critique_block = ""
        if is_ui_plan:
            ui_critique_block = f"""
- **Mandatory `scrooge-ui` Plan Audit**: Read `{clone_dir}/.agents/skills/scrooge-ui/references/checklist.md` and `{clone_dir}/frontend/GEMINI.md` directly and audit the plan against all 7 UI dimensions:
  1. Single `<h1 class="sr-only">` on 5-tab routes (visible `<h1>` only on standalone routes), `<h2>` card titles, clean Settings grouping.
  2. Every primary section inside bordered `Panel` (no naked `<h2>` lists), proper header/actions/KPI/footer grammar, open-canvas charts, no filler sublabels.
  3. Preserves all visualizations, moves verbose notes into clickable `(i)` popovers, typographic `’`/`…`, no leaked CLI flags.
  4. Canonical entity colors (`data.ts` / `palettes.ts` / semantic tokens only — never ad-hoc hex or raw Tailwind colors).
  5. Full-width search inputs, aligned inline row actions, `>= 44×44px` mobile hit targets, `tabular-nums`.
  6. Zero `cursor-help` (use `ColumnHint`), zero `window.confirm()` (use `ConfirmDialog`), proper `SidePanel`/focus/a11y hygiene (`focus-visible:ring-2 focus-visible:ring-focus`, `overscroll-contain`, `motion-reduce:transition-none`).
  7. Night + Alpine, Desktop (`1440×900`) + Mobile (`390×844`), EN + IT lockstep, single-person (`?owner=`), and `read_only` parity.
"""

        critique_prompt = f"""Review this implementation plan for Scrooge issue #{issue_num} against `{clone_dir}/GEMINI.md` and `{clone_dir}/CONTRIBUTING.md`.

Issue title: {issue['title']}
Track: {track}

Proposed plan markdown:
{draft['markdown_comment']}

Check for:
- Violating Scrooge hard rules (editing existing migrations, floats for money, network outside scrooge.prices, real user data, weakening tests/coverage, missing EN/IT copy for UI)
- Missing edge cases or missing regression/golden tests
- Unnecessary scope creep{ui_critique_block}

If the plan is solid, set `approved: true` and return the polished markdown in `refined_markdown_comment`.
If anything is missing or risky, fix it directly in `refined_markdown_comment` and list the adjustments in `issues`.
Apply any writing-style skills below only to plan prose — never override `scrooge-ui` UI copy rules (such as typographic `’`/`…` or `→`).
{plan_reviewer_skills_block}"""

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
