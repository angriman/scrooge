"""Tests for the GitHub Actions PR review helper script."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "pr_review.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pr_review", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


PR_REVIEW = _load_script()


def _make_pr(
    number: int,
    *,
    base_ref: str = "main",
    head_ref: str = "",
    author: str = "Widar91",
    association: str = "COLLABORATOR",
    cross_repo: bool = False,
    draft: bool = False,
) -> object:
    return PR_REVIEW.PullRequest(
        number=number,
        title=f"PR #{number}",
        author=author,
        author_association=association,
        is_cross_repo=cross_repo,
        is_draft=draft,
        base_ref=base_ref,
        head_ref=head_ref or f"branch-{number}",
        head_oid=f"{number:040d}",
    )


def test_eligibility_rejects_forks_drafts_and_non_collaborators() -> None:
    assert PR_REVIEW.is_eligible_pr(_make_pr(1))
    assert not PR_REVIEW.is_eligible_pr(_make_pr(2, cross_repo=True))
    assert not PR_REVIEW.is_eligible_pr(_make_pr(3, draft=True))
    assert not PR_REVIEW.is_eligible_pr(_make_pr(4, association="NONE"))
    assert not PR_REVIEW.is_eligible_pr(_make_pr(5, author="other"), frozenset({"Widar91"}))
    assert PR_REVIEW.is_eligible_pr(_make_pr(6, author="Widar91"), frozenset({"Widar91"}))


def test_order_pr_stack_puts_base_before_children() -> None:
    top = _make_pr(177, base_ref="b174", head_ref="b177")
    mid = _make_pr(174, base_ref="b162", head_ref="b174")
    base = _make_pr(162, base_ref="main", head_ref="b162")
    other = _make_pr(165, base_ref="main", head_ref="b165")

    ordered = PR_REVIEW.order_pr_stack([top, other, mid, base])
    assert [p.number for p in ordered] == [162, 165, 174, 177]


def test_has_review_marker_matches_exact_sha() -> None:
    sha = "a" * 40
    other = "b" * 40
    texts = [f"LGTM\n\n{PR_REVIEW.marker_for(sha)}"]
    assert PR_REVIEW.has_review_marker(texts, sha)
    assert not PR_REVIEW.has_review_marker(texts, other)


def test_summarize_check_runs_states() -> None:
    assert PR_REVIEW.summarize_check_runs([]).state == "pending"
    pending_run = {"name": "check", "status": "in_progress"}
    assert PR_REVIEW.summarize_check_runs([pending_run]).state == "pending"

    failed = PR_REVIEW.summarize_check_runs(
        [
            {"name": "lint and types", "status": "completed", "conclusion": "success"},
            {
                "name": "test (Python 3.11)",
                "status": "completed",
                "conclusion": "failure",
                "html_url": "https://example.test/run/1",
            },
            {"name": "PR review", "status": "in_progress"},
        ]
    )
    assert failed.state == "failed"
    assert failed.failed_checks == [("test (Python 3.11)", "https://example.test/run/1")]

    passed = PR_REVIEW.summarize_check_runs(
        [
            {"name": "check", "status": "completed", "conclusion": "success"},
            {"name": "smoke", "status": "completed", "conclusion": "skipped"},
        ]
    )
    assert passed.state == "passed"


def test_select_model_adapts_to_pr_size_and_scope() -> None:
    small_docs = [{"path": "docs/notes.md", "additions": 400, "deletions": 20}]
    assert PR_REVIEW.select_model(small_docs)[0] == PR_REVIEW.SMALL_MODEL

    small_logic = [{"path": "src/scrooge/overview.py", "additions": 20, "deletions": 5}]
    assert PR_REVIEW.select_model(small_logic)[0] == PR_REVIEW.SMALL_MODEL

    critical_logic = [{"path": "src/scrooge/validation.py", "additions": 70, "deletions": 20}]
    assert PR_REVIEW.select_model(critical_logic)[0] == PR_REVIEW.LARGE_MODEL

    large_logic = [{"path": "frontend/src/routes/+page.svelte", "additions": 220, "deletions": 50}]
    assert PR_REVIEW.select_model(large_logic)[0] == PR_REVIEW.LARGE_MODEL


def test_list_open_prs_parses_rest_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = [
        {
            "number": 10,
            "title": "Same repo PR",
            "user": {"login": "Widar91"},
            "author_association": "COLLABORATOR",
            "draft": False,
            "base": {"ref": "main", "repo": {"full_name": "owner/repo"}},
            "head": {
                "ref": "feat/x",
                "sha": "1" * 40,
                "repo": {"full_name": "owner/repo"},
            },
        },
        {
            "number": 11,
            "title": "Fork PR",
            "user": {"login": "stranger"},
            "author_association": "NONE",
            "draft": True,
            "base": {"ref": "main", "repo": {"full_name": "owner/repo"}},
            "head": {
                "ref": "patch-1",
                "sha": "2" * 40,
                "repo": {"full_name": "stranger/repo"},
            },
        },
        {
            "number": 12,
            "title": "Deleted fork PR",
            "user": {"login": "gone"},
            "author_association": "CONTRIBUTOR",
            "draft": False,
            "base": {"ref": "main", "repo": {"full_name": "owner/repo"}},
            "head": {"ref": "old", "sha": "3" * 40, "repo": None},
        },
    ]

    seen_args: list[list[str]] = []

    def fake_gh_json_list(args: list[str]) -> list[dict[str, object]]:
        seen_args.append(args)
        return payload

    monkeypatch.setattr(PR_REVIEW, "_gh_json_list", fake_gh_json_list)
    prs = PR_REVIEW.list_open_prs("owner/repo")
    assert seen_args == [["api", "repos/owner/repo/pulls?state=open&per_page=100"]]
    assert [p.number for p in prs] == [10, 11, 12]
    assert prs[0].author == "Widar91"
    assert prs[0].author_association == "COLLABORATOR"
    assert not prs[0].is_cross_repo
    assert not prs[0].is_draft
    assert prs[1].is_cross_repo
    assert prs[1].is_draft
    assert prs[2].is_cross_repo


def test_can_auto_merge_enforces_confidence_base_and_critical_paths() -> None:
    pr = _make_pr(20, base_ref="main")
    safe_files = [{"path": "src/scrooge/overview.py", "additions": 10, "deletions": 2}]
    high_ok = {"outcome": "approve_ready", "confidence": "high", "comments": []}

    assert PR_REVIEW.can_auto_merge(pr, high_ok, safe_files)
    assert not PR_REVIEW.can_auto_merge(
        pr, {"outcome": "approve_ready", "confidence": "medium", "comments": []}, safe_files
    )
    assert not PR_REVIEW.can_auto_merge(
        pr, {"outcome": "small_fixes", "confidence": "high", "comments": []}, safe_files
    )
    assert not PR_REVIEW.can_auto_merge(
        pr,
        {"outcome": "approve_ready", "confidence": "high", "comments": [{"line": 1}]},
        safe_files,
    )
    assert not PR_REVIEW.can_auto_merge(_make_pr(21, base_ref="other-branch"), high_ok, safe_files)
    assert not PR_REVIEW.can_auto_merge(pr, high_ok, safe_files, dirty=["src/scrooge/overview.py"])

    for critical in (
        "src/scrooge/validation.py",
        "src/scrooge/storage/migrations/0017_stock_vesting.sql",
        "src/scrooge/extractors/ibkr.py",
        "src/scrooge/web/auth.py",
        ".github/workflows/ci.yml",
    ):
        assert not PR_REVIEW.can_auto_merge(pr, high_ok, [{"path": critical}])


def test_apply_review_outcome_auto_merges_and_handles_merge_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pr = _make_pr(30, base_ref="main")
    ctx = PR_REVIEW.ReviewContext(
        repo="owner/repo",
        workdir=tmp_path,
        pr=pr,
        model=PR_REVIEW.SMALL_MODEL,
        dry_run=False,
        files=[{"path": "src/scrooge/overview.py"}],
    )
    posted: list[object] = []
    monkeypatch.setattr(PR_REVIEW, "_changed_files", lambda _w: [])
    monkeypatch.setattr(PR_REVIEW, "post_review", lambda _r, _p, sub, **_kw: posted.append(sub))

    monkeypatch.setattr(PR_REVIEW, "merge_pr", lambda *_a, **_kw: True)
    status = PR_REVIEW._apply_review_outcome(
        ctx, {"outcome": "approve_ready", "confidence": "high", "body": "LGTM", "comments": []}
    )
    assert status == "auto_merged"
    assert len(posted) == 1

    monkeypatch.setattr(PR_REVIEW, "merge_pr", lambda *_a, **_kw: False)
    status_fallback = PR_REVIEW._apply_review_outcome(
        ctx, {"outcome": "approve_ready", "confidence": "high", "body": "LGTM", "comments": []}
    )
    assert status_fallback == "approve_ready"
