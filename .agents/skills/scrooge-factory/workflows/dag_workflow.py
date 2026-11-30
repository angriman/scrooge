"""Antigravity run_workflow script for automatic multi-issue DAG discovery.

Inspects all candidate issues against the real codebase in a clean read-only
clone, infers hard architectural dependencies and soft file-overlap ordering
edges, and invokes `factory_ctl.py build-dag` to produce validated execution
waves + a Mermaid DAG diagram.

Args:
  packet_path: str — path to dag_packet.json prepared by `factory_ctl.py prepare-dag`
  skill_dir: str   — absolute path to .agents/skills/scrooge-factory
"""

import json
import subprocess
from pathlib import Path

packet = json.loads(Path(args["packet_path"]).read_text(encoding="utf-8"))
skill_dir = Path(packet.get("runtime_dir") or args["skill_dir"])
config = json.loads((skill_dir / "config.json").read_text(encoding="utf-8"))
ctl_script = str(skill_dir / "scripts" / "factory_ctl.py")
clone_dir = packet["clone_dir"]
run_dir = Path(packet["run_dir"])

DAG_ANALYSIS_SCHEMA = {
    "type": "object",
    "required": ["issue_files", "edges", "notes"],
    "properties": {
        "issue_files": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["issue", "predicted_files"],
                "properties": {
                    "issue": {"type": "integer"},
                    "predicted_files": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "edges": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["from", "to", "kind", "reason"],
                "properties": {
                    "from": {"type": "integer"},
                    "to": {"type": "integer"},
                    "kind": {"type": "string", "enum": ["hard", "soft"]},
                    "reason": {"type": "string"},
                },
            },
        },
        "notes": {"type": "array", "items": {"type": "string"}},
    },
}

issues_summary = "\n\n".join(
    f"### Issue #{i['number']}: {i['title']}\n"
    f"Track: {i['track']} | Labels: {', '.join(i.get('labels', []))} | "
    f"Explicit deps: {i.get('explicit_deps', [])}\n"
    f"{(i.get('body') or '')[:1500]}"
    for i in packet["issues"]
)

phase("Analyze Issue Dependencies & File Overlap")
analysis = await agent(
    f"""You are the Scrooge DAG Planner performing a READ-ONLY dependency analysis on {len(packet['issues'])} issues in `{clone_dir}`.

DO NOT edit any files.

Issues in this batch:
{issues_summary}

Instructions:
1. Inspect `{clone_dir}/GEMINI.md` and the relevant modules/routes/components in `{clone_dir}` to predict which files each issue will modify (`issue_files`).
2. Identify directed dependency edges between issues in this batch (`from` MUST land before `to`):
   - `kind: "hard"`: Issue `to` logically depends on a component, API, schema migration, helper, or layout introduced by issue `from`.
   - `kind: "soft"`: Both issues are likely to edit the same files/sections (e.g., same Svelte page, same CSS/tokens, same i18n block, or same Python module) and would merge-conflict if run in parallel — order the more foundational/structural issue first so the second can cleanly stack on it.
3. Keep the graph acyclic and minimal: do NOT add unnecessary edges between genuinely independent issues (we want independent issues to run in parallel in Wave 1!).
4. Prefer linear chains/trees over diamond joins (avoid making one issue depend on two unrelated branches unless truly required).
""",
    schema=DAG_ANALYSIS_SCHEMA,
    role="DAG Planner",
    model=config["stages"]["planner"]["model"],
)

analysis_path = run_dir / "dag_analysis.json"
analysis_path.write_text(json.dumps(analysis, indent=2), encoding="utf-8")

phase("Validate DAG & Build Execution Waves")
dag_out_path = run_dir / "dag_plan.json"
proc = subprocess.run(
    [
        "python3",
        ctl_script,
        "--config",
        str(skill_dir / "config.json"),
        "build-dag",
        "--packet",
        args["packet_path"],
        "--analysis",
        str(analysis_path),
        "--out",
        str(dag_out_path),
    ],
    text=True,
    capture_output=True,
    check=False,
)
if proc.returncode != 0:
    raise RuntimeError(f"build-dag failed ({proc.returncode}): {proc.stderr or proc.stdout}")

dag_plan = json.loads(dag_out_path.read_text(encoding="utf-8"))
dag_plan["issue_files"] = analysis.get("issue_files", [])
dag_plan["notes"] = analysis.get("notes", [])
dag_out_path.write_text(json.dumps(dag_plan, indent=2), encoding="utf-8")

log(f"Built DAG with {len(dag_plan['waves'])} wave(s) and {len(dag_plan['edges'])} edge(s)")
print(json.dumps(dag_plan, indent=2))
