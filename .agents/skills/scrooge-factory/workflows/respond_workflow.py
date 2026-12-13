"""Antigravity run_workflow script for `factory respond`.

Addresses unresolved human PR review threads, general PR comments, and failed
GitHub Actions CI checks inside each PR's self-contained local clone.

Args:
  packet_paths: list[str] — paths to pr_packet.json files prepared in Phase 1
  skill_dir: str          — absolute path to .agents/skills/scrooge-factory
"""

import json
import subprocess
from pathlib import Path

first_packet = json.loads(Path(args["packet_paths"][0]).read_text(encoding="utf-8"))
skill_dir = Path(first_packet.get("runtime_dir") or args["skill_dir"])
config = json.loads((skill_dir / "config.json").read_text(encoding="utf-8"))
rubrics_doc = (skill_dir / "references" / "review-rubrics.md").read_text(encoding="utf-8")
ctl_script = str(skill_dir / "scripts" / "factory_ctl.py")
_skills_path = skill_dir / "stage_skills.json"
stage_skills = json.loads(_skills_path.read_text(encoding="utf-8")) if _skills_path.is_file() else {}


def skill_block(stage_key):
    block = stage_skills.get(stage_key, "")
    return f"\n{block}\n" if block else ""


implementer_skills_block = skill_block("implementer")

