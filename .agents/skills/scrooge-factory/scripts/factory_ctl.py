#!/usr/bin/env python3
"""Deterministic control-plane and guardrail CLI for the Scrooge Software Factory.

Zero external dependencies (stdlib Python 3.9+). All GitHub API calls (`gh`),
label state transitions, self-contained local clone creation, static diff
guardrails, gate execution, and optional external agent CLI adapters live here
so LLM stages never improvise plumbing or bypass safety checks.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = SKILL_DIR / "config.json"

FORBIDDEN_STATEMENT_EXTS = {".csv", ".tsv", ".pdf"}
FORBIDDEN_PREFIXES = ("users/", ".agents/state/", "originals/", "backups/")
ALLOWED_AGENTS_PREFIX = ".agents/skills/scrooge-factory/"
MIGRATIONS_PREFIX = "src/scrooge/storage/migrations/"

NOQA_RE = re.compile(r"#\s*noqa\b(.*)$")
TYPE_IGNORE_RE = re.compile(r"#\s*type:\s*ignore(\[[^\]]*\])?(.*)$")
SKIP_TEST_RE = re.compile(
    r"(@pytest\.mark\.(skip|skipif|xfail)\b|\bpytest\.(skip|xfail)\s*\()"
)
PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
LOCAL_USER_PATH_RE = re.compile(r"/Users/[A-Za-z0-9._-]+/")
EXPLICIT_DEP_RE = re.compile(
    r"(?:depends\s+on|blocked\s+by|requires|after)\s+((?:#\d+(?:\s*(?:,|and|&)\s*)?)+)",
    re.IGNORECASE,
)
ISSUE_REF_RE = re.compile(r"#(\d+)")


class FactoryError(RuntimeError):
    """Raised on deterministic factory control-plane errors."""


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data: dict[str, Any] = json.load(fh)
    return data


def run_cmd(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    input_text: str | None = None,
    timeout: int = 300,
    check: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        env=env,
        check=False,
    )
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise FactoryError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{detail}")
    return proc


def gh_json(args: list[str], *, cwd: Path | None = None) -> Any:
    proc = run_cmd(["gh", *args], cwd=cwd)
    raw = proc.stdout.strip()
    return json.loads(raw) if raw else None


def slugify(text: str, max_len: int = 36) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    if len(slug) > max_len:
        slug = slug[:max_len].rstrip("-")
    return slug or "task"


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def detect_track(title: str, body: str, labels: list[str]) -> str:
    """Classify an issue into one of Scrooge's four work tracks."""
    label_set = {lbl.lower() for lbl in labels}
    haystack = f"{title}\n{body}".lower()

    extractor_signals = (
        "extractor",
        "new source",
        "statement parser",
        "bank statement",
        "broker statement",
        "pension certificate",
        "src/scrooge/extractors/",
        "tests/fixtures/",
    )
    if "extractor" in label_set or any(sig in haystack for sig in extractor_signals):
        return "extractor"

    ui_labels = {"accessibility", "ui", "frontend", "ux"}
    ui_signals = (
        "frontend/",
        "/app/",
        "/app ",
        "svelte",
        "sveltekit",
        "chart",
        "mobile",
        "viewport",
        "sidebar",
        "header",
        "navbar",
        "button",
        "dialog",
        "side panel",
        "modal",
        "popover",
        "settings →",
        "settings ->",
        "scrooge-ui",
        "web ui",
        "alpine",
        "night theme",
        "light theme",
        "dark mode",
        "localization",
        "en/it",
    )
    if (label_set & ui_labels) or any(sig in haystack for sig in ui_signals):
        return "ui"

    bug_signals = ("bug", "fix ", "broken", "crash", "regression", "incorrect", "wrong ", "fails ")
    if "bug" in label_set or any(sig in title.lower() for sig in bug_signals):
        return "bugfix"

    return "feature"


def should_run_mini_plan(
    issue: dict[str, Any],
    track: str,
    predicted_files: list[str] | None = None,
) -> tuple[bool, str]:
    """Decide deterministically whether an issue warrants a separate read-only Mini-Plan turn."""
    if track == "extractor":
        return True, "extractor track always runs a mini-plan"
    if predicted_files:
        has_backend = any(f.startswith("src/") for f in predicted_files)
        has_frontend = any(f.startswith("frontend/") for f in predicted_files)
        if len(predicted_files) >= 5 or (has_backend and has_frontend):
            return True, f"larger/cross-stack scope ({len(predicted_files)} predicted files)"
        return False, f"small focused scope ({len(predicted_files)} predicted files)"

    body = issue.get("body") or ""
    headings = len(re.findall(r"^#{1,3}\s+", body, re.MULTILINE))
    bullets = len(re.findall(r"^\s*[-*]\s+", body, re.MULTILINE))
    arch_keywords = (
        "migration",
        "schema",
        "subpage",
        "redesign",
        "architecture",
        "light theme",
        "side panel",
        "dialog",
    )
    ui_design_keywords = (
        "panel",
        "card",
        "settings",
        "popover",
        "notice",
        "banner",
        "picker",
        "chart",
        "table",
        "modal",
    )
    haystack = f"{issue.get('title', '')}\n{body}".lower()
    if (
        len(body) >= 900
        or headings >= 2
        or bullets >= 5
        or any(k in haystack for k in arch_keywords)
        or (track == "ui" and any(k in haystack for k in ui_design_keywords))
    ):
        return True, "multi-part, UI design, or architectural issue specification"
    return False, "small focused issue"


def parse_explicit_deps(body: str, comments: list[dict[str, Any]] | None = None) -> list[int]:
    """Extract issue numbers from `Depends on #N`, `Blocked by #N`, `Requires #N`, `After #N`."""
    texts = [body or ""]
    for c in comments or []:
        texts.append(c.get("body") or "")
    deps: set[int] = set()
    for text in texts:
        for match in EXPLICIT_DEP_RE.finditer(text):
            for num in ISSUE_REF_RE.findall(match.group(1)):
                deps.add(int(num))
    return sorted(deps)


def _transitive_ancestors(node: int, parents_map: dict[int, set[int]]) -> set[int]:
    visited: set[int] = set()
    stack = list(parents_map.get(node, set()))
    while stack:
        cur = stack.pop()
        if cur not in visited:
            visited.add(cur)
            stack.extend(parents_map.get(cur, set()) - visited)
    return visited


def _has_cycle(nodes: list[int], parents_map: dict[int, set[int]]) -> bool:
    in_deg = {n: len(parents_map[n]) for n in nodes}
    children: dict[int, list[int]] = {n: [] for n in nodes}
    for n in nodes:
        for p in parents_map[n]:
            children[p].append(n)
    queue = [n for n in nodes if in_deg[n] == 0]
    seen = 0
    while queue:
        cur = queue.pop(0)
        seen += 1
        for ch in children[cur]:
            in_deg[ch] -= 1
            if in_deg[ch] == 0:
                queue.append(ch)
    return seen != len(nodes)


def build_execution_dag(
    issues: list[dict[str, Any]],
    inferred_edges: list[dict[str, Any]] | None = None,
    open_issue_numbers: set[int] | None = None,
) -> dict[str, Any]:
    """Build a validated execution DAG and parallel waves for a multi-issue batch.

    Edge shape: {"from": parent_num, "to": child_num, "kind": "explicit"|"hard"|"soft", "reason": str}
    Rules:
    - Explicit deps on open issues outside the batch place the issue in `blocked_external`.
    - Soft edges that introduce a cycle are dropped with a warning; hard/explicit cycles raise FactoryError.
    - Transitive reduction removes redundant edges (e.g. A->C when A->B->C) so chains flatten to 1-parent stacks.
    - Nodes with 0 parents branch from `main`; nodes with 1 parent stack cleanly on that parent's branch.
    - True multi-parent joins (2+ independent parents after reduction) are placed in `deferred_multi_parent`
      so GitHub never receives tangled multi-parent merge-commit PRs.
    """
    issue_by_num = {int(i["number"]): i for i in issues}
    batch_nums = sorted(issue_by_num.keys())
    open_set = set(open_issue_numbers or set()) | set(batch_nums)

    raw_edges: list[dict[str, Any]] = []
    blocked_external: list[dict[str, Any]] = []
    warnings: list[str] = []

    # 1. Explicit deps from issue descriptions/comments
    for num in batch_nums:
        issue = issue_by_num[num]
        explicit = parse_explicit_deps(issue.get("body") or "", issue.get("comments"))
        ext_open = [d for d in explicit if d != num and d not in issue_by_num and d in open_set]
        if ext_open:
            blocked_external.append(
                {
                    "issue": num,
                    "title": issue.get("title", ""),
                    "waiting_on": ext_open,
                    "reason": f"Depends on open issue(s) outside this batch: {', '.join(f'#{x}' for x in ext_open)}",
                }
            )
            continue
        for dep in explicit:
            if dep != num and dep in issue_by_num:
                raw_edges.append(
                    {
                        "from": dep,
                        "to": num,
                        "kind": "explicit",
                        "reason": f"Explicitly depends on #{dep}",
                    }
                )

    blocked_nums = {b["issue"] for b in blocked_external}
    active_nums = [n for n in batch_nums if n not in blocked_nums]
    active_set = set(active_nums)

    # 2. Add inferred edges (hard first, then soft)
    for edge in inferred_edges or []:
        src = int(edge["from"])
        dst = int(edge["to"])
        if src == dst or src not in active_set or dst not in active_set:
            continue
        raw_edges.append(
            {
                "from": src,
                "to": dst,
                "kind": edge.get("kind", "soft"),
                "reason": edge.get("reason", "Inferred dependency"),
            }
        )

    # Deduplicate edges preferring explicit > hard > soft
    priority = {"explicit": 3, "hard": 2, "soft": 1}
    dedup: dict[tuple[int, int], dict[str, Any]] = {}
    for edge in raw_edges:
        key = (edge["from"], edge["to"])
        if key not in dedup or priority.get(edge["kind"], 0) > priority.get(dedup[key]["kind"], 0):
            dedup[key] = edge

    # 3. Validate hard/explicit subgraph is acyclic, then add soft edges only if they keep it acyclic
    parents_map: dict[int, set[int]] = {n: set() for n in active_nums}
    accepted_edges: list[dict[str, Any]] = []

    for edge in sorted(dedup.values(), key=lambda e: (-priority.get(e["kind"], 0), e["from"], e["to"])):
        if edge["kind"] in ("explicit", "hard"):
            parents_map[edge["to"]].add(edge["from"])
            accepted_edges.append(edge)

    if _has_cycle(active_nums, parents_map):
        raise FactoryError("Cyclic hard/explicit dependency detected among issues; resolve manually before running.")

    for edge in sorted(dedup.values(), key=lambda e: (e["from"], e["to"])):
        if edge["kind"] != "soft":
            continue
        parents_map[edge["to"]].add(edge["from"])
        if _has_cycle(active_nums, parents_map):
            parents_map[edge["to"]].remove(edge["from"])
            warnings.append(
                f"Dropped soft cycle edge #{edge['from']} -> #{edge['to']} ({edge['reason']})."
            )
        else:
            accepted_edges.append(edge)

    # 4. Transitive reduction: drop edge u -> v if v is already reachable from another parent of v via u
    reduced_edges: list[dict[str, Any]] = []
    for edge in accepted_edges:
        u, v = edge["from"], edge["to"]
        other_parents = parents_map[v] - {u}
        reachable_indirectly = any(
            u in _transitive_ancestors(op, parents_map) for op in other_parents
        )
        if reachable_indirectly:
            parents_map[v].remove(u)
        else:
            reduced_edges.append(edge)

    # 5. Defer true multi-parent joins (and their descendants) to keep every PR clean (0 or 1 parent)
    deferred_multi_parent: list[dict[str, Any]] = []
    deferred_set: set[int] = set()
    changed = True
    while changed:
        changed = False
        for num in active_nums:
            if num in deferred_set:
                continue
            direct = sorted(parents_map[num])
            if len(direct) > 1:
                deferred_set.add(num)
                deferred_multi_parent.append(
                    {
                        "issue": num,
                        "title": issue_by_num[num].get("title", ""),
                        "parents": direct,
                        "reason": f"Depends on multiple independent branches ({', '.join(f'#{p}' for p in direct)}); merge prerequisites first to avoid tangled PRs.",
                    }
                )
                changed = True
            elif any(p in deferred_set for p in direct):
                deferred_set.add(num)
                deferred_multi_parent.append(
                    {
                        "issue": num,
                        "title": issue_by_num[num].get("title", ""),
                        "parents": direct,
                        "reason": f"Descendant of deferred multi-parent issue #{direct[0]}.",
                    }
                )
                changed = True

    schedulable = [n for n in active_nums if n not in deferred_set]
    final_edges = [
        e for e in reduced_edges if e["from"] not in deferred_set and e["to"] not in deferred_set
    ]

    # 6. Group into topological waves
    remaining = set(schedulable)
    completed: set[int] = set()
    waves: list[list[dict[str, Any]]] = []
    while remaining:
        wave_nums = sorted(
            n for n in remaining if parents_map[n].issubset(completed)
        )
        if not wave_nums:
            raise FactoryError("Unable to schedule remaining DAG nodes (unexpected cycle).")
        wave_entries: list[dict[str, Any]] = []
        for n in wave_nums:
            direct = sorted(parents_map[n])
            parent_num = direct[0] if direct else None
            issue = issue_by_num[n]
            wave_entries.append(
                {
                    "issue": n,
                    "title": issue.get("title", ""),
                    "track": issue.get("track") or detect_track(issue.get("title", ""), issue.get("body") or "", issue.get("labels") or []),
                    "parent_issue": parent_num,
                    "stack_mode": "stacked" if parent_num is not None else "main",
                }
            )
        waves.append(wave_entries)
        completed.update(wave_nums)
        remaining.difference_update(wave_nums)

    # 7. Render Mermaid DAG diagram for chat display
    mermaid_lines = ["flowchart LR"]
    for n in schedulable:
        title_clean = issue_by_num[n].get("title", "").replace('"', "'")[:48]
        mermaid_lines.append(f'    I{n}["#{n}: {title_clean}"]')
    for edge in final_edges:
        arrow = "-->" if edge["kind"] in ("explicit", "hard") else "-.->"
        lbl = edge["kind"]
        mermaid_lines.append(f'    I{edge["from"]} {arrow}|{lbl}| I{edge["to"]}')
    for b in blocked_external:
        mermaid_lines.append(f'    I{b["issue"]}["#{b["issue"]} (blocked externally)"]')
    for d in deferred_multi_parent:
        mermaid_lines.append(f'    I{d["issue"]}["#{d["issue"]} (deferred join)"]')

    return {
        "ok": True,
        "waves": waves,
        "edges": final_edges,
        "blocked_external": blocked_external,
        "deferred_multi_parent": deferred_multi_parent,
        "warnings": warnings,
        "mermaid": "\n".join(mermaid_lines),
    }


