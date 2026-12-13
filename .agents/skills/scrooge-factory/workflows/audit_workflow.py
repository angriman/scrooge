"""Antigravity run_workflow script for `factory audit`.

Read-only codebase sweep that proposes ranked, deduplicated candidate GitHub
issues for human selection (never edits code or creates issues directly).

Args:
  packet_path: str — path to audit_packet.json prepared in Phase 1
  skill_dir: str   — absolute path to .agents/skills/scrooge-factory
"""

import json
from pathlib import Path

packet = json.loads(Path(args["packet_path"]).read_text(encoding="utf-8"))
skill_dir = Path(packet.get("runtime_dir") or args["skill_dir"])
config = json.loads((skill_dir / "config.json").read_text(encoding="utf-8"))
_skills_path = skill_dir / "stage_skills.json"
stage_skills = json.loads(_skills_path.read_text(encoding="utf-8")) if _skills_path.is_file() else {}


def skill_block(stage_key):
    block = stage_skills.get(stage_key, "")
    return f"\n{block}\n" if block else ""
clone_dir = packet["clone_dir"]
run_dir = Path(packet["run_dir"])
focus = packet.get("focus", "all")
existing_titles = [
    f"#{i['number']}: {i['title']}" for i in packet.get("existing_open_issues", [])
]

FINDINGS_SCHEMA = {
    "type": "object",
    "required": ["lens", "candidates"],
    "properties": {
        "lens": {"type": "string"},
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["title", "track", "severity", "files", "problem", "proposed_body"],
                "properties": {
                    "title": {"type": "string"},
                    "track": {"type": "string", "enum": ["feature", "bugfix", "ui", "extractor"]},
                    "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                    "files": {"type": "array", "items": {"type": "string"}},
                    "problem": {"type": "string"},
                    "proposed_body": {"type": "string"},
                },
            },
        },
    },
}

RANKED_SCHEMA = {
    "type": "object",
    "required": ["candidates"],
    "properties": {
        "candidates": FINDINGS_SCHEMA["properties"]["candidates"],
    },
}

ALL_LENSES = [
    ("backend_invariants", "Financial edge cases, Decimal/date handling, reconciliation gaps, CLI ergonomics in src/scrooge/"),
    ("frontend_ux", "SvelteKit UI bugs, EN/IT localization drift, accessibility, mobile responsiveness, read-only edge cases in frontend/ and src/scrooge/web/"),
    ("tests_coverage", "Meaningful untested edge cases, Hypothesis property gaps, extractor refusal coverage in tests/"),
    ("docs_hygiene", "Documentation drift across README.md, CONTRIBUTING.md, GEMINI.md, Makefile, and deploy/"),
]

if focus and focus != "all":
    lenses = [lens for lens in ALL_LENSES if focus.lower() in lens[0] or focus.lower() in lens[1].lower()]
    if not lenses:
        lenses = [(focus, f"Targeted audit focusing on: {focus}")]
else:
    lenses = ALL_LENSES

auditor_model = config["stages"]["auditor"]["model"]
existing_block = "\n".join(existing_titles) or "(none)"


async def audit_lens(lens_tuple):
    lens_name, lens_desc = lens_tuple
    try:
        return await agent(
            f"""Perform a read-only audit of Scrooge in `{clone_dir}` (DO NOT edit any files).

Lens: {lens_name} — {lens_desc}

Existing open GitHub issues (do NOT duplicate these):
{existing_block}

Instructions:
1. Read `{clone_dir}/GEMINI.md` first.
2. Inspect real code in `{clone_dir}` and verify every finding directly against the source (no speculation).
3. Return up to 3 high-signal, concrete candidate issues worth filing on GitHub, each with exact file paths and a crisp `proposed_body` including acceptance criteria.
{skill_block("auditor")}""",
            schema=FINDINGS_SCHEMA,
            role=f"Auditor ({lens_name})",
            model=auditor_model,
        )
    except Exception as exc:
        log(f"Lens {lens_name} failed: {exc}")
        return {"lens": lens_name, "candidates": []}


phase("Parallel Codebase Audit")
raw_results = await parallel(lenses, audit_lens)

phase("Deduplicate & Rank")
all_candidates = []
for block in raw_results:
    all_candidates.extend(block.get("candidates", []))

ranked = await agent(
    f"""Deduplicate and rank these Scrooge audit candidates into the top 5-8 highest-value, concrete, non-overlapping issues.
Drop vague or low-value nits. Ensure none duplicate these open issues:
{existing_block}

Raw candidates:
{json.dumps(all_candidates, indent=2)}
{skill_block("plan_reviewer")}""",
    schema=RANKED_SCHEMA,
    role="Audit Ranker",
    model=config["stages"]["plan_reviewer"]["model"],
)

(run_dir / "result.json").write_text(json.dumps(ranked, indent=2), encoding="utf-8")
print(json.dumps(ranked, indent=2))