RESPOND_SCHEMA = {
    "type": "object",
    "required": ["summary", "commit_shas", "thread_replies", "browser_routes"],
    "properties": {
        "summary": {"type": "string"},
        "commit_shas": {"type": "array", "items": {"type": "string"}},
        "thread_replies": {"type": "array", "items": {"type": "string"}},
        "browser_routes": {"type": "array", "items": {"type": "string"}},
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
            "errors": [f"Gate runner failed ({proc.returncode}): {(proc.stderr or proc.stdout)[-4000:]}"],
        }


async def respond_one(packet_path_str):
    packet = json.loads(Path(packet_path_str).read_text(encoding="utf-8"))
    pr = packet["pr"]
    pr_num = pr["number"]
    clone_dir = packet["clone_dir"]
    run_dir = Path(packet["run_dir"])
    base_ref = f"origin/{packet['base_branch']}"
    max_cycles = int(packet.get("max_fix_cycles", config["max_fix_cycles"]))
    feedback = packet["feedback"]

    try:
        impl = agent(
            f"""You are addressing human PR feedback and CI failures for Scrooge PR #{pr_num}
inside `{clone_dir}` on branch `{packet['branch']}`.

Hard rules:
- Never access files outside `{clone_dir}` and never call `gh` or `git push`.
- Follow `{clone_dir}/GEMINI.md` and `{clone_dir}/CONTRIBUTING.md`.
- Whenever touching `frontend/`, read and follow `{clone_dir}/.agents/skills/scrooge-ui/SKILL.md` (Workflow B), `{clone_dir}/.agents/skills/scrooge-ui/references/checklist.md`, `{clone_dir}/frontend/GEMINI.md`, and `{clone_dir}/frontend/src/lib/design/README.md`.
- Write concise, well-maintainable code (small single-purpose functions, shallow nesting, no duplicated logic) and add or update tests for every behavior or bugfix change.
- Commit every fix cleanly with clear commit messages and keep `git status` clean.
{implementer_skills_block}""",
            role=f"PR Responder #{pr_num}",
            model=config["stages"]["implementer"]["model"],
        )

        feedback_json = json.dumps(feedback, indent=2)
        ci_json = json.dumps(packet.get("ci_logs", []), indent=2)
        resp_out = await impl(
            f"""Address all unresolved review threads, new comments, and failed CI checks on PR #{pr_num}: {pr['title']}.

Feedback payload:
{feedback_json}

Failed CI logs (if any):
{ci_json}

For each addressed item, add a crisp bullet in `thread_replies` naming the file/comment and the commit SHA or explanation.
""",
            RESPOND_SCHEMA,
        )

        gates = {}
        reviews = []
        status = "blocked"
        blocking_diagnostics = []

        for cycle in range(1, max_cycles + 1):
            log(f"PR #{pr_num} — cycle {cycle}/{max_cycles}: running deterministic gates")
            gates = run_gates(clone_dir, base_ref)
            if not gates.get("ok"):
                blocking_diagnostics = gates.get("errors", ["Deterministic gates failed."])
                if cycle < max_cycles:
                    resp_out = await impl(
                        "Deterministic gates failed. Fix and commit cleanly:\n\n"
                        + "\n\n".join(blocking_diagnostics),
                        RESPOND_SCHEMA,
                    )
                    continue
                break

            rev_specs = [("invariant_reviewer", "invariants")]
            if gates.get("web_check_ran"):
                rev_specs.append(("ui_reviewer", "ui"))

            async def run_pr_reviewer(spec):
                stage_key, label = spec
                rev_skills_block = skill_block(stage_key)
                if stage_key == "ui_reviewer":
                    ui_review_dir = run_dir / "ui-review"
                    routes = resp_out.get("browser_routes") or ["/app"]
                    prompt = f"""You are the independent `ui` UI/UX reviewer for Scrooge PR #{pr_num} ({pr['title']}) in `{clone_dir}` against `{base_ref}`.
You have NO prior context from the PR Responder. NEVER edit, write, or commit files inside `{clone_dir}`.

Affected routes reported: {json.dumps(routes)}

1. Read `{clone_dir}/.agents/skills/scrooge-ui/SKILL.md`, `{clone_dir}/.agents/skills/scrooge-ui/references/checklist.md`, `{clone_dir}/frontend/GEMINI.md`, and `{clone_dir}/frontend/src/lib/design/README.md`.
2. Inspect `git -C {clone_dir} diff {base_ref}..HEAD` across all 7 dimensions of `checklist.md` (and verify every UI feedback thread below was resolved cleanly):
{feedback_json}
3. Follow Section 4 (`ui_reviewer`) of the review rubric:
{rubrics_doc}
4. When Playwright is available, capture Night Desktop, Alpine Desktop, and Mobile (`390×844`) against synthetic `make dev-db` via `python3 {skill_dir}/scripts/factory_ctl.py capture-media --repo {clone_dir} --plan {ui_review_dir}/<name>.json --out-dir {ui_review_dir} --prefix <name> --port 0 --no-upload` and inspect with `read_file` (do not block solely on missing Playwright).
5. Return strict JSON with `reviewer: "ui"`.
{rev_skills_block}"""
                    return await agent(
                        prompt,
                        schema=REVIEW_SCHEMA,
                        role=f"PR UI Reviewer #{pr_num}",
                        model=config["stages"]["ui_reviewer"]["model"],
                    )
                rev_prompt = f"""Independently review the updated diff of PR #{pr_num} ({pr['title']}) in `{clone_dir}` (READ-ONLY — NEVER edit, write, or commit files inside `{clone_dir}`) against `{base_ref}`.

Verify:
1. Every human review thread and CI failure in this payload was genuinely addressed:
{feedback_json}
2. All Scrooge invariants & privacy rules hold:
{rubrics_doc}

Inspect `git -C {clone_dir} diff {base_ref}..HEAD` directly and return strict JSON with `reviewer: "invariants"`.
{rev_skills_block}"""
                return await agent(
                    rev_prompt,
                    schema=REVIEW_SCHEMA,
                    role=f"PR Reviewer #{pr_num}",
                    model=config["stages"]["invariant_reviewer"]["model"],
                )

            reviews = await parallel(rev_specs, run_pr_reviewer)

            all_blocking = []
            for rev in reviews:
                if rev.get("verdict") != "approve" or rev.get("blocking_issues"):
                    for b in rev.get("blocking_issues", []):
                        loc = f"{b['file']}:{b['line']}" if b.get("line") else b["file"]
                        all_blocking.append(
                            f"[{rev.get('reviewer', 'reviewer')}/{b['rule']}] {loc} — {b['problem']} (Fix: {b['fix']})"
                        )
                    if not rev.get("blocking_issues"):
                        all_blocking.append(
                            f"[{rev.get('reviewer', 'reviewer')}] Requested changes without itemized findings."
                        )

            if not all_blocking:
                status = "approved"
                blocking_diagnostics = []
                break

            blocking_diagnostics = all_blocking
            if cycle < max_cycles:
                resp_out = await impl(
                    "Independent reviewer(s) found remaining issues. Fix and commit cleanly:\n\n"
                    + "\n".join(f"- {d}" for d in blocking_diagnostics),
                    RESPOND_SCHEMA,
                )

        del impl

        result = {
            "ok": True,
            "pr": pr_num,
            "branch": packet["branch"],
            "status": status,
            "summary": resp_out.get("summary", ""),
            "commit_shas": resp_out.get("commit_shas", []),
            "thread_replies": resp_out.get("thread_replies", []),
            "browser_routes": resp_out.get("browser_routes", []),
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
            "pr": pr_num,
            "status": "blocked",
            "blocking_diagnostics": [f"Workflow exception: {exc}"],
        }
        (run_dir / "result.json").write_text(json.dumps(err, indent=2), encoding="utf-8")
        log(f"PR #{pr_num}: ERROR — {exc}")
        return err


phase("Address PR Feedback & Re-Verify")
results = await parallel(args["packet_paths"], respond_one)
print(json.dumps(results, indent=2))