def resolve_state_dir(workspace: Path) -> Path:
    return workspace / ".agents" / "state" / "scrooge-factory"


def resolve_main_repo(workspace: Path) -> Path:
    """Return the workspace path (or main checkout if resolvable) for git operations."""
    proc = run_cmd(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=workspace,
        check=False,
    )
    if proc.returncode == 0:
        common_git = Path(proc.stdout.strip())
        if common_git.name == ".git":
            return common_git.parent
    return workspace


def find_uv_executable(repo: Path) -> str:
    local_uv = repo / ".local" / "bin" / "uv"
    if local_uv.exists():
        return str(repo / "uv")
    which_uv = shutil.which("uv")
    if which_uv:
        return which_uv
    repo_uv = repo / "uv"
    if repo_uv.exists():
        return str(repo_uv)
    return "uv"


def classify_touched_areas(changed_files: list[str]) -> dict[str, bool]:
    return {
        "python": any(
            f.startswith(("src/", "tests/")) and f.endswith(".py") or f == "pyproject.toml"
            for f in changed_files
        ),
        "frontend": any(f.startswith("frontend/") for f in changed_files),
        "web": any(
            f.startswith("frontend/") or f.startswith("src/scrooge/web/")
            for f in changed_files
        ),
        "migrations": any(f.startswith(MIGRATIONS_PREFIX) for f in changed_files),
        "extractor": any(
            f.startswith("src/scrooge/extractors/") or f.startswith("tests/fixtures/")
            for f in changed_files
        ),
        "deploy": any(f == "Dockerfile" or f.startswith("deploy/") for f in changed_files),
    }


def _has_explanation_comment(trailing: str) -> bool:
    """Check whether a `# noqa` or `# type: ignore` has an inline `# reason` comment."""
    stripped = trailing.strip()
    if not stripped:
        return False
    # For `# noqa: S608  # reason`, strip the optional `: CODE1, CODE2` first.
    if stripped.startswith(":"):
        after_colon = stripped[1:].lstrip()
        # Split on '#' to look for a trailing explanation comment.
        if "#" not in after_colon:
            return False
        reason = after_colon.split("#", 1)[1].strip()
        return len(reason) >= 3
    if "#" in stripped:
        reason = stripped.split("#", 1)[1].strip()
        return len(reason) >= 3
    return False


def _inspect_added_lines(diff_text: str) -> list[dict[str, str]]:
    """Run deterministic checks on added lines in a unified diff."""
    violations: list[dict[str, str]] = []
    current_file = ""
    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        added = line[1:]

        if PRIVATE_KEY_RE.search(added):
            violations.append(
                {
                    "file": current_file,
                    "rule": "no-secrets",
                    "detail": "Private key material detected in added line.",
                }
            )

        if LOCAL_USER_PATH_RE.search(added):
            violations.append(
                {
                    "file": current_file,
                    "rule": "no-local-user-paths",
                    "detail": f"Hardcoded macOS user path detected: {added.strip()[:120]}",
                }
            )

        if current_file == "pyproject.toml":
            lower = added.strip().lower()
            if lower.startswith("fail_under"):
                match = re.search(r"fail_under\s*=\s*(\d+)", lower)
                if match and int(match.group(1)) < 90:
                    violations.append(
                        {
                            "file": current_file,
                            "rule": "no-lower-coverage",
                            "detail": f"Coverage floor lowered below 90: {added.strip()}",
                        }
                    )
            if re.match(r"strict\s*=\s*false\b", lower):
                violations.append(
                    {
                        "file": current_file,
                        "rule": "no-weaken-mypy",
                        "detail": "mypy strict mode disabled in pyproject.toml.",
                    }
                )

        if current_file == "Makefile" and "strict-cover" in added and "--fail-under=100" not in added:
            if "--fail-under=" in added:
                violations.append(
                    {
                        "file": current_file,
                        "rule": "no-lower-strict-cover",
                        "detail": f"strict-cover floor modified: {added.strip()}",
                    }
                )

        if current_file.startswith("tests/") and current_file.endswith(".py"):
            if SKIP_TEST_RE.search(added):
                violations.append(
                    {
                        "file": current_file,
                        "rule": "no-skip-tests",
                        "detail": f"Skipped/xfail test added: {added.strip()[:120]}",
                    }
                )

        if current_file.endswith(".py"):
            noqa_match = NOQA_RE.search(added)
            if noqa_match and not _has_explanation_comment(noqa_match.group(1)):
                violations.append(
                    {
                        "file": current_file,
                        "rule": "explain-noqa",
                        "detail": f"`# noqa` without inline explanation comment: {added.strip()[:120]}",
                    }
                )
            ti_match = TYPE_IGNORE_RE.search(added)
            if ti_match:
                if not ti_match.group(1):
                    violations.append(
                        {
                            "file": current_file,
                            "rule": "explain-type-ignore",
                            "detail": f"Bare `# type: ignore` without error code: {added.strip()[:120]}",
                        }
                    )
                elif not _has_explanation_comment(ti_match.group(2)):
                    violations.append(
                        {
                            "file": current_file,
                            "rule": "explain-type-ignore",
                            "detail": f"`# type: ignore` without inline explanation comment: {added.strip()[:120]}",
                        }
                    )

    return violations


def check_diff_guardrails(
    repo: Path,
    base_ref: str = "origin/main",
    *,
    browser_smoke_enabled: bool = False,
) -> dict[str, Any]:
    """Deterministically validate git hygiene, privacy rules, and Scrooge invariants."""
    violations: list[dict[str, str]] = []

    status = run_cmd(["git", "status", "--porcelain"], cwd=repo).stdout.strip()
    if status:
        violations.append(
            {
                "file": ".",
                "rule": "clean-working-tree",
                "detail": "Working tree has uncommitted changes; commit or discard before review.",
            }
        )

    commits_raw = run_cmd(
        ["git", "rev-list", "--count", f"{base_ref}..HEAD"], cwd=repo
    ).stdout.strip()
    commits_ahead = int(commits_raw) if commits_raw.isdigit() else 0
    if commits_ahead == 0:
        violations.append(
            {
                "file": ".",
                "rule": "non-empty-branch",
                "detail": f"No commits ahead of {base_ref}.",
            }
        )

    name_status_raw = run_cmd(
        ["git", "diff", "--name-status", f"{base_ref}..HEAD"], cwd=repo
    ).stdout
    changed_files: list[str] = []
    for raw_line in name_status_raw.splitlines():
        if not raw_line.strip():
            continue
        parts = raw_line.split("\t")
        code = parts[0]
        path = parts[-1]
        old_path = parts[1] if len(parts) >= 3 else path
        changed_files.append(path)

        # Privacy & real-data guardrails
        is_forbidden_agents = path.startswith(".agents/") and not path.startswith(
            ALLOWED_AGENTS_PREFIX
        )
        if (
            is_forbidden_agents
            or any(path.startswith(prefix) for prefix in FORBIDDEN_PREFIXES)
            or path.endswith(".db")
        ):
            violations.append(
                {
                    "file": path,
                    "rule": "forbidden-path",
                    "detail": f"Sensitive or local-only path must never be committed: {path}",
                }
            )
        ext = Path(path).suffix.lower()
        if ext in FORBIDDEN_STATEMENT_EXTS and not path.startswith("tests/fixtures/"):
            violations.append(
                {
                    "file": path,
                    "rule": "no-real-statements",
                    "detail": f"Statement file ({ext}) outside tests/fixtures/: {path}",
                }
            )

        # Append-only migrations guardrail
        if old_path.startswith(MIGRATIONS_PREFIX) and not code.startswith("A"):
            violations.append(
                {
                    "file": old_path,
                    "rule": "append-only-migrations",
                    "detail": f"Existing migration must never be edited, renamed, or deleted ({code}): {old_path}",
                }
            )

    diff_text = run_cmd(["git", "diff", "-U0", f"{base_ref}..HEAD"], cwd=repo).stdout
    violations.extend(_inspect_added_lines(diff_text))

    touched = classify_touched_areas(changed_files)
    return {
        "ok": len(violations) == 0,
        "base_ref": base_ref,
        "commits_ahead": commits_ahead,
        "changed_files": changed_files,
        "touched": touched,
        "needs_browser_smoke": bool(browser_smoke_enabled and touched["frontend"]),
        "violations": violations,
    }


def filter_human_feedback(
    *,
    review_threads: list[dict[str, Any]],
    issue_comments: list[dict[str, Any]],
    status_checks: list[dict[str, Any]],
    marker: str,
) -> dict[str, Any]:
    """Extract actionable human review threads, comments, and failed CI checks."""
    unresolved_threads: list[dict[str, Any]] = []
    for thread in review_threads:
        if thread.get("isResolved"):
            continue
        comments = thread.get("comments", {}).get("nodes", [])
        human_comments = [
            c for c in comments if marker not in (c.get("body") or "")
        ]
        if not human_comments:
            continue
        # If the latest comment is from the factory itself, skip unless a newer human reply exists.
        if comments and marker in (comments[-1].get("body") or ""):
            continue
        latest = human_comments[-1]
        unresolved_threads.append(
            {
                "thread_id": thread.get("id", ""),
                "path": thread.get("path", ""),
                "line": thread.get("line") or thread.get("originalLine"),
                "author": (latest.get("author") or {}).get("login", "unknown"),
                "body": (latest.get("body") or "").strip(),
                "url": latest.get("url", ""),
            }
        )

    last_factory_idx = -1
    for idx, comment in enumerate(issue_comments):
        if marker in (comment.get("body") or ""):
            last_factory_idx = idx

    new_comments: list[dict[str, Any]] = []
    for comment in issue_comments[last_factory_idx + 1 :]:
        body = (comment.get("body") or "").strip()
        if not body or marker in body:
            continue
        new_comments.append(
            {
                "id": comment.get("id", ""),
                "author": (comment.get("author") or {}).get("login", "unknown"),
                "body": body,
                "created_at": comment.get("createdAt", ""),
            }
        )

    failed_checks: list[dict[str, Any]] = []
    for check in status_checks:
        conclusion = (check.get("conclusion") or "").upper()
        state = (check.get("state") or "").upper()
        if conclusion in {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED"} or state == "FAILURE":
            failed_checks.append(
                {
                    "name": check.get("name") or check.get("context") or "unknown",
                    "conclusion": conclusion or state,
                    "details_url": check.get("detailsUrl") or check.get("targetUrl") or "",
                }
            )

    return {
        "unresolved_threads": unresolved_threads,
        "new_comments": new_comments,
        "failed_checks": failed_checks,
        "needs_action": bool(unresolved_threads or new_comments or failed_checks),
    }


def compute_label_delta(
    target_state: str,
    config: dict[str, Any],
) -> tuple[list[str], list[str]]:
    """Compute exact (add_labels, remove_labels) for a factory state transition."""
    labels_cfg = config["labels"]
    all_factory = {spec["name"] for spec in labels_cfg.values()}
    if target_state == "plan_posted":
        return [], [labels_cfg["plan"]["name"], labels_cfg["in_progress"]["name"]]
    if target_state not in labels_cfg:
        raise FactoryError(f"Unknown target state: {target_state}")
    target_name = labels_cfg[target_state]["name"]
    remove = sorted(all_factory - {target_name})
    return [target_name], remove


def build_external_adapter_cmd(adapter_cfg: dict[str, Any], prompt: str) -> list[str]:
    base_cmd = list(adapter_cfg["cmd"])
    return [*base_cmd, prompt]


def run_external_stage(
    adapter_name: str,
    prompt: str,
    cwd: Path,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Pluggable subprocess adapter for invoking external coding CLIs (`claude`, `gemini`, `codex`)."""
    adapters = config.get("external_cli_adapters", {})
    if adapter_name not in adapters:
        raise FactoryError(f"Unknown external CLI adapter: {adapter_name}")
    adapter_cfg = adapters[adapter_name]
    cmd = build_external_adapter_cmd(adapter_cfg, prompt)
    timeout = int(adapter_cfg.get("timeout_sec", 600))
    proc = run_cmd(cmd, cwd=cwd, timeout=timeout, check=False)
    output: Any = proc.stdout.strip()
    if output.startswith("{") or output.startswith("["):
        try:
            output = json.loads(output)
        except json.JSONDecodeError:
            pass
    return {
        "ok": proc.returncode == 0,
        "adapter": adapter_name,
        "returncode": proc.returncode,
        "output": output,
        "stderr": proc.stderr.strip(),
    }


def format_pr_body(
    issue: dict[str, Any],
    result: dict[str, Any],
    marker: str,
) -> str:
    """Format a structured, Scrooge-style Pull Request body."""
    issue_num = issue["number"]
    track = result.get("track") or issue.get("track", "feature")
    status = result.get("status", "blocked")
    summary = (result.get("summary") or "").strip() or f"Addresses #{issue_num}."
    gates = result.get("gates") or {}
    reviews = result.get("reviews") or []
    browser = result.get("browser_smoke")
    parent_issue = result.get("parent_issue") or issue.get("parent_issue")
    parent_pr_url = result.get("parent_pr_url") or issue.get("parent_pr_url")

    lines = [
        marker,
        "## Summary",
        "",
        summary,
        "",
        f"Closes #{issue_num}" if status == "approved" else f"Related to #{issue_num} (Draft — factory blocked)",
        "",
    ]
    if parent_issue:
        stack_ref = f"{parent_pr_url} (issue #{parent_issue})" if parent_pr_url else f"issue #{parent_issue}"
        lines.extend([f"**Stacked on:** {stack_ref}", ""])
    lines.extend(
        [
            f"**Track:** `{track}` | **Cycles used:** {result.get('cycles_used', 1)}",
            "",
            "## Verification Gates",
            "",
            "| Gate | Result |",
            "| --- | --- |",
            f"| Static diff guardrails | {'PASS' if gates.get('verify_diff_ok') else 'FAIL'} |",
            f"| `make check` (ruff, mypy --strict, pytest + coverage) | {'PASS' if gates.get('make_check_ok') else 'FAIL'} |",
        ]
    )
    if gates.get("web_check_ran"):
        lines.append(
            f"| `make web-check` (prettier, svelte-check, vitest) | {'PASS' if gates.get('web_check_ok') else 'FAIL'} |"
        )
    if browser is not None:
        b_status = "PASS" if browser.get("passed") else "FAIL"
        lines.append(f"| Browser smoke (`make dev-db`) | {b_status} — {browser.get('notes', '')} |")

    if reviews:
        lines.extend(["", "## Independent Reviews", "", "| Reviewer | Verdict | Notes |", "| --- | --- | --- |"])
        for rev in reviews:
            blocking = len(rev.get("blocking_issues") or [])
            notes = "; ".join(rev.get("non_blocking_notes") or []) or (
                f"{blocking} blocking issue(s)" if blocking else "Clean"
            )
            lines.append(f"| `{rev.get('reviewer', 'reviewer')}` | `{rev.get('verdict', 'unknown')}` | {notes[:160]} |")

    if status != "approved":
        diags = result.get("blocking_diagnostics") or []
        lines.extend(["", "## Blocking Diagnostics (Retry Cap Exhausted)", ""])
        if diags:
            for item in diags:
                lines.append(f"- {item}")
        else:
            lines.append("- Review or gate failure remained after max fix cycles; see run logs.")

    media_items = result.get("media") or []
    if media_items:
        lines.extend(["", "## Visual Preview", ""])
        before_item = next((m for m in media_items if m.get("kind") == "before" and m.get("url")), None)
        after_item = next((m for m in media_items if m.get("kind") == "screenshot" and m.get("url")), None)
        if before_item and after_item:
            lines.extend(
                [
                    "| Before | After |",
                    "| --- | --- |",
                    f"| ![Before]({before_item['url']}) | ![{after_item.get('caption') or 'After'}]({after_item['url']}) |",
                    "",
                ]
            )
        else:
            for item in (before_item, after_item):
                if item:
                    caption = item.get("caption") or item.get("filename") or "Preview"
                    lines.extend([f"![{caption}]({item['url']})", ""])
        for item in media_items:
            if item.get("kind") == "video" and item.get("url"):
                caption = item.get("caption") or item.get("filename") or "Interaction demo"
                lines.extend(
                    [
                        f"**Interaction demo:** {caption}",
                        "",
                        f"![{caption}]({item['url']})",
                        "",
                    ]
                )

    return "\n".join(lines) + "\n"


def prune_media_dirs(root: Path, keep: int) -> list[str]:
    """Keep the newest `keep` `issue-*` directories under `root`, removing older ones."""
    if keep <= 0 or not root.exists():
        return []
    dirs = [d for d in root.iterdir() if d.is_dir() and d.name.startswith("issue-")]
    # Sort numerically by issue number (descending) so newest issues are retained.
    def _sort_key(d: Path) -> int:
        tail = d.name.split("-", 1)[1]
        return int(tail) if tail.isdigit() else 0

    dirs.sort(key=_sort_key, reverse=True)
    removed: list[str] = []
    for stale in dirs[keep:]:
        shutil.rmtree(stale)
        removed.append(stale.name)
    return removed


def upload_pr_media(
    *,
    main_repo: Path,
    issue_num: int,
    media_files: list[dict[str, Any]],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    """Push captured synthetic dev-db screenshots/GIFs to an orphan branch for inline PR previews."""
    if not media_files:
        return []
    branch = config.get("pr_media_branch", "pr-media")
    keep = int(config.get("pr_media_keep", 30))
    repo_slug = config["repo"]
    origin_url = run_cmd(["git", "remote", "get-url", "origin"], cwd=main_repo).stdout.strip()

    with tempfile.TemporaryDirectory(prefix="scrooge-pr-media-") as tmp:
        work = Path(tmp) / "media-repo"
        remote_exists = (
            run_cmd(["git", "ls-remote", "--heads", origin_url, branch], check=False).stdout.strip()
            != ""
        )
        if remote_exists:
            run_cmd(["git", "clone", "--depth", "1", "--branch", branch, origin_url, str(work)])
        else:
            work.mkdir(parents=True)
            run_cmd(["git", "init"], cwd=work)
            run_cmd(["git", "checkout", "--orphan", branch], cwd=work)
            run_cmd(["git", "remote", "add", "origin", origin_url], cwd=work)

        # Configure committer identity from main repo if needed
        for key, fallback in (("user.name", "Scrooge Factory"), ("user.email", "factory@local")):
            val = run_cmd(["git", "config", "--get", key], cwd=main_repo, check=False).stdout.strip()
            run_cmd(["git", "config", key, val or fallback], cwd=work)

        target_dir = work / f"issue-{issue_num}"
        if target_dir.exists():
            shutil.rmtree(target_dir)
        target_dir.mkdir(parents=True, exist_ok=True)

        uploaded: list[dict[str, Any]] = []
        for item in media_files:
            src = Path(item["path"])
            if not src.exists():
                continue
            filename = item.get("filename") or src.name
            shutil.copy2(src, target_dir / filename)
            uploaded.append(
                {
                    "kind": item.get("kind", "screenshot"),
                    "filename": filename,
                    "caption": item.get("caption") or filename,
                    "url": f"https://raw.githubusercontent.com/{repo_slug}/{branch}/issue-{issue_num}/{filename}",
                }
            )

        if not uploaded:
            return []

        prune_media_dirs(work, keep)
        run_cmd(["git", "add", "-A"], cwd=work)
        status = run_cmd(["git", "status", "--porcelain"], cwd=work).stdout.strip()
        if status:
            run_cmd(["git", "commit", "-m", f"Update PR media for issue #{issue_num}"], cwd=work)
            run_cmd(["git", "push", "origin", f"HEAD:refs/heads/{branch}"], cwd=work)
        return uploaded


def _wait_for_http(url: str, timeout_sec: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:  # noqa: S310  # local 127.0.0.1 smoke server only
                if resp.status < 500:
                    return
        except (urllib.error.URLError, OSError):
            time.sleep(0.3)
    raise FactoryError(f"Timed out waiting for local Scrooge server at {url}")


def _pick_free_port(preferred: int = 0) -> int:
    """Return `preferred` when available on 127.0.0.1, else an OS-assigned free ephemeral port."""
    if preferred > 0:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", preferred))
                return preferred
            except OSError:
                pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def capture_and_upload_media(
    *,
    repo_dir: Path,
    main_repo: Path,
    issue_num: int,
    media_plan: dict[str, Any],
    out_dir: Path,
    config: dict[str, Any],
    upload: bool = True,
    prefix: str = "after",
    extra_files: list[dict[str, Any]] | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Build synthetic make dev-db, serve locally, capture screenshot/GIF via Playwright, and upload."""
    spa_index = repo_dir / "src" / "scrooge" / "web" / "spa" / "index.html"
    if not spa_index.exists():
        frontend_dir = repo_dir / "frontend"
        if (frontend_dir / "node_modules").exists():
            run_cmd(["npm", "run", "build"], cwd=frontend_dir, timeout=300)
        else:
            run_cmd(["make", "web"], cwd=repo_dir, timeout=300)

    # Strictly synthetic dev database (never real user data)
    run_cmd(["make", "dev-db"], cwd=repo_dir, timeout=180)

    preferred_port = int(config.get("pr_media_port", 18766)) if port is None else int(port)
    chosen_port = _pick_free_port(preferred_port)
    uv_bin = str(repo_dir / "uv") if (repo_dir / ".local" / "bin" / "uv").exists() else find_uv_executable(main_repo)
    serve_cmd = [
        uv_bin,
        "run",
        "scrooge",
        "serve",
        "--config",
        "output/dev/scrooge.yaml",
        "--rules",
        "output/dev/rules.yaml",
        "--instruments",
        "output/dev/instruments.yaml",
        "--port",
        str(chosen_port),
    ]
    out_dir.mkdir(parents=True, exist_ok=True)
    plan_file = out_dir / f"{prefix}_plan.json"
    plan_file.write_text(json.dumps(media_plan, indent=2), encoding="utf-8")

    capture_script = SKILL_DIR / "scripts" / "capture_media.mjs"
    tools_dir = main_repo / ".agents" / "state" / "scrooge-factory" / "tools"
    server = subprocess.Popen(
        serve_cmd,
        cwd=str(repo_dir),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_for_http(f"http://127.0.0.1:{chosen_port}/app", timeout_sec=25.0)
        proc = run_cmd(
            [
                "node",
                str(capture_script),
                "--url",
                f"http://127.0.0.1:{chosen_port}",
                "--plan",
                str(plan_file),
                "--out-dir",
                str(out_dir),
                "--tools-dir",
                str(tools_dir),
                "--prefix",
                prefix,
            ],
            cwd=repo_dir,
            timeout=120,
        )
        captured: dict[str, Any] = json.loads(proc.stdout)
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=5)

    files = list(extra_files or []) + list(captured.get("files") or [])
    uploaded = (
        upload_pr_media(main_repo=main_repo, issue_num=issue_num, media_files=files, config=config)
        if upload
        else files
    )
    return {
        "ok": True,
        "uploaded": upload,
        "media": uploaded,
        "measurements": captured.get("measurements") or [],
        "console_errors": captured.get("console_errors") or [],
        "warnings": captured.get("warnings") or [],
    }


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------


def cmd_init_labels(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    repo = config["repo"]
    created: list[str] = []
    for spec in config["labels"].values():
        run_cmd(
            [
                "gh",
                "label",
                "create",
                spec["name"],
                "--repo",
                repo,
                "--color",
                spec["color"],
                "--description",
                spec["description"],
                "--force",
            ]
        )
        created.append(spec["name"])
    return {"ok": True, "repo": repo, "labels": created}


def _find_ffmpeg() -> str | None:
    for candidate in ("ffmpeg", "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
        if "/" in candidate:
            if Path(candidate).exists():
                return candidate
        else:
            found = shutil.which(candidate)
            if found:
                return found
    return None


def cmd_setup_media(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(args.workspace).resolve()
    main_repo = resolve_main_repo(workspace)
    npm_bin = shutil.which("npm")
    npx_bin = shutil.which("npx")
    if not npm_bin or not npx_bin:
        raise FactoryError("Node.js (npm and npx) is required to install Playwright media tools.")

    tools_dir = main_repo / ".agents" / "state" / "scrooge-factory" / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)
    pkg_json = tools_dir / "package.json"
    if not pkg_json.exists():
        pkg_json.write_text('{"private": true}\n', encoding="utf-8")

    run_cmd([npm_bin, "install", "--no-fund", "--no-audit", "playwright"], cwd=tools_dir, timeout=300)
    run_cmd([npx_bin, "playwright", "install", "chromium"], cwd=tools_dir, timeout=600)

    ffmpeg = _find_ffmpeg()
    return {
        "ok": True,
        "tools_dir": str(tools_dir),
        "playwright_installed": (tools_dir / "node_modules" / "playwright").exists(),
        "ffmpeg": ffmpeg or "missing",
        "note": (
            "Ready for 2x screenshots and 12fps interaction GIFs."
            if ffmpeg
            else "Playwright ready for 2x screenshots. Install ffmpeg to enable animated interaction GIFs."
        ),
    }


def cmd_preflight(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(args.workspace).resolve()
    main_repo = resolve_main_repo(workspace)
    checks: dict[str, Any] = {
        "workspace": str(workspace),
        "main_repo": str(main_repo),
        "repo": config["repo"],
    }

    gh_auth = run_cmd(["gh", "auth", "status"], check=False)
    checks["gh_auth"] = gh_auth.returncode == 0
    checks["uv"] = find_uv_executable(main_repo)
    checks["uv_available"] = bool(shutil.which("uv") or (main_repo / ".local" / "bin" / "uv").exists() or (main_repo / "uv").exists())
    checks["tesseract"] = str(main_repo / ".local" / "ocr" / "tesseract") if (main_repo / ".local" / "ocr" / "tesseract").exists() else (shutil.which("tesseract") or "missing")
    checks["node"] = shutil.which("node") or "missing"
    checks["npm"] = shutil.which("npm") or "missing"
    checks["ffmpeg"] = _find_ffmpeg() or "missing"
    tools_dir = main_repo / ".agents" / "state" / "scrooge-factory" / "tools"
    checks["playwright_installed"] = (tools_dir / "node_modules" / "playwright").exists()
    checks["venv_present"] = (main_repo / ".venv").exists() or (workspace / ".venv").exists()

    labels_data = gh_json(["label", "list", "--repo", config["repo"], "--limit", "100", "--json", "name"])
    existing = {item["name"] for item in (labels_data or [])}
    required = {spec["name"] for spec in config["labels"].values()}
    checks["missing_labels"] = sorted(required - existing)
    base_dir = Path(args.config).resolve().parent
    all_loaded: set[str] = set()
    all_missing: set[str] = set()
    for stage_name in (config.get("stages") or {}):
        stage_info = load_stage_skills(config, stage_name, base_dir=base_dir)
        all_loaded.update(stage_info["loaded"])
        all_missing.update(stage_info["missing"])
    checks["stage_skills"] = {
        "loaded": sorted(all_loaded),
        "missing": sorted(all_missing),
    }
    checks["ok"] = bool(checks["gh_auth"] and checks["uv_available"] and not checks["missing_labels"])
    return checks


def _fetch_pr_threads_graphql(repo: str, pr_number: int) -> dict[str, Any]:
    owner, name = repo.split("/", 1)
    query = """
    query($owner: String!, $name: String!, $number: Int!) {
      repository(owner: $owner, name: $name) {
        pullRequest(number: $number) {
          number
          title
          url
          headRefName
          baseRefName
          isDraft
          body
          comments(last: 50) {
            nodes { id body createdAt author { login } }
          }
          reviewThreads(last: 50) {
            nodes {
              id
              isResolved
              path
              line
              originalLine
              comments(last: 20) {
                nodes { body url author { login } }
              }
            }
          }
          commits(last: 1) {
            nodes {
              commit {
                statusCheckRollup {
                  contexts(last: 50) {
                    nodes {
                      ... on CheckRun { name conclusion detailsUrl }
                      ... on StatusContext { context state targetUrl }
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
    """
    data = gh_json(
        [
            "api",
            "graphql",
            "-f",
            f"query={query}",
            "-f",
            f"owner={owner}",
            "-f",
            f"name={name}",
            "-F",
            f"number={pr_number}",
        ]
    )
    pr = data["data"]["repository"]["pullRequest"]
    commits = pr.get("commits", {}).get("nodes", [])
    rollup_nodes: list[dict[str, Any]] = []
    if commits:
        rollup = commits[0].get("commit", {}).get("statusCheckRollup") or {}
        rollup_nodes = rollup.get("contexts", {}).get("nodes", [])
    return {
        "pr": pr,
        "review_threads": pr.get("reviewThreads", {}).get("nodes", []),
        "issue_comments": pr.get("comments", {}).get("nodes", []),
        "status_checks": rollup_nodes,
    }


def cmd_status(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    repo = config["repo"]
    marker = config["comment_marker"]
    buckets: dict[str, list[dict[str, Any]]] = {}
    for key, spec in config["labels"].items():
        issues = gh_json(
            [
                "issue",
                "list",
                "--repo",
                repo,
                "--state",
                "open",
                "--label",
                spec["name"],
                "--limit",
                "50",
                "--json",
                "number,title,url,labels,updatedAt",
            ]
        )
        buckets[key] = issues or []

    prs_raw = gh_json(
        [
            "pr",
            "list",
            "--repo",
            repo,
            "--state",
            "open",
            "--limit",
            "30",
            "--json",
            "number,title,url,headRefName,isDraft,updatedAt",
        ]
    ) or []
    prefix = config["branch_prefix"]
    factory_prs: list[dict[str, Any]] = []
    for pr in prs_raw:
        if not pr.get("headRefName", "").startswith(prefix):
            continue
        details = _fetch_pr_threads_graphql(repo, int(pr["number"]))
        feedback = filter_human_feedback(
            review_threads=details["review_threads"],
            issue_comments=details["issue_comments"],
            status_checks=details["status_checks"],
            marker=marker,
        )
        factory_prs.append(
            {
                "number": pr["number"],
                "title": pr["title"],
                "url": pr["url"],
                "branch": pr["headRefName"],
                "is_draft": pr["isDraft"],
                "unresolved_threads": len(feedback["unresolved_threads"]),
                "new_comments": len(feedback["new_comments"]),
                "failed_checks": len(feedback["failed_checks"]),
                "needs_action": feedback["needs_action"],
            }
        )

    return {"ok": True, "repo": repo, "issues": buckets, "factory_prs": factory_prs}


def cmd_fetch_queue(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    label_name = config["labels"][args.mode]["name"]
    limit = args.limit or config["max_parallel_issues"]
    issues = gh_json(
        [
            "issue",
            "list",
            "--repo",
            config["repo"],
            "--state",
            "open",
            "--label",
            label_name,
            "--limit",
            str(limit),
            "--json",
            "number,title,body,url,labels",
        ]
    ) or []
    enriched = []
    for item in issues:
        lbls = [lbl["name"] for lbl in item.get("labels", [])]
        enriched.append(
            {
                "number": item["number"],
                "title": item["title"],
                "url": item["url"],
                "labels": lbls,
                "track": detect_track(item["title"], item.get("body") or "", lbls),
            }
        )
    return {"ok": True, "mode": args.mode, "issues": enriched}


def _fetch_issue_detail(repo: str, issue_num: int) -> dict[str, Any]:
    data = gh_json(
        [
            "issue",
            "view",
            str(issue_num),
            "--repo",
            repo,
            "--json",
            "number,title,body,url,labels,comments,state",
        ]
    )
    lbls = [lbl["name"] for lbl in data.get("labels", [])]
    return {
        "number": data["number"],
        "title": data["title"],
        "body": data.get("body") or "",
        "url": data["url"],
        "state": data.get("state", "OPEN"),
        "labels": lbls,
        "track": detect_track(data["title"], data.get("body") or "", lbls),
        "comments": [
            {
                "author": (c.get("author") or {}).get("login", "unknown"),
                "body": c.get("body") or "",
                "created_at": c.get("createdAt", ""),
            }
            for c in data.get("comments", [])
        ],
    }


def _apply_label_transition(repo: str, issue_num: int, add: list[str], remove: list[str]) -> None:
    cmd = ["gh", "issue", "edit", str(issue_num), "--repo", repo]
    for lbl in add:
        cmd.extend(["--add-label", lbl])
    for lbl in remove:
        cmd.extend(["--remove-label", lbl])
    if len(cmd) > 6:
        run_cmd(cmd)


def _cow_copy_tree(src: Path, dst: Path) -> None:
    """Copy directory into sandbox clone, using APFS copy-on-write (`cp -cR`) on macOS when available."""
    if dst.exists():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin":
        proc = run_cmd(["cp", "-cR", str(src), str(dst)], check=False)
        if proc.returncode == 0:
            return
    shutil.copytree(src, dst, symlinks=True)


def push_run_branch(clone_dir: Path, branch: str) -> None:
    """Push HEAD to the same-named remote branch, whatever the user's `push.default`."""
    run_cmd(["git", "push", "-u", "origin", f"HEAD:refs/heads/{branch}"], cwd=clone_dir)


def _create_sandbox_clone(
    *,
    main_repo: Path,
    workspace: Path,
    clone_dir: Path,
    branch_name: str,
    base_branch: str,
    checkout_existing_remote_branch: str | None = None,
    install_frontend: bool = False,
) -> None:
    """Create a self-contained local git clone inside workspace/.agents/state/.

    Physical privacy guarantee: `git clone` copies git-tracked files ONLY —
    git-ignored personal data (`users/`, `*.db`, `.env`, `Makefile.local`) never
    exists in the clone.
    """
    run_cmd(["git", "fetch", "origin"], cwd=main_repo)

    if clone_dir.exists():
        shutil.rmtree(clone_dir)
    clone_dir.parent.mkdir(parents=True, exist_ok=True)

    run_cmd(
        ["git", "clone", "--no-local", str(main_repo), str(clone_dir)],
        cwd=main_repo,
    )

    origin_url = run_cmd(
        ["git", "remote", "get-url", "origin"], cwd=main_repo
    ).stdout.strip()
    run_cmd(["git", "remote", "set-url", "origin", origin_url], cwd=clone_dir)
    run_cmd(["git", "fetch", "origin"], cwd=clone_dir)

    if checkout_existing_remote_branch:
        run_cmd(
            [
                "git",
                "checkout",
                "-B",
                checkout_existing_remote_branch,
                f"origin/{checkout_existing_remote_branch}",
            ],
            cwd=clone_dir,
        )
    else:
        run_cmd(
            # --no-track: a run branch must never track its base, or a push could land there.
            ["git", "checkout", "--no-track", "-B", branch_name, f"origin/{base_branch}"],
            cwd=clone_dir,
        )

    # Copy self-contained .local subdirs (uv, python, cache, ocr, tesseract) physically
    # inside the clone so sandboxed `run_workflow` commands never escape the workspace.
    for sub in ("bin", "cache", "python", "ocr", "tesseract"):
        for source_root in (workspace, main_repo):
            src_sub = source_root / ".local" / sub
            if src_sub.exists():
                _cow_copy_tree(src_sub, clone_dir / ".local" / sub)
                break

    # Rewrite .local/ocr/tesseract wrapper to point to clone_dir's own .local/tesseract
    ocr_bin = clone_dir / ".local" / "ocr" / "tesseract"
    tess_root = clone_dir / ".local" / "tesseract"
    if ocr_bin.exists() and tess_root.exists():
        ocr_bin.write_text(
            "#!/bin/sh\n"
            f'export TESSDATA_PREFIX="{tess_root}/share/tessdata"\n'
            f'exec "{tess_root}/bin/tesseract" "$@"\n',
            encoding="utf-8",
        )
        ocr_bin.chmod(0o755)

    # Pre-warm Python environment inside the clone so `make check` runs 100% offline in Phase 2
    clone_uv = clone_dir / "uv"
    if clone_uv.exists() and (clone_dir / ".local" / "bin" / "uv").exists():
        res = run_cmd([str(clone_uv), "sync", "--locked", "--offline"], cwd=clone_dir, check=False)
        if res.returncode != 0:
            run_cmd([str(clone_uv), "sync", "--locked"], cwd=clone_dir, check=False)
    else:
        uv_bin = find_uv_executable(main_repo)
        if shutil.which(uv_bin) or Path(uv_bin).exists():
            res = run_cmd([uv_bin, "sync", "--locked", "--offline"], cwd=clone_dir, check=False)
            if res.returncode != 0:
                run_cmd([uv_bin, "sync", "--locked"], cwd=clone_dir, check=False)

    # Pre-warm frontend/node_modules so frontend checks run 100% offline in Phase 2
    frontend_dir = clone_dir / "frontend"
    if install_frontend and frontend_dir.exists() and shutil.which("npm"):
        for source_root in (workspace, main_repo):
            cached_nm = source_root / "frontend" / "node_modules"
            if cached_nm.exists():
                _cow_copy_tree(cached_nm, frontend_dir / "node_modules")
                break
        if not (frontend_dir / "node_modules").exists():
            run_cmd(["npm", "ci"], cwd=frontend_dir, timeout=300, check=False)


def _stage_runtime(run_dir: Path, config_path: Path) -> Path:
    """Copy factory helper, config, and references inside the run dir so sandboxed
    run_workflow processes work identically even when invoked from a separate git worktree.
    """
    runtime_dir = run_dir / "runtime"
    if runtime_dir.exists():
        shutil.rmtree(runtime_dir)
    (runtime_dir / "scripts").mkdir(parents=True, exist_ok=True)
    shutil.copy2(Path(__file__).resolve(), runtime_dir / "scripts" / "factory_ctl.py")
    capture_src = SKILL_DIR / "scripts" / "capture_media.mjs"
    if capture_src.exists():
        shutil.copy2(capture_src, runtime_dir / "scripts" / "capture_media.mjs")
    shutil.copy2(config_path, runtime_dir / "config.json")
    staged_config = load_config(config_path)
    stage_skills = resolve_all_stage_skills(staged_config, base_dir=config_path.resolve().parent)
    (runtime_dir / "stage_skills.json").write_text(
        json.dumps(stage_skills, indent=2), encoding="utf-8"
    )
    refs_src = SKILL_DIR / "references"
    if refs_src.exists():
        shutil.copytree(refs_src, runtime_dir / "references")
    return runtime_dir


def cmd_prepare_run(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(args.workspace).resolve()
    main_repo = resolve_main_repo(workspace)
    repo = config["repo"]
    issue = _fetch_issue_detail(repo, int(args.issue))
    branch = f"{config['branch_prefix']}{issue['number']}-{slugify(issue['title'])}"
    base_branch = args.base_branch or config["base_branch"]

    run_dir = resolve_state_dir(workspace) / "runs" / f"issue-{issue['number']}"
    clone_dir = run_dir / "repo"
    _create_sandbox_clone(
        main_repo=main_repo,
        workspace=workspace,
        clone_dir=clone_dir,
        branch_name=branch,
        base_branch=base_branch,
        install_frontend=(args.mode == "implement"),
    )
    runtime_dir = _stage_runtime(run_dir, Path(args.config).resolve())

    if not args.no_label_transition:
        add, remove = compute_label_delta("in_progress", config)
        _apply_label_transition(repo, issue["number"], add, remove)

    predicted_files = [f.strip() for f in (args.predicted_files or "").split(",") if f.strip()] or None
    needs_mini_plan, mini_plan_reason = should_run_mini_plan(
        issue, issue["track"], predicted_files=predicted_files
    )

    packet = {
        "mode": args.mode,
        "created_at": utc_now_iso(),
        "repo": repo,
        "base_branch": base_branch,
        "branch": branch,
        "parent_issue": args.parent_issue,
        "parent_pr_url": args.parent_pr_url,
        "run_dir": str(run_dir),
        "clone_dir": str(clone_dir),
        "runtime_dir": str(runtime_dir),
        "issue": issue,
        "track": issue["track"],
        "needs_mini_plan": needs_mini_plan,
        "mini_plan_reason": mini_plan_reason,
        "max_fix_cycles": config["max_fix_cycles"],
        "config_path": str(runtime_dir / "config.json"),
    }
    packet_path = run_dir / "work_packet.json"
    packet_path.write_text(json.dumps(packet, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "packet_path": str(packet_path),
        "run_dir": str(run_dir),
        "branch": branch,
        "base_branch": base_branch,
        "parent_issue": args.parent_issue,
        "track": issue["track"],
        "needs_mini_plan": needs_mini_plan,
        "mini_plan_reason": mini_plan_reason,
    }


def cmd_prepare_dag(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    """Fetch a batch of issues, parse explicit deps, and prepare a clean clone for DAG analysis."""
    workspace = Path(args.workspace).resolve()
    main_repo = resolve_main_repo(workspace)
    repo = config["repo"]

    if args.issues:
        issue_nums = [int(n) for n in args.issues]
    else:
        label_name = config["labels"][args.mode]["name"]
        queued = gh_json(
            [
                "issue",
                "list",
                "--repo",
                repo,
                "--state",
                "open",
                "--label",
                label_name,
                "--limit",
                str(args.limit or 20),
                "--json",
                "number",
            ]
        ) or []
        issue_nums = [int(item["number"]) for item in queued]

    if not issue_nums:
        return {"ok": True, "issue_count": 0, "message": "No issues to schedule."}

    issues = [_fetch_issue_detail(repo, n) for n in issue_nums]
    for issue in issues:
        issue["explicit_deps"] = parse_explicit_deps(issue.get("body") or "", issue.get("comments"))

    open_issues = gh_json(
        [
            "issue",
            "list",
            "--repo",
            repo,
            "--state",
            "open",
            "--limit",
            "200",
            "--json",
            "number",
        ]
    ) or []
    open_nums = sorted(int(i["number"]) for i in open_issues)

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_dir = resolve_state_dir(workspace) / "runs" / f"dag-{stamp}"
    clone_dir = run_dir / "repo"
    _create_sandbox_clone(
        main_repo=main_repo,
        workspace=workspace,
        clone_dir=clone_dir,
        branch_name=f"dag-{stamp}",
        base_branch=config["base_branch"],
        install_frontend=False,
    )
    runtime_dir = _stage_runtime(run_dir, Path(args.config).resolve())

    packet = {
        "mode": "dag",
        "created_at": utc_now_iso(),
        "repo": repo,
        "base_branch": config["base_branch"],
        "run_dir": str(run_dir),
        "clone_dir": str(clone_dir),
        "runtime_dir": str(runtime_dir),
        "issues": issues,
        "open_issue_numbers": open_nums,
    }
    packet_path = run_dir / "dag_packet.json"
    packet_path.write_text(json.dumps(packet, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "issue_count": len(issues),
        "packet_path": str(packet_path),
        "run_dir": str(run_dir),
    }


def cmd_build_dag(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    """Deterministically merge explicit + inferred edges into topological waves & Mermaid DAG."""
    packet = json.loads(Path(args.packet).read_text(encoding="utf-8"))
    inferred_edges: list[dict[str, Any]] = []
    if args.analysis:
        analysis = json.loads(Path(args.analysis).read_text(encoding="utf-8"))
        inferred_edges = analysis.get("edges", [])

    dag = build_execution_dag(
        packet["issues"],
        inferred_edges=inferred_edges,
        open_issue_numbers=set(packet.get("open_issue_numbers", [])),
    )
    if args.out:
        Path(args.out).write_text(json.dumps(dag, indent=2), encoding="utf-8")
    return dag


def cmd_prepare_respond(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(args.workspace).resolve()
    main_repo = resolve_main_repo(workspace)
    repo = config["repo"]
    pr_num = int(args.pr)
    details = _fetch_pr_threads_graphql(repo, pr_num)
    pr = details["pr"]
    feedback = filter_human_feedback(
        review_threads=details["review_threads"],
        issue_comments=details["issue_comments"],
        status_checks=details["status_checks"],
        marker=config["comment_marker"],
    )

    # Pull truncated failure logs for failed runs if available
    ci_logs: list[dict[str, str]] = []
    if feedback["failed_checks"]:
        runs = gh_json(
            [
                "run",
                "list",
                "--repo",
                repo,
                "--branch",
                pr["headRefName"],
                "--limit",
                "5",
                "--json",
                "databaseId,name,conclusion",
            ]
        ) or []
        for run in runs:
            if (run.get("conclusion") or "").lower() == "failure":
                log_proc = run_cmd(
                    ["gh", "run", "view", str(run["databaseId"]), "--repo", repo, "--log-failed"],
                    check=False,
                )
                ci_logs.append(
                    {
                        "run_id": str(run["databaseId"]),
                        "name": run.get("name", ""),
                        "log_tail": log_proc.stdout[-8000:],
                    }
                )

    run_dir = resolve_state_dir(workspace) / "runs" / f"pr-{pr_num}"
    clone_dir = run_dir / "repo"
    _create_sandbox_clone(
        main_repo=main_repo,
        workspace=workspace,
        clone_dir=clone_dir,
        branch_name=pr["headRefName"],
        base_branch=pr.get("baseRefName") or config["base_branch"],
        checkout_existing_remote_branch=pr["headRefName"],
        install_frontend=True,
    )
    runtime_dir = _stage_runtime(run_dir, Path(args.config).resolve())

    packet = {
        "mode": "respond",
        "created_at": utc_now_iso(),
        "repo": repo,
        "base_branch": pr.get("baseRefName") or config["base_branch"],
        "branch": pr["headRefName"],
        "run_dir": str(run_dir),
        "clone_dir": str(clone_dir),
        "runtime_dir": str(runtime_dir),
        "pr": {
            "number": pr["number"],
            "title": pr["title"],
            "url": pr["url"],
            "is_draft": pr["isDraft"],
            "body": pr.get("body") or "",
        },
        "feedback": feedback,
        "ci_logs": ci_logs,
        "max_fix_cycles": config["max_fix_cycles"],
        "config_path": str(runtime_dir / "config.json"),
    }
    packet_path = run_dir / "pr_packet.json"
    packet_path.write_text(json.dumps(packet, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "packet_path": str(packet_path),
        "run_dir": str(run_dir),
        "branch": pr["headRefName"],
        "needs_action": feedback["needs_action"],
    }


def cmd_prepare_audit(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(args.workspace).resolve()
    main_repo = resolve_main_repo(workspace)
    repo = config["repo"]
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_dir = resolve_state_dir(workspace) / "runs" / f"audit-{stamp}"
    clone_dir = run_dir / "repo"
    _create_sandbox_clone(
        main_repo=main_repo,
        workspace=workspace,
        clone_dir=clone_dir,
        branch_name=f"audit-{stamp}",
        base_branch=config["base_branch"],
    )
    runtime_dir = _stage_runtime(run_dir, Path(args.config).resolve())
    existing = gh_json(
        [
            "issue",
            "list",
            "--repo",
            repo,
            "--state",
            "open",
            "--limit",
            "100",
            "--json",
            "number,title,labels",
        ]
    ) or []
    packet = {
        "mode": "audit",
        "created_at": utc_now_iso(),
        "repo": repo,
        "focus": args.focus,
        "run_dir": str(run_dir),
        "clone_dir": str(clone_dir),
        "runtime_dir": str(runtime_dir),
        "existing_open_issues": existing,
    }
    packet_path = run_dir / "audit_packet.json"
    packet_path.write_text(json.dumps(packet, indent=2), encoding="utf-8")
    return {"ok": True, "packet_path": str(packet_path), "run_dir": str(run_dir)}


def cmd_fetch_open_prs(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    status = cmd_status(args, config)
    prs = status["factory_prs"]
    if args.needs_action:
        prs = [p for p in prs if p["needs_action"]]
    return {"ok": True, "prs": prs}


def cmd_transition_label(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    repo = config["repo"]
    if args.state:
        add, remove = compute_label_delta(args.state, config)
    else:
        add = args.add or []
        remove = args.remove or []
    _apply_label_transition(repo, int(args.issue), add, remove)
    return {"ok": True, "issue": int(args.issue), "added": add, "removed": remove}


def cmd_verify_diff(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    return check_diff_guardrails(
        Path(args.repo).resolve(),
        base_ref=args.base,
        browser_smoke_enabled=bool(config.get("browser_smoke_enabled", False)),
    )


def cmd_run_gates(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    repo_dir = Path(args.repo).resolve()
    diff_report = check_diff_guardrails(
        repo_dir,
        base_ref=args.base,
        browser_smoke_enabled=bool(config.get("browser_smoke_enabled", False)),
    )
    if not diff_report["ok"]:
        return {
            "ok": False,
            "verify_diff_ok": False,
            "make_check_ok": False,
            "web_check_ran": False,
            "web_check_ok": False,
            "diff_report": diff_report,
            "errors": [v["detail"] for v in diff_report["violations"]],
        }

    errors: list[str] = []
    check_proc = run_cmd(["make", "check"], cwd=repo_dir, timeout=900, check=False)
    make_check_ok = check_proc.returncode == 0
    if not make_check_ok:
        errors.append(
            "make check failed:\n" + (check_proc.stdout + "\n" + check_proc.stderr)[-6000:]
        )

    web_check_ran = bool(diff_report["touched"]["frontend"])
    web_check_ok = True
    if web_check_ran:
        frontend_dir = repo_dir / "frontend"
        if (frontend_dir / "node_modules").exists():
            # Run offline against pre-warmed node_modules (format, svelte-check, vitest, production build)
            web_cmd = ["sh", "-c", "npm run format:check && npm run check && npm test && npm run build"]
            web_cwd = frontend_dir
        else:
            web_cmd = ["make", "web-check", "web"]
            web_cwd = repo_dir
        web_proc = run_cmd(web_cmd, cwd=web_cwd, timeout=600, check=False)
        web_check_ok = web_proc.returncode == 0
        if not web_check_ok:
            errors.append(
                "make web-check/web failed:\n" + (web_proc.stdout + "\n" + web_proc.stderr)[-6000:]
            )

    return {
        "ok": make_check_ok and web_check_ok,
        "verify_diff_ok": True,
        "make_check_ok": make_check_ok,
        "web_check_ran": web_check_ran,
        "web_check_ok": web_check_ok,
        "needs_browser_smoke": diff_report["needs_browser_smoke"],
        "diff_report": diff_report,
        "errors": errors,
    }


def cmd_post_plan(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    repo = config["repo"]
    issue_num = int(args.issue)
    plan_text = Path(args.file).read_text(encoding="utf-8").strip()
    marker = config["comment_marker"]
    body = f"{marker}\n{plan_text}\n\n---\n_Approve this plan by adding the `{config['labels']['ready']['name']}` label._\n"
    run_cmd(["gh", "issue", "comment", str(issue_num), "--repo", repo, "--body", body])
    add, remove = compute_label_delta("plan_posted", config)
    _apply_label_transition(repo, issue_num, add, remove)
    return {"ok": True, "issue": issue_num, "labels_removed": remove}


def cmd_capture_media(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(args.workspace).resolve()
    main_repo = resolve_main_repo(workspace)
    if args.run_dir:
        run_dir = Path(args.run_dir).resolve()
        packet = json.loads((run_dir / "work_packet.json").read_text(encoding="utf-8"))
        result_path = run_dir / "result.json"
        result = json.loads(result_path.read_text(encoding="utf-8"))
        repo_dir = Path(packet["clone_dir"])
        issue_num = int(packet["issue"]["number"])
        media_plan = result.get("media_plan") or {}
        if not media_plan.get("route"):
            routes = result.get("browser_routes") or ["/app"]
            media_plan = {"route": str(routes[0]).split(" ")[0], "needs_video": False}
        out_dir = run_dir / "media"
        outcome = capture_and_upload_media(
            repo_dir=repo_dir,
            main_repo=main_repo,
            issue_num=issue_num,
            media_plan=media_plan,
            out_dir=out_dir,
            config=config,
            upload=not args.no_upload,
            prefix=args.prefix,
            port=args.port,
        )
        result["media"] = outcome["media"]
        result_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        return outcome

    repo_dir = Path(args.repo).resolve()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8")) if args.plan else {"route": "/app"}
    out_dir = Path(args.out_dir).resolve()
    return capture_and_upload_media(
        repo_dir=repo_dir,
        main_repo=main_repo,
        issue_num=int(args.issue),
        media_plan=plan,
        out_dir=out_dir,
        config=config,
        upload=not args.no_upload,
        prefix=args.prefix,
        port=args.port,
    )


AUTO_MERGE_METHODS = frozenset({"squash", "merge", "rebase"})
CHECK_PASS_CONCLUSIONS = frozenset({"SUCCESS", "NEUTRAL", "SKIPPED"})
CHECK_FAIL_CONCLUSIONS = frozenset(
    {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE", "STALE"}
)
PR_URL_NUM_RE = re.compile(r"/pull/(\d+)(?:/|$)")
FACTORY_BRANCH_ISSUE_RE = re.compile(r"issue-(\d+)")


def parse_pr_number(pr_url: str) -> int | None:
    match = PR_URL_NUM_RE.search(pr_url.strip())
    return int(match.group(1)) if match else None


def evaluate_pr_checks(rollup: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Summarize GitHub `statusCheckRollup` entries as (state, check_names).

    Returns one of:
    - ("failed", failed_names)   if any check failed or was cancelled
    - ("pending", pending_names) if any check is still queued/running
    - ("passed", passed_names)   if all checks completed cleanly and >=1 succeeded
    - ("none", [])               if no checks have registered yet (or all were skipped)
    """
    if not rollup:
        return "none", []

    failed: list[str] = []
    pending: list[str] = []
    succeeded: list[str] = []

    for entry in rollup:
        if "status" in entry:
            name = str(entry.get("name") or "check")
            status = str(entry.get("status") or "").upper()
            conclusion = str(entry.get("conclusion") or "").upper()
            if status != "COMPLETED":
                pending.append(name)
            elif conclusion == "SUCCESS":
                succeeded.append(name)
            elif conclusion in CHECK_PASS_CONCLUSIONS:
                continue
            else:
                failed.append(name)
        else:
            name = str(entry.get("context") or entry.get("name") or "status")
            state = str(entry.get("state") or "").upper()
            if state in {"PENDING", "EXPECTED", ""}:
                pending.append(name)
            elif state == "SUCCESS":
                succeeded.append(name)
            else:
                failed.append(name)

    if failed:
        return "failed", failed
    if pending:
        return "pending", pending
    if succeeded:
        return "passed", succeeded
    return "none", []


def _merge_flag(config: dict[str, Any]) -> str:
    method = str(config.get("auto_merge_method", "squash")).lower()
    if method not in AUTO_MERGE_METHODS:
        raise FactoryError(f"Unsupported auto_merge_method {method!r}; expected one of {sorted(AUTO_MERGE_METHODS)}")
    return f"--{method}"


def schedule_auto_merge(
    *,
    repo: str,
    pr_num: int,
    base_branch: str,
    status: str,
    workspace: Path,
    config_path: Path,
    config: dict[str, Any],
    issue_num: int | None = None,
    no_auto_merge: bool = False,
) -> dict[str, Any]:
    """Enable GitHub native auto-merge, or spawn a detached background CI watcher.

    Strictly refuses non-approved PRs or stacked PRs targeting non-base branches.
    """
    if no_auto_merge or not config.get("auto_merge", False):
        return {"enabled": False, "state": "disabled"}
    if status != "approved":
        return {"enabled": False, "state": "skipped", "reason": f"status is {status!r}"}
    target_base = str(config.get("base_branch", "main"))
    if base_branch != target_base:
        return {
            "enabled": False,
            "state": "skipped",
            "reason": f"stacked PR targets {base_branch!r}, not {target_base!r}",
        }

    state_dir = resolve_state_dir(workspace)
    state_dir.mkdir(parents=True, exist_ok=True)
    flag = _merge_flag(config)

    # Tier 1: GitHub native auto-merge (runs entirely on GitHub; zero local process).
    native = run_cmd(
        ["gh", "pr", "merge", str(pr_num), "--repo", repo, "--auto", flag, "--delete-branch"],
        cwd=state_dir,
        check=False,
    )
    if native.returncode == 0:
        return {"enabled": True, "mode": "github_auto", "state": "enabled", "pr": pr_num}

    # Tier 2: Detached background watcher that waits for CI checks to pass, then merges.
    logs_dir = state_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / f"auto-merge-pr-{pr_num}.log"
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--workspace",
        str(workspace),
        "--config",
        str(config_path),
        "auto-merge",
        "--pr",
        str(pr_num),
        "--wait",
    ]
    if issue_num is not None:
        cmd.extend(["--issue", str(issue_num)])
    with log_path.open("a", encoding="utf-8") as log_fh:
        log_fh.write(f"\n=== [{utc_now_iso()}] Starting background auto-merge watcher for PR #{pr_num} ===\n")
        proc = subprocess.Popen(
            cmd,
            cwd=str(state_dir),
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return {
        "enabled": True,
        "mode": "background_watcher",
        "state": "watching",
        "pr": pr_num,
        "pid": proc.pid,
        "log": str(log_path),
    }


def watch_and_merge_pr(
    *,
    repo: str,
    pr_num: int,
    state_dir: Path,
    config: dict[str, Any],
    wait: bool = False,
    issue_num: int | None = None,
) -> dict[str, Any]:
    """Check CI on `pr_num` (optionally polling until done) and merge only if all checks pass."""
    state_dir.mkdir(parents=True, exist_ok=True)
    flag = _merge_flag(config)
    target_base = str(config.get("base_branch", "main"))
    timeout_sec = int(config.get("auto_merge_timeout_sec", 1800))
    poll_sec = max(1, int(config.get("auto_merge_poll_sec", 15)))
    grace_sec = int(config.get("auto_merge_grace_sec", 120))
    started = time.monotonic()

    while True:
        pr = gh_json(
            [
                "pr",
                "view",
                str(pr_num),
                "--repo",
                repo,
                "--json",
                "state,isDraft,baseRefName,headRefOid,mergeable,statusCheckRollup",
            ],
            cwd=state_dir,
        )
        pr_state = str(pr.get("state") or "").upper()
        if pr_state != "OPEN":
            return {"ok": True, "state": "already_closed", "pr": pr_num, "pr_state": pr_state}
        if pr.get("isDraft"):
            return {"ok": False, "state": "draft", "pr": pr_num, "reason": "PR is a draft"}
        base_ref = str(pr.get("baseRefName") or "")
        if base_ref != target_base:
            return {
                "ok": False,
                "state": "wrong_base",
                "pr": pr_num,
                "reason": f"PR targets {base_ref!r}, expected {target_base!r}",
            }

        rollup = pr.get("statusCheckRollup") or []
        check_state, names = evaluate_pr_checks(rollup)

        if check_state == "failed":
            return {"ok": False, "state": "checks_failed", "pr": pr_num, "failed": names}

        if check_state == "passed":
            if str(pr.get("mergeable") or "").upper() == "CONFLICTING":
                return {"ok": False, "state": "conflicting", "pr": pr_num}
            proc = run_cmd(
                ["gh", "pr", "merge", str(pr_num), "--repo", repo, flag, "--delete-branch"],
                cwd=state_dir,
                check=False,
            )
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout).strip()
                return {"ok": False, "state": "merge_failed", "pr": pr_num, "error": detail}
            if issue_num is not None:
                needs_review = config["labels"]["needs_review"]["name"]
                try:
                    _apply_label_transition(repo, issue_num, [], [needs_review])
                except FactoryError:
                    pass  # merge already succeeded; label cleanup is best-effort
            return {
                "ok": True,
                "state": "merged",
                "pr": pr_num,
                "method": flag.lstrip("-"),
                "checks": names,
            }

        if not wait:
            return {"ok": False, "state": check_state, "pr": pr_num, "checks": names}

        elapsed = time.monotonic() - started
        if check_state == "none" and elapsed >= grace_sec:
            return {
                "ok": False,
                "state": "no_checks_appeared",
                "pr": pr_num,
                "reason": f"No CI checks registered after {int(elapsed)}s; refusing to merge unchecked PR",
            }
        if elapsed >= timeout_sec:
            return {"ok": False, "state": "timed_out", "pr": pr_num, "checks": names}
        time.sleep(poll_sec)


def cmd_auto_merge(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(args.workspace).resolve()
    config_path = Path(args.config).resolve()
    state_dir = resolve_state_dir(workspace)
    state_dir.mkdir(parents=True, exist_ok=True)
    repo = config["repo"]
    pr_num = int(args.pr)
    issue_num = int(args.issue) if getattr(args, "issue", None) is not None else None
    if getattr(args, "background", False):
        pr = gh_json(
            ["pr", "view", str(pr_num), "--repo", repo, "--json", "isDraft,baseRefName"],
            cwd=state_dir,
        )
        status = "blocked" if pr.get("isDraft") else "approved"
        outcome = schedule_auto_merge(
            repo=repo,
            pr_num=pr_num,
            base_branch=str(pr.get("baseRefName") or ""),
            status=status,
            workspace=workspace,
            config_path=config_path,
            config={**config, "auto_merge": True},
            issue_num=issue_num,
        )
        return {"ok": bool(outcome.get("enabled")), **outcome}
    return watch_and_merge_pr(
        repo=repo,
        pr_num=pr_num,
        state_dir=state_dir,
        config=config,
        wait=bool(getattr(args, "wait", False)),
        issue_num=issue_num,
    )


def cmd_publish_pr(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(args.workspace).resolve()
    main_repo = resolve_main_repo(workspace)
    run_dir = Path(args.run_dir).resolve()
    packet = json.loads((run_dir / "work_packet.json").read_text(encoding="utf-8"))
    result_path = run_dir / "result.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    clone_dir = Path(packet["clone_dir"])
    repo = config["repo"]
    branch = packet["branch"]
    issue = packet["issue"]
    status = result.get("status", "blocked")
    marker = config["comment_marker"]

    # Automatically capture & embed screenshot (+ interaction GIF when relevant) for frontend PRs
    if (
        config.get("pr_media_enabled", True)
        and status == "approved"
        and (result.get("gates") or {}).get("web_check_ran")
        and not result.get("media")
    ):
        media_plan = result.get("media_plan") or {}
        if not media_plan.get("route"):
            routes = result.get("browser_routes") or ["/app"]
            media_plan = {"route": str(routes[0]).split(" ")[0], "needs_video": False}
        extra_files: list[dict[str, Any]] = []
        before_png = run_dir / "repro" / "before.png"
        if before_png.exists():
            extra_files.append(
                {"kind": "before", "filename": "before.png", "path": str(before_png), "caption": "Before"}
            )
        try:
            outcome = capture_and_upload_media(
                repo_dir=clone_dir,
                main_repo=main_repo,
                issue_num=int(issue["number"]),
                media_plan=media_plan,
                out_dir=run_dir / "media",
                config=config,
                upload=True,
                extra_files=extra_files,
            )
            result["media"] = outcome["media"]
            result_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        except Exception as exc:
            # Never block PR creation on a non-fatal screenshot selector hiccup
            result["media_error"] = str(exc)
            result_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    push_run_branch(clone_dir, branch)

    pr_title = result.get("pr_title") or issue["title"]
    if packet.get("parent_issue"):
        result.setdefault("parent_issue", packet["parent_issue"])
    if packet.get("parent_pr_url"):
        result.setdefault("parent_pr_url", packet["parent_pr_url"])
    pr_body = format_pr_body(issue, result, marker)

    existing_prs = gh_json(
        [
            "pr",
            "list",
            "--repo",
            repo,
            "--head",
            branch,
            "--state",
            "open",
            "--json",
            "number,url,isDraft",
        ]
    ) or []

    if existing_prs:
        pr_num = int(existing_prs[0]["number"])
        pr_url = existing_prs[0]["url"]
        run_cmd(["gh", "pr", "edit", str(pr_num), "--repo", repo, "--title", pr_title, "--body", pr_body])
        if status == "approved" and existing_prs[0].get("isDraft"):
            run_cmd(["gh", "pr", "ready", str(pr_num), "--repo", repo])
    else:
        create_cmd = [
            "gh",
            "pr",
            "create",
            "--repo",
            repo,
            "--base",
            packet["base_branch"],
            "--head",
            branch,
            "--title",
            pr_title,
            "--body",
            pr_body,
        ]
        if status != "approved":
            create_cmd.append("--draft")
        pr_url = run_cmd(create_cmd, cwd=clone_dir).stdout.strip()
        pr_num = parse_pr_number(pr_url) or 0

    target_state = "needs_review" if status == "approved" else "blocked"
    add, remove = compute_label_delta(target_state, config)
    _apply_label_transition(repo, issue["number"], add, remove)

    if status != "approved":
        diags = "\n".join(f"- {d}" for d in (result.get("blocking_diagnostics") or ["See draft PR for details."]))
        diag_comment = (
            f"{marker}\n### Factory Blocked (Retry Budget Exhausted)\n\n"
            f"Draft PR opened for inspection: {pr_url}\n\n"
            f"**Remaining blocking findings:**\n{diags}\n"
        )
        run_cmd(["gh", "issue", "comment", str(issue["number"]), "--repo", repo, "--body", diag_comment])

    auto_merge: dict[str, Any] = {"enabled": False, "state": "skipped"}
    if pr_num:
        auto_merge = schedule_auto_merge(
            repo=repo,
            pr_num=pr_num,
            base_branch=str(packet.get("base_branch") or config["base_branch"]),
            status=status,
            workspace=workspace,
            config_path=Path(args.config).resolve(),
            config=config,
            issue_num=int(issue["number"]),
            no_auto_merge=bool(getattr(args, "no_auto_merge", False)),
        )

    return {
        "ok": True,
        "status": status,
        "pr": pr_num,
        "pr_url": pr_url,
        "label_state": target_state,
        "auto_merge": auto_merge,
    }


def cmd_publish_respond(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(args.workspace).resolve()
    run_dir = Path(args.run_dir).resolve()
    packet = json.loads((run_dir / "pr_packet.json").read_text(encoding="utf-8"))
    result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    clone_dir = Path(packet["clone_dir"])
    repo = config["repo"]
    pr_num = int(packet["pr"]["number"])
    branch = packet["branch"]
    marker = config["comment_marker"]
    status = result.get("status", "blocked")

    push_run_branch(clone_dir, branch)

    replies = result.get("thread_replies") or []
    summary = result.get("summary") or "Addressed PR feedback and CI checks."
    lines = [marker, "### Factory Response Update", "", summary, ""]
    if replies:
        lines.append("**Addressed items:**")
        for item in replies:
            lines.append(f"- {item}")
    if status != "approved":
        lines.append("")
        lines.append("**Status:** Blocked after retry budget; human guidance needed.")
        for d in result.get("blocking_diagnostics") or []:
            lines.append(f"- {d}")

    run_cmd(["gh", "pr", "comment", str(pr_num), "--repo", repo, "--body", "\n".join(lines) + "\n"])

    match = FACTORY_BRANCH_ISSUE_RE.search(branch)
    issue_num = int(match.group(1)) if match else None
    auto_merge = schedule_auto_merge(
        repo=repo,
        pr_num=pr_num,
        base_branch=str(packet["pr"].get("baseRefName") or config["base_branch"]),
        status=status,
        workspace=workspace,
        config_path=Path(args.config).resolve(),
        config=config,
        issue_num=issue_num,
        no_auto_merge=bool(getattr(args, "no_auto_merge", False)),
    )
    return {"ok": True, "pr": pr_num, "status": status, "auto_merge": auto_merge}


def cmd_prepare_wave(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    """Prepare multiple issues in one clean command (no shell && chains).

    Each item is either `<issue>` (off main) or `<issue>:<parent_issue>:<parent_branch>:<parent_pr_num>`.
    """
    results: list[dict[str, Any]] = []
    repo = config["repo"]
    for spec in args.specs:
        parts = spec.split(":")
        issue_num = int(parts[0])
        parent_issue = int(parts[1]) if len(parts) > 1 and parts[1] else None
        base_branch = parts[2] if len(parts) > 2 and parts[2] else None
        parent_pr_url = f"https://github.com/{repo}/pull/{parts[3]}" if len(parts) > 3 and parts[3] else None
        sub_args = argparse.Namespace(
            workspace=args.workspace,
            config=args.config,
            issue=issue_num,
            mode=args.mode,
            base_branch=base_branch,
            parent_issue=parent_issue,
            parent_pr_url=parent_pr_url,
            predicted_files=None,
            no_label_transition=args.no_label_transition,
        )
        results.append(cmd_prepare_run(sub_args, config))
    return {"ok": True, "prepared": results, "packet_paths": [r["packet_path"] for r in results]}


def cmd_publish_wave(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    """Publish PRs and clean up clones for a whole wave in one clean command."""
    workspace = Path(args.workspace).resolve()
    state_dir = resolve_state_dir(workspace)
    published: list[dict[str, Any]] = []
    for issue_num in args.issues:
        run_dir = state_dir / "runs" / f"issue-{issue_num}"
        pub_args = argparse.Namespace(
            workspace=args.workspace,
            config=args.config,
            run_dir=str(run_dir),
            no_auto_merge=bool(getattr(args, "no_auto_merge", False)),
        )
        pub = cmd_publish_pr(pub_args, config)
        cl_args = argparse.Namespace(workspace=args.workspace, config=args.config, issue=issue_num, run_dir=None)
        cl = cmd_cleanup_run(cl_args, config)
        published.append({"issue": issue_num, **pub, "archived": cl.get("archived")})
    return {"ok": True, "published": published}


def cmd_cleanup_run(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(args.workspace).resolve()
    state_dir = resolve_state_dir(workspace)
    run_dir = Path(args.run_dir).resolve() if args.run_dir else state_dir / "runs" / f"issue-{args.issue}"
    history_dir = state_dir / "history"
    history_dir.mkdir(parents=True, exist_ok=True)

    archived: str | None = None
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    result_file = run_dir / "result.json"
    if result_file.exists():
        archive_path = history_dir / f"{run_dir.name}-{stamp}.json"
        shutil.copy2(result_file, archive_path)
        archived = str(archive_path)

    if run_dir.exists():
        shutil.rmtree(run_dir)
    return {"ok": True, "removed": str(run_dir), "archived": archived}


_SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_PORT_NOTE_PREFIX = "**Antigravity port.**"


def _strip_skill_preamble(raw: str) -> str:
    text = raw.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if text.startswith("---\n"):
        lines = text.splitlines()
        end_idx = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), -1)
        if end_idx != -1:
            lines = lines[end_idx + 1 :]
    else:
        lines = text.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and lines[0].startswith(_PORT_NOTE_PREFIX):
        lines.pop(0)
        while lines and not lines[0].strip():
            lines.pop(0)
    return "\n".join(lines).strip()


def load_stage_skills(
    config: dict[str, Any],
    stage: str,
    *,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    stages = config.get("stages") or {}
    stage_cfg = stages.get(stage) or {}
    raw_skills = stage_cfg.get("skills") or []
    raw_sources = config.get("skill_sources") or []

    requested: list[str] = []
    seen: set[str] = set()
    for item in raw_skills:
        name = str(item).strip()
        if name and name not in seen:
            seen.add(name)
            requested.append(name)

    sources: list[Path] = []
    for src in raw_sources:
        raw_path = str(src).strip()
        if not raw_path:
            continue
        p = Path(raw_path).expanduser()
        if not p.is_absolute() and base_dir is not None:
            p = (base_dir / p).resolve()
        sources.append(p)

    loaded: list[str] = []
    missing: list[str] = []
    sections: list[str] = []

    for name in requested:
        if not _SKILL_NAME_RE.match(name):
            missing.append(name)
            continue
        found_path: Path | None = None
        for root in sources:
            candidate = root / name / "SKILL.md"
            if candidate.is_file():
                found_path = candidate
                break
        if found_path is None:
            missing.append(name)
            continue
        try:
            raw_text = found_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            missing.append(name)
            continue
        body = _strip_skill_preamble(raw_text)
        if body:
            loaded.append(name)
            sections.append(body)
        else:
            missing.append(name)

    prompt_block = ""
    if sections:
        joined = "\n\n---\n\n".join(sections)
        prompt_block = (
            "Additional engineering discipline (loaded from installed skills — apply the "
            "substance alongside Scrooge's hard rules while keeping this stage's required "
            "output schema, clone boundary, and read-only rules; read-only stages must "
            "never write, edit, or commit files):\n\n"
            f"{joined}"
        )

    return {
        "ok": True,
        "stage": stage,
        "loaded": loaded,
        "missing": missing,
        "prompt_block": prompt_block,
    }


def resolve_all_stage_skills(
    config: dict[str, Any],
    *,
    base_dir: Path | None = None,
) -> dict[str, str]:
    resolved: dict[str, str] = {}
    for stage_name in (config.get("stages") or {}):
        block = load_stage_skills(config, stage_name, base_dir=base_dir)["prompt_block"]
        if block:
            resolved[stage_name] = block
    return resolved


def cmd_load_stage_skills(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    return load_stage_skills(config, args.stage, base_dir=Path(args.config).resolve().parent)


def cmd_run_external(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    prompt = Path(args.prompt_file).read_text(encoding="utf-8")
    return run_external_stage(args.adapter, prompt, Path(args.cwd).resolve(), config)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Scrooge Software Factory control helper")
    p.add_argument("--workspace", default=".", help="Active Scrooge workspace path")
    p.add_argument("--config", default=str(DEFAULT_CONFIG), help="Path to factory config.json")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init-labels", help="Create/update factory:* labels on GitHub")
    sub.add_parser("setup-media", help="Install git-ignored Playwright + Chromium for PR visual previews")
    sub.add_parser("preflight", help="Check local prerequisites and GitHub labels")
    sub.add_parser("status", help="Show factory issues and open PRs")

    q = sub.add_parser("fetch-queue", help="Fetch queued issues for plan or ready")
    q.add_argument("--mode", choices=["plan", "ready"], required=True)
    q.add_argument("--limit", type=int, default=0)

    fi = sub.add_parser("fetch-issue", help="Fetch a single issue with track detection")
    fi.add_argument("--issue", type=int, required=True)

    prun = sub.add_parser("prepare-run", help="Create sandbox clone & work_packet.json for an issue")
    prun.add_argument("--issue", type=int, required=True)
    prun.add_argument("--mode", choices=["plan", "implement"], default="implement")
    prun.add_argument("--base-branch", default=None, help="Base branch to fork from (defaults to config base_branch; use parent branch for stacked PRs)")
    prun.add_argument("--parent-issue", type=int, default=None, help="Prerequisite issue number when stacked")
    prun.add_argument("--parent-pr-url", default=None, help="Prerequisite PR URL when stacked")
    prun.add_argument("--predicted-files", default=None, help="Comma-separated predicted files from DAG analysis")
    prun.add_argument("--no-label-transition", action="store_true")

    pdag = sub.add_parser("prepare-dag", help="Prepare batch issues & clean clone for automatic DAG planning")
    pdag.add_argument("--mode", choices=["plan", "ready"], default="ready")
    pdag.add_argument("--issues", nargs="*", type=int, default=[])
    pdag.add_argument("--limit", type=int, default=20)

    bdag = sub.add_parser("build-dag", help="Validate and topologically sort issues into execution waves")
    bdag.add_argument("--packet", required=True)
    bdag.add_argument("--analysis", default=None)
    bdag.add_argument("--out", default=None)

    presp = sub.add_parser("prepare-respond", help="Prepare sandbox clone & pr_packet.json for PR feedback")
    presp.add_argument("--pr", type=int, required=True)

    paud = sub.add_parser("prepare-audit", help="Prepare clean clone & audit_packet.json")
    paud.add_argument("--focus", default="all")

    fprs = sub.add_parser("fetch-open-prs", help="List open factory PRs")
    fprs.add_argument("--needs-action", action="store_true")

    tl = sub.add_parser("transition-label", help="Transition factory labels on an issue")
    tl.add_argument("--issue", type=int, required=True)
    tl.add_argument("--state", choices=["plan", "ready", "in_progress", "needs_review", "blocked", "plan_posted"])
    tl.add_argument("--add", action="append")
    tl.add_argument("--remove", action="append")

    vd = sub.add_parser("verify-diff", help="Run deterministic diff guardrails in a clone")
    vd.add_argument("--repo", required=True)
    vd.add_argument("--base", default="origin/main")

    rg = sub.add_parser("run-gates", help="Run verify-diff, make check, and conditional make web-check")
    rg.add_argument("--repo", required=True)
    rg.add_argument("--base", default="origin/main")

    pp = sub.add_parser("post-plan", help="Post implementation plan comment on an issue")
    pp.add_argument("--issue", type=int, required=True)
    pp.add_argument("--file", required=True)

    pub = sub.add_parser("publish-pr", help="Push branch, open/update PR, transition labels, and schedule auto-merge")
    pub.add_argument("--run-dir", required=True)
    pub.add_argument("--no-auto-merge", action="store_true", help="Leave PR open for manual merge")

    cm = sub.add_parser("capture-media", help="Capture PR screenshot & interaction GIF via Playwright against make dev-db")
    cm.add_argument("--run-dir", default=None)
    cm.add_argument("--repo", default=None)
    cm.add_argument("--issue", type=int, default=0)
    cm.add_argument("--plan", default=None)
    cm.add_argument("--out-dir", default=".")
    cm.add_argument("--prefix", default="after")
    cm.add_argument("--port", type=int, default=None, help="Bind port (0 for OS-assigned ephemeral free port)")
    cm.add_argument("--no-upload", action="store_true")

    pubr = sub.add_parser("publish-respond", help="Push PR fix commits, post response comment, and schedule auto-merge")
    pubr.add_argument("--run-dir", required=True)
    pubr.add_argument("--no-auto-merge", action="store_true", help="Leave PR open for manual merge")

    am = sub.add_parser("auto-merge", help="Merge an approved PR once CI checks pass (optionally in background)")
    am.add_argument("--pr", type=int, required=True)
    am.add_argument("--issue", type=int, default=None, help="Linked issue number whose factory:needs-review label to clear on merge")
    am.add_argument("--wait", action="store_true", help="Poll CI checks until green, then squash-merge")
    am.add_argument("--background", action="store_true", help="Enable GitHub native auto-merge or spawn a detached background watcher")

    cl = sub.add_parser("cleanup-run", help="Archive run summary and remove temporary clone")
    cl.add_argument("--issue", type=int)
    cl.add_argument("--run-dir")

    pw = sub.add_parser("prepare-wave", help="Prepare a batch of issues in one unchained command")
    pw.add_argument("specs", nargs="+", help="<issue> or <issue>:<parent_issue>:<parent_branch>:<parent_pr_num>")
    pw.add_argument("--mode", choices=["plan", "implement"], default="implement")
    pw.add_argument("--no-label-transition", action="store_true")

    pubw = sub.add_parser("publish-wave", help="Publish PRs and clean up clones for a wave in one command")
    pubw.add_argument("issues", nargs="+", type=int)
    pubw.add_argument("--no-auto-merge", action="store_true", help="Leave wave PRs open for manual merge")

    lss = sub.add_parser("load-stage-skills", help="Resolve configured external skills for a stage")
    lss.add_argument("--stage", required=True)

    ext = sub.add_parser("run-external-stage", help="Run a stage through an external CLI adapter")
    ext.add_argument("--adapter", required=True)
    ext.add_argument("--prompt-file", required=True)
    ext.add_argument("--cwd", required=True)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(Path(args.config))

    handlers = {
        "init-labels": cmd_init_labels,
        "setup-media": cmd_setup_media,
        "preflight": cmd_preflight,
        "status": cmd_status,
        "fetch-queue": cmd_fetch_queue,
        "fetch-issue": lambda a, c: {"ok": True, "issue": _fetch_issue_detail(c["repo"], int(a.issue))},
        "prepare-run": cmd_prepare_run,
        "prepare-dag": cmd_prepare_dag,
        "build-dag": cmd_build_dag,
        "prepare-respond": cmd_prepare_respond,
        "prepare-audit": cmd_prepare_audit,
        "fetch-open-prs": cmd_fetch_open_prs,
        "transition-label": cmd_transition_label,
        "verify-diff": cmd_verify_diff,
        "run-gates": cmd_run_gates,
        "post-plan": cmd_post_plan,
        "publish-pr": cmd_publish_pr,
        "capture-media": cmd_capture_media,
        "publish-respond": cmd_publish_respond,
        "auto-merge": cmd_auto_merge,
        "prepare-wave": cmd_prepare_wave,
        "publish-wave": cmd_publish_wave,
        "cleanup-run": cmd_cleanup_run,
        "load-stage-skills": cmd_load_stage_skills,
        "run-external-stage": cmd_run_external,
    }
    try:
        result = handlers[args.command](args, config)
        print(json.dumps(result, indent=2))
        return 0 if result.get("ok", True) else 1
    except FactoryError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
