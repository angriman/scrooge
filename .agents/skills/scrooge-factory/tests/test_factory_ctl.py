"""Unit tests for factory_ctl.py (stdlib unittest, zero external dependencies)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import factory_ctl  # noqa: E402  # test imports sibling script directory


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        text=True,
        capture_output=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_temp_repo(root: Path) -> tuple[Path, Path]:
    """Create a bare origin + local clone with Scrooge-like baseline files."""
    origin = root / "origin.git"
    work = root / "work"
    _git(root, "init", "--bare", str(origin))
    _git(root, "clone", str(origin), str(work))
    _git(work, "config", "user.email", "test@example.com")
    _git(work, "config", "user.name", "Test Author")
    _git(work, "checkout", "-b", "main")

    (work / "pyproject.toml").write_text(
        "[tool.mypy]\nstrict = true\n\n[tool.coverage.report]\nfail_under = 90\n",
        encoding="utf-8",
    )
    (work / "Makefile").write_text(
        "strict-cover:\n\tuv run coverage report --fail-under=100\n",
        encoding="utf-8",
    )
    (work / "src" / "scrooge" / "storage" / "migrations").mkdir(parents=True)
    (work / "src" / "scrooge" / "storage" / "migrations" / "0001_init.sql").write_text(
        "CREATE TABLE t(id INTEGER);\n", encoding="utf-8"
    )
    (work / "tests" / "fixtures" / "sample").mkdir(parents=True)
    (work / ".gitignore").write_text("/users/\n.agents/\n", encoding="utf-8")
    _git(work, "add", ".")
    _git(work, "commit", "-m", "Initial baseline")
    _git(work, "push", "-u", "origin", "main")
    _git(work, "checkout", "-b", "factory/issue-42-test")
    return origin, work


class TestTrackDetection(unittest.TestCase):
    def test_detects_extractor(self) -> None:
        self.assertEqual(
            factory_ctl.detect_track("Add PostFinance bank statement extractor", "", []),
            "extractor",
        )

    def test_detects_ui(self) -> None:
        self.assertEqual(
            factory_ctl.detect_track("Fix mobile header overflow on /app/accounts", "", []),
            "ui",
        )

    def test_detects_bugfix(self) -> None:
        self.assertEqual(
            factory_ctl.detect_track("Fix leap-year date calculation", "", ["bug"]),
            "bugfix",
        )

    def test_defaults_to_feature(self) -> None:
        self.assertEqual(
            factory_ctl.detect_track("Add annual tax summary CLI command", "Details", ["enhancement"]),
            "feature",
        )

    def test_mini_plan_skips_small_focused_issues(self) -> None:
        small_issue = {"title": "Fix typo in label", "body": "Change Costs note wording."}
        run_it, _ = factory_ctl.should_run_mini_plan(small_issue, "ui", predicted_files=["frontend/src/lib/investments/Costs.svelte", "frontend/src/lib/i18n/en.ts"])
        self.assertFalse(run_it)

        run_no_files, _ = factory_ctl.should_run_mini_plan(small_issue, "bugfix")
        self.assertFalse(run_no_files)

    def test_mini_plan_runs_for_cross_stack_large_or_extractor(self) -> None:
        cross = {"title": "Add caching", "body": "Short"}
        run_cross, _ = factory_ctl.should_run_mini_plan(
            cross, "ui", predicted_files=["src/scrooge/web/api.py", "frontend/src/routes/+page.svelte"]
        )
        self.assertTrue(run_cross)

        run_ext, _ = factory_ctl.should_run_mini_plan(
            {"title": "Add bank", "body": "Short"}, "extractor", predicted_files=["src/scrooge/extractors/x.py"]
        )
        self.assertTrue(run_ext)

        run_large, _ = factory_ctl.should_run_mini_plan(
            {"title": "Details in a side panel", "body": "Short"}, "ui"
        )
        self.assertTrue(run_large)


class TestLabelTransitions(unittest.TestCase):
    def setUp(self) -> None:
        self.config = factory_ctl.load_config()

    def test_in_progress_removes_other_factory_labels(self) -> None:
        add, remove = factory_ctl.compute_label_delta("in_progress", self.config)
        self.assertEqual(add, ["factory:in-progress"])
        self.assertIn("factory:ready", remove)
        self.assertIn("factory:plan", remove)
        self.assertIn("factory:blocked", remove)
        self.assertNotIn("factory:in-progress", remove)

    def test_plan_posted_removes_plan_and_in_progress(self) -> None:
        add, remove = factory_ctl.compute_label_delta("plan_posted", self.config)
        self.assertEqual(add, [])
        self.assertEqual(remove, ["factory:plan", "factory:in-progress"])


class TestDiffGuardrails(unittest.TestCase):
    def test_clean_change_and_new_migration_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, work = _init_temp_repo(Path(tmp))
            (work / "src" / "scrooge" / "storage" / "migrations" / "0002_new.sql").write_text(
                "ALTER TABLE t ADD COLUMN x TEXT;\n", encoding="utf-8"
            )
            (work / "src" / "scrooge" / "helper.py").write_text(
                'def ok() -> str:\n    return "ok"  # noqa: S608  # static literal only\n',
                encoding="utf-8",
            )
            _git(work, "add", ".")
            _git(work, "commit", "-m", "Add new migration and helper")

            report = factory_ctl.check_diff_guardrails(work, base_ref="origin/main")
            self.assertTrue(report["ok"], report["violations"])
            self.assertTrue(report["touched"]["migrations"])
            self.assertTrue(report["touched"]["python"])
            self.assertFalse(report["needs_browser_smoke"])

    def test_blocks_editing_existing_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, work = _init_temp_repo(Path(tmp))
            (work / "src" / "scrooge" / "storage" / "migrations" / "0001_init.sql").write_text(
                "CREATE TABLE t(id INTEGER, extra TEXT);\n", encoding="utf-8"
            )
            _git(work, "add", ".")
            _git(work, "commit", "-m", "Edit old migration")

            report = factory_ctl.check_diff_guardrails(work, base_ref="origin/main")
            self.assertFalse(report["ok"])
            rules = {v["rule"] for v in report["violations"]}
            self.assertIn("append-only-migrations", rules)

    def test_blocks_real_statement_outside_fixtures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, work = _init_temp_repo(Path(tmp))
            (work / "bank.csv").write_text("date,amount\n2026-01-01,100\n", encoding="utf-8")
            _git(work, "add", "bank.csv")
            _git(work, "commit", "-m", "Accidentally add csv")

            report = factory_ctl.check_diff_guardrails(work, base_ref="origin/main")
            self.assertFalse(report["ok"])
            rules = {v["rule"] for v in report["violations"]}
            self.assertIn("no-real-statements", rules)

    def test_blocks_lowering_coverage_and_unexplained_noqa_and_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, work = _init_temp_repo(Path(tmp))
            (work / "pyproject.toml").write_text(
                "[tool.mypy]\nstrict = false\n\n[tool.coverage.report]\nfail_under = 80\n",
                encoding="utf-8",
            )
            (work / "tests" / "test_x.py").write_text(
                "import pytest\n@pytest.mark.skip\ndef test_a():\n    x = 1  # noqa: F841\n",
                encoding="utf-8",
            )
            _git(work, "add", ".")
            _git(work, "commit", "-m", "Weaken checks")

            report = factory_ctl.check_diff_guardrails(work, base_ref="origin/main")
            self.assertFalse(report["ok"])
            rules = {v["rule"] for v in report["violations"]}
            self.assertIn("no-lower-coverage", rules)
            self.assertIn("no-weaken-mypy", rules)
            self.assertIn("no-skip-tests", rules)
            self.assertIn("explain-noqa", rules)

    def test_detects_frontend_triggers_browser_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, work = _init_temp_repo(Path(tmp))
            (work / "frontend" / "src").mkdir(parents=True)
            (work / "frontend" / "src" / "Page.svelte").write_text("<p>Hi</p>\n", encoding="utf-8")
            _git(work, "add", ".")
            _git(work, "commit", "-m", "Update page")

            report = factory_ctl.check_diff_guardrails(
                work, base_ref="origin/main", browser_smoke_enabled=True
            )
            self.assertTrue(report["ok"])
            self.assertTrue(report["touched"]["frontend"])
            self.assertTrue(report["needs_browser_smoke"])

            disabled = factory_ctl.check_diff_guardrails(
                work, base_ref="origin/main", browser_smoke_enabled=False
            )
            self.assertFalse(disabled["needs_browser_smoke"])

    def test_backend_web_only_skips_browser_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, work = _init_temp_repo(Path(tmp))
            (work / "src" / "scrooge" / "web").mkdir(parents=True)
            (work / "src" / "scrooge" / "web" / "headers.py").write_text(
                'def cache_header() -> str:\n    return "max-age=60"\n', encoding="utf-8"
            )
            _git(work, "add", ".")
            _git(work, "commit", "-m", "Add cache header helper")

            report = factory_ctl.check_diff_guardrails(work, base_ref="origin/main")
            self.assertTrue(report["ok"])
            self.assertTrue(report["touched"]["web"])
            self.assertFalse(report["touched"]["frontend"])
            self.assertFalse(report["needs_browser_smoke"])

    def test_sandbox_clone_physically_excludes_users_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, work = _init_temp_repo(root)
            (work / "users" / "alice").mkdir(parents=True)
            (work / "users" / "alice" / "scrooge.db").write_text("SECRET", encoding="utf-8")

            clone_dir = work / ".agents" / "state" / "scrooge-factory" / "runs" / "issue-1" / "repo"
            with mock.patch.object(factory_ctl, "find_uv_executable", return_value="nonexistent-uv"):
                factory_ctl._create_sandbox_clone(
                    main_repo=work,
                    workspace=work,
                    clone_dir=clone_dir,
                    branch_name="factory/issue-1-demo",
                    base_branch="main",
                )
            self.assertTrue((clone_dir / "pyproject.toml").exists())
            self.assertFalse((clone_dir / "users").exists())

    def test_run_branch_is_pushed_to_its_own_name_never_to_main(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            origin, work = _init_temp_repo(root)
            clone_dir = work / ".agents" / "state" / "scrooge-factory" / "runs" / "issue-2" / "repo"
            branch = "factory/issue-2-demo"
            with mock.patch.object(factory_ctl, "find_uv_executable", return_value="nonexistent-uv"):
                factory_ctl._create_sandbox_clone(
                    main_repo=work,
                    workspace=work,
                    clone_dir=clone_dir,
                    branch_name=branch,
                    base_branch="main",
                )
            _git(clone_dir, "config", "push.default", "upstream")
            _git(clone_dir, "config", "user.email", "test@example.com")
            _git(clone_dir, "config", "user.name", "Test Author")
            main_before = _git(origin, "rev-parse", "main")
            (clone_dir / "change.txt").write_text("x\n", encoding="utf-8")
            _git(clone_dir, "add", "change.txt")
            _git(clone_dir, "commit", "-m", "Change")

            factory_ctl.push_run_branch(clone_dir, branch)

            self.assertEqual(_git(origin, "rev-parse", "main"), main_before)
            self.assertEqual(_git(origin, "rev-parse", branch), _git(clone_dir, "rev-parse", "HEAD"))

    def test_stage_runtime_copies_helper_and_references(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "issue-7"
            runtime = factory_ctl._stage_runtime(run_dir, factory_ctl.DEFAULT_CONFIG)
            self.assertTrue((runtime / "scripts" / "factory_ctl.py").exists())
            self.assertTrue((runtime / "scripts" / "capture_media.mjs").exists())
            self.assertTrue((runtime / "config.json").exists())
            self.assertTrue((runtime / "references" / "tracks.md").exists())
            self.assertTrue((runtime / "references" / "review-rubrics.md").exists())


class TestFeedbackAndFormatting(unittest.TestCase):
    def test_filter_human_feedback_ignores_factory_marker(self) -> None:
        marker = "<!-- scrooge-factory -->"
        result = factory_ctl.filter_human_feedback(
            review_threads=[
                {
                    "id": "t1",
                    "isResolved": False,
                    "path": "src/scrooge/query.py",
                    "line": 12,
                    "comments": {"nodes": [{"author": {"login": "human"}, "body": "Handle empty list", "url": "u1"}]},
                },
                {
                    "id": "t2",
                    "isResolved": True,
                    "path": "src/scrooge/query.py",
                    "line": 20,
                    "comments": {"nodes": [{"author": {"login": "human"}, "body": "Already done", "url": "u2"}]},
                },
                {
                    "id": "t3",
                    "isResolved": False,
                    "path": "src/scrooge/query.py",
                    "line": 30,
                    "comments": {
                        "nodes": [
                            {"author": {"login": "human"}, "body": "Fix", "url": "u3"},
                            {"author": {"login": "bot"}, "body": f"{marker}\nFixed!", "url": "u4"},
                        ]
                    },
                },
            ],
            issue_comments=[
                {"id": "c1", "author": {"login": "bot"}, "body": f"{marker}\nOld update", "createdAt": "t1"},
                {"id": "c2", "author": {"login": "human"}, "body": "Please also update README", "createdAt": "t2"},
            ],
            status_checks=[
                {"name": "lint and types", "conclusion": "SUCCESS", "detailsUrl": ""},
                {"name": "test (Python 3.11)", "conclusion": "FAILURE", "detailsUrl": "https://ci"},
            ],
            marker=marker,
        )
        self.assertTrue(result["needs_action"])
        self.assertEqual(len(result["unresolved_threads"]), 1)
        self.assertEqual(result["unresolved_threads"][0]["body"], "Handle empty list")
        self.assertEqual(len(result["new_comments"]), 1)
        self.assertEqual(len(result["failed_checks"]), 1)

    def test_format_pr_body_approved_vs_blocked(self) -> None:
        issue = {"number": 99, "title": "Add filter", "track": "feature"}
        approved = factory_ctl.format_pr_body(
            issue,
            {
                "status": "approved",
                "summary": "Added filter.",
                "gates": {"verify_diff_ok": True, "make_check_ok": True},
                "reviews": [{"reviewer": "spec", "verdict": "approve", "blocking_issues": []}],
            },
            "<!-- scrooge-factory -->",
        )
        self.assertIn("Closes #99", approved)
        self.assertIn("| `spec` | `approve` |", approved)

        blocked = factory_ctl.format_pr_body(
            issue,
            {
                "status": "blocked",
                "summary": "Partial work.",
                "gates": {"verify_diff_ok": True, "make_check_ok": False},
                "blocking_diagnostics": ["Coverage on storage/ is 98%"],
            },
            "<!-- scrooge-factory -->",
        )
        self.assertIn("Related to #99 (Draft", blocked)
        self.assertIn("Coverage on storage/ is 98%", blocked)

    def test_external_adapter_runs_and_parses_json(self) -> None:
        cfg = factory_ctl.load_config()
        fake = subprocess.CompletedProcess(
            args=["claude"], returncode=0, stdout=json.dumps({"verdict": "approve"}), stderr=""
        )
        with mock.patch.object(factory_ctl, "run_cmd", return_value=fake) as m_run:
            res = factory_ctl.run_external_stage("claude", "Review this", Path("."), cfg)
        self.assertTrue(res["ok"])
        self.assertEqual(res["output"], {"verdict": "approve"})
        self.assertEqual(m_run.call_args[0][0][:3], ["claude", "-p", "--output-format"])


class TestExecutionDag(unittest.TestCase):
    def test_parse_explicit_deps_handles_multiple_phrases(self) -> None:
        deps = factory_ctl.parse_explicit_deps(
            "Depends on #144, #145.\nAlso blocked by #150.",
            [{"body": "Note: requires #144 and #152"}],
        )
        self.assertEqual(deps, [144, 145, 150, 152])

    def test_waves_tree_and_transitive_reduction(self) -> None:
        issues = [
            {"number": 144, "title": "Side panel primitive", "body": "", "labels": []},
            {"number": 145, "title": "Overview uses side panel", "body": "Depends on #144", "labels": []},
            {"number": 146, "title": "Cashflow uses side panel", "body": "Depends on #144", "labels": []},
            {"number": 149, "title": "Transactions builds on Overview pattern", "body": "Depends on #144, #145", "labels": []},
            {"number": 153, "title": "Serve /app compressed", "body": "", "labels": []},
        ]
        dag = factory_ctl.build_execution_dag(issues)
        self.assertTrue(dag["ok"])
        # Wave 1: 144, 153 (independent, off main)
        # Wave 2: 145, 146 (stacked on 144, parallel!)
        # Wave 3: 149 (transitive reduction collapses 144->149, so stacks cleanly on 145!)
        wave_nums = [[entry["issue"] for entry in w] for w in dag["waves"]]
        self.assertEqual(wave_nums, [[144, 153], [145, 146], [149]])
        wave3_entry = dag["waves"][2][0]
        self.assertEqual(wave3_entry["parent_issue"], 145)
        self.assertEqual(wave3_entry["stack_mode"], "stacked")
        self.assertIn("flowchart LR", dag["mermaid"])

    def test_external_blocker_held_out_of_waves(self) -> None:
        issues = [
            {"number": 145, "title": "Child", "body": "Blocked by #144", "labels": []},
            {"number": 153, "title": "Independent", "body": "", "labels": []},
        ]
        dag = factory_ctl.build_execution_dag(issues, open_issue_numbers={144, 145, 153})
        self.assertEqual([[e["issue"] for e in w] for w in dag["waves"]], [[153]])
        self.assertEqual(len(dag["blocked_external"]), 1)
        self.assertEqual(dag["blocked_external"][0]["waiting_on"], [144])

    def test_soft_cycle_broken_while_hard_cycle_raises(self) -> None:
        issues = [
            {"number": 1, "title": "A", "body": "", "labels": []},
            {"number": 2, "title": "B", "body": "", "labels": []},
        ]
        dag = factory_ctl.build_execution_dag(
            issues,
            inferred_edges=[
                {"from": 1, "to": 2, "kind": "soft", "reason": "overlap"},
                {"from": 2, "to": 1, "kind": "soft", "reason": "overlap"},
            ],
        )
        self.assertTrue(dag["ok"])
        self.assertEqual(len(dag["warnings"]), 1)
        self.assertEqual([[e["issue"] for e in w] for w in dag["waves"]], [[1], [2]])

        with self.assertRaises(factory_ctl.FactoryError):
            factory_ctl.build_execution_dag(
                issues,
                inferred_edges=[
                    {"from": 1, "to": 2, "kind": "hard", "reason": "h1"},
                    {"from": 2, "to": 1, "kind": "hard", "reason": "h2"},
                ],
            )

    def test_true_diamond_join_deferred(self) -> None:
        issues = [
            {"number": 10, "title": "Branch A", "body": "", "labels": []},
            {"number": 20, "title": "Branch B", "body": "", "labels": []},
            {"number": 30, "title": "Join C", "body": "Depends on #10, #20", "labels": []},
        ]
        dag = factory_ctl.build_execution_dag(issues)
        self.assertEqual([[e["issue"] for e in w] for w in dag["waves"]], [[10, 20]])
        self.assertEqual(len(dag["deferred_multi_parent"]), 1)
        self.assertEqual(dag["deferred_multi_parent"][0]["issue"], 30)

    def test_format_pr_body_includes_stacked_parent_link(self) -> None:
        body = factory_ctl.format_pr_body(
            {"number": 145, "title": "Overview", "track": "ui"},
            {
                "status": "approved",
                "summary": "Stacked update.",
                "parent_issue": 144,
                "parent_pr_url": "https://github.com/angriman/scrooge/pull/160",
                "gates": {"verify_diff_ok": True, "make_check_ok": True},
            },
            "<!-- scrooge-factory -->",
        )
        self.assertIn("**Stacked on:** https://github.com/angriman/scrooge/pull/160 (issue #144)", body)


class TestPrMedia(unittest.TestCase):
    def test_format_pr_body_embeds_inline_screenshot_and_interaction_gif(self) -> None:
        body = factory_ctl.format_pr_body(
            {"number": 201, "title": "Add hover preview", "track": "ui"},
            {
                "status": "approved",
                "summary": "Added hover preview.",
                "gates": {"verify_diff_ok": True, "make_check_ok": True, "web_check_ran": True, "web_check_ok": True},
                "media": [
                    {
                        "kind": "screenshot",
                        "filename": "after.png",
                        "caption": "Updated card",
                        "url": "https://raw.githubusercontent.com/angriman/scrooge/pr-media/issue-201/after.png",
                    },
                    {
                        "kind": "video",
                        "filename": "interaction.gif",
                        "caption": "Hovering rows and toggling filter",
                        "url": "https://raw.githubusercontent.com/angriman/scrooge/pr-media/issue-201/interaction.gif",
                    },
                ],
            },
            "<!-- scrooge-factory -->",
        )
        self.assertIn("## Visual Preview", body)
        self.assertIn("![Updated card](https://raw.githubusercontent.com/angriman/scrooge/pr-media/issue-201/after.png)", body)
        self.assertIn("![Hovering rows and toggling filter](https://raw.githubusercontent.com/angriman/scrooge/pr-media/issue-201/interaction.gif)", body)

    def test_format_pr_body_renders_before_after_table_when_repro_exists(self) -> None:
        body = factory_ctl.format_pr_body(
            {"number": 202, "title": "Fix layout jump", "track": "ui"},
            {
                "status": "approved",
                "summary": "Fixed card jump.",
                "gates": {"verify_diff_ok": True, "make_check_ok": True, "web_check_ran": True, "web_check_ok": True},
                "media": [
                    {
                        "kind": "before",
                        "filename": "before.png",
                        "caption": "Before",
                        "url": "https://raw.githubusercontent.com/angriman/scrooge/pr-media/issue-202/before.png",
                    },
                    {
                        "kind": "screenshot",
                        "filename": "after.png",
                        "caption": "Steady card",
                        "url": "https://raw.githubusercontent.com/angriman/scrooge/pr-media/issue-202/after.png",
                    },
                    {
                        "kind": "video",
                        "filename": "interaction.gif",
                        "caption": "Switching filters",
                        "url": "https://raw.githubusercontent.com/angriman/scrooge/pr-media/issue-202/interaction.gif",
                    },
                ],
            },
            "<!-- scrooge-factory -->",
        )
        self.assertIn("| Before | After |", body)
        self.assertIn("before.png", body)
        self.assertIn("after.png", body)
        self.assertIn("interaction.gif", body)

    def test_prune_media_dirs_keeps_newest_issue_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for n in (10, 20, 30, 40):
                (root / f"issue-{n}").mkdir()
            removed = factory_ctl.prune_media_dirs(root, keep=2)
            self.assertEqual(removed, ["issue-20", "issue-10"])
            remaining = sorted(p.name for p in root.iterdir())
            self.assertEqual(remaining, ["issue-30", "issue-40"])

    def test_upload_pr_media_creates_orphan_branch_and_pushes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            origin, work = _init_temp_repo(root)
            sample_png = root / "after.png"
            sample_png.write_bytes(b"\x89PNG\r\n\x1a\nfake")
            cfg = factory_ctl.load_config()
            uploaded = factory_ctl.upload_pr_media(
                main_repo=work,
                issue_num=205,
                media_files=[{"kind": "screenshot", "filename": "after.png", "path": str(sample_png), "caption": "Overview"}],
                config=cfg,
            )
            self.assertEqual(len(uploaded), 1)
            self.assertTrue(uploaded[0]["url"].endswith("/pr-media/issue-205/after.png"))
            # Verify pr-media branch exists on origin and is separate from main
            heads = _git(origin, "branch", "--list")
            self.assertIn("pr-media", heads)
            files_on_media = _git(origin, "ls-tree", "-r", "--name-only", "pr-media")
            self.assertEqual(files_on_media, "issue-205/after.png")

    def test_setup_media_installs_playwright_into_state_tools_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, work = _init_temp_repo(root)
            calls: list[tuple[list[str], Path | None]] = []

            def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                cwd = kwargs.get("cwd")
                calls.append((cmd, cwd if isinstance(cwd, Path) else None))
                if isinstance(cwd, Path) and "install" in cmd and "playwright" in cmd:
                    (cwd / "node_modules" / "playwright").mkdir(parents=True, exist_ok=True)
                return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

            ns = factory_ctl.build_parser().parse_args(["--workspace", str(work), "setup-media"])
            with (
                mock.patch.object(factory_ctl, "resolve_main_repo", return_value=work),
                mock.patch.object(factory_ctl.shutil, "which", side_effect=lambda x: f"/usr/bin/{x}"),
                mock.patch.object(factory_ctl, "_find_ffmpeg", return_value="/usr/bin/ffmpeg"),
                mock.patch.object(factory_ctl, "run_cmd", side_effect=fake_run),
            ):
                res = factory_ctl.cmd_setup_media(ns, factory_ctl.load_config())

            self.assertTrue(res["ok"])
            self.assertTrue(res["playwright_installed"])
            self.assertEqual(res["ffmpeg"], "/usr/bin/ffmpeg")
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][0][-1], "playwright")
            self.assertEqual(calls[1][0][-2:], ["install", "chromium"])
            tools_dir = work / ".agents" / "state" / "scrooge-factory" / "tools"
            self.assertTrue((tools_dir / "package.json").exists())

    def test_guardrails_block_agents_state_but_allow_tracked_skill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, work = _init_temp_repo(Path(tmp))
            skill_readme = work / ".agents" / "skills" / "scrooge-factory" / "README.md"
            skill_readme.parent.mkdir(parents=True)
            skill_readme.write_text("# Factory\n", encoding="utf-8")
            _git(work, "add", "-f", str(skill_readme))
            _git(work, "commit", "-m", "Update skill docs")

            ok_report = factory_ctl.check_diff_guardrails(work, base_ref="origin/main")
            self.assertTrue(ok_report["ok"], ok_report["violations"])

            state_file = work / ".agents" / "state" / "scrooge-factory" / "run.json"
            state_file.parent.mkdir(parents=True)
            state_file.write_text("{}\n", encoding="utf-8")
            _git(work, "add", "-f", str(state_file))
            _git(work, "commit", "-m", "Accidentally add factory state")

            bad_report = factory_ctl.check_diff_guardrails(work, base_ref="origin/main")
            self.assertFalse(bad_report["ok"])
            rules = {v["rule"] for v in bad_report["violations"]}
            self.assertIn("forbidden-path", rules)


class TestAutoMerge(unittest.TestCase):
    def setUp(self) -> None:
        self.config = factory_ctl.load_config()

    def test_parse_pr_number(self) -> None:
        self.assertEqual(factory_ctl.parse_pr_number("https://github.com/angriman/scrooge/pull/426"), 426)
        self.assertEqual(factory_ctl.parse_pr_number("https://github.com/angriman/scrooge/pull/426/files"), 426)
        self.assertIsNone(factory_ctl.parse_pr_number("https://github.com/angriman/scrooge/issues/426"))

    def test_evaluate_pr_checks(self) -> None:
        self.assertEqual(factory_ctl.evaluate_pr_checks([]), ("none", []))
        self.assertEqual(
            factory_ctl.evaluate_pr_checks(
                [
                    {"name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS"},
                    {"name": "test", "status": "IN_PROGRESS", "conclusion": ""},
                ]
            ),
            ("pending", ["test"]),
        )
        self.assertEqual(
            factory_ctl.evaluate_pr_checks(
                [
                    {"name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS"},
                    {"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"},
                ]
            ),
            ("failed", ["test"]),
        )
        self.assertEqual(
            factory_ctl.evaluate_pr_checks(
                [
                    {"name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS"},
                    {"name": "container", "status": "COMPLETED", "conclusion": "SKIPPED"},
                    {"context": "external/status", "state": "SUCCESS"},
                ]
            ),
            ("passed", ["lint", "external/status"]),
        )
        self.assertEqual(
            factory_ctl.evaluate_pr_checks(
                [{"name": "container", "status": "COMPLETED", "conclusion": "SKIPPED"}]
            ),
            ("none", []),
        )

    def test_schedule_auto_merge_guards_and_native_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            cfg_path = factory_ctl.DEFAULT_CONFIG
            disabled = factory_ctl.schedule_auto_merge(
                repo="angriman/scrooge",
                pr_num=426,
                base_branch="main",
                status="approved",
                workspace=ws,
                config_path=cfg_path,
                config={**self.config, "auto_merge": False},
            )
            self.assertFalse(disabled["enabled"])

            draft = factory_ctl.schedule_auto_merge(
                repo="angriman/scrooge",
                pr_num=426,
                base_branch="main",
                status="blocked",
                workspace=ws,
                config_path=cfg_path,
                config=self.config,
            )
            self.assertFalse(draft["enabled"])
            self.assertEqual(draft["state"], "skipped")

            stacked = factory_ctl.schedule_auto_merge(
                repo="angriman/scrooge",
                pr_num=426,
                base_branch="factory/issue-10-parent",
                status="approved",
                workspace=ws,
                config_path=cfg_path,
                config=self.config,
            )
            self.assertFalse(stacked["enabled"])
            self.assertIn("stacked", stacked["reason"])

            ok_proc = subprocess.CompletedProcess(args=["gh"], returncode=0, stdout="", stderr="")
            with (
                mock.patch.object(factory_ctl, "resolve_state_dir", return_value=ws / "state"),
                mock.patch.object(factory_ctl, "run_cmd", return_value=ok_proc) as run_mock,
            ):
                native = factory_ctl.schedule_auto_merge(
                    repo="angriman/scrooge",
                    pr_num=426,
                    base_branch="main",
                    status="approved",
                    workspace=ws,
                    config_path=cfg_path,
                    config=self.config,
                )
            self.assertTrue(native["enabled"])
            self.assertEqual(native["mode"], "github_auto")
            self.assertIn("--auto", run_mock.call_args[0][0])

    def test_schedule_auto_merge_falls_back_to_background_watcher(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            fail_proc = subprocess.CompletedProcess(
                args=["gh"], returncode=1, stdout="", stderr="Auto merge is not allowed"
            )
            fake_popen = mock.MagicMock(pid=98765)
            with (
                mock.patch.object(factory_ctl, "resolve_state_dir", return_value=ws / "state"),
                mock.patch.object(factory_ctl, "run_cmd", return_value=fail_proc),
                mock.patch.object(factory_ctl.subprocess, "Popen", return_value=fake_popen) as popen_mock,
            ):
                res = factory_ctl.schedule_auto_merge(
                    repo="angriman/scrooge",
                    pr_num=429,
                    base_branch="main",
                    status="approved",
                    workspace=ws,
                    config_path=factory_ctl.DEFAULT_CONFIG,
                    config=self.config,
                    issue_num=42,
                )
            self.assertTrue(res["enabled"])
            self.assertEqual(res["mode"], "background_watcher")
            self.assertEqual(res["pid"], 98765)
            self.assertTrue(Path(res["log"]).exists())
            cmd = popen_mock.call_args[0][0]
            self.assertIn("auto-merge", cmd)
            self.assertIn("--wait", cmd)
            self.assertIn("--issue", cmd)
            self.assertTrue(popen_mock.call_args[1]["start_new_session"])

    def test_watch_and_merge_pr_polls_and_merges_on_green_ci(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            responses = [
                {
                    "state": "OPEN",
                    "isDraft": False,
                    "baseRefName": "main",
                    "headRefOid": "abc",
                    "mergeable": "MERGEABLE",
                    "statusCheckRollup": [],
                },
                {
                    "state": "OPEN",
                    "isDraft": False,
                    "baseRefName": "main",
                    "headRefOid": "abc",
                    "mergeable": "MERGEABLE",
                    "statusCheckRollup": [{"name": "check", "status": "IN_PROGRESS", "conclusion": ""}],
                },
                {
                    "state": "OPEN",
                    "isDraft": False,
                    "baseRefName": "main",
                    "headRefOid": "abc",
                    "mergeable": "MERGEABLE",
                    "statusCheckRollup": [{"name": "check", "status": "COMPLETED", "conclusion": "SUCCESS"}],
                },
            ]
            ok_merge = subprocess.CompletedProcess(args=["gh"], returncode=0, stdout="", stderr="")
            with (
                mock.patch.object(factory_ctl, "gh_json", side_effect=responses),
                mock.patch.object(factory_ctl, "run_cmd", return_value=ok_merge) as merge_mock,
                mock.patch.object(factory_ctl, "_apply_label_transition") as label_mock,
                mock.patch.object(factory_ctl.time, "sleep"),
            ):
                res = factory_ctl.watch_and_merge_pr(
                    repo="angriman/scrooge",
                    pr_num=429,
                    state_dir=state_dir,
                    config={**self.config, "auto_merge_poll_sec": 1},
                    wait=True,
                    issue_num=42,
                )
            self.assertTrue(res["ok"])
            self.assertEqual(res["state"], "merged")
            self.assertEqual(res["method"], "squash")
            merge_mock.assert_called_once()
            self.assertIn("--squash", merge_mock.call_args[0][0])
            self.assertIn("--delete-branch", merge_mock.call_args[0][0])
            label_mock.assert_called_once_with("angriman/scrooge", 42, [], ["factory:needs-review"])

    def test_watch_and_merge_pr_refuses_failed_draft_and_unchecked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            failed_pr = {
                "state": "OPEN",
                "isDraft": False,
                "baseRefName": "main",
                "headRefOid": "abc",
                "mergeable": "MERGEABLE",
                "statusCheckRollup": [{"name": "check", "status": "COMPLETED", "conclusion": "FAILURE"}],
            }
            with (
                mock.patch.object(factory_ctl, "gh_json", return_value=failed_pr),
                mock.patch.object(factory_ctl, "run_cmd") as merge_mock,
            ):
                res = factory_ctl.watch_and_merge_pr(
                    repo="angriman/scrooge",
                    pr_num=429,
                    state_dir=state_dir,
                    config=self.config,
                    wait=True,
                )
            self.assertFalse(res["ok"])
            self.assertEqual(res["state"], "checks_failed")
            merge_mock.assert_not_called()

            draft_pr = {**failed_pr, "isDraft": True}
            with mock.patch.object(factory_ctl, "gh_json", return_value=draft_pr):
                res_draft = factory_ctl.watch_and_merge_pr(
                    repo="angriman/scrooge", pr_num=429, state_dir=state_dir, config=self.config, wait=True
                )
            self.assertEqual(res_draft["state"], "draft")

            unchecked_pr = {**failed_pr, "statusCheckRollup": []}
            with (
                mock.patch.object(factory_ctl, "gh_json", return_value=unchecked_pr),
                mock.patch.object(factory_ctl.time, "monotonic", side_effect=[0.0, 200.0]),
            ):
                res_none = factory_ctl.watch_and_merge_pr(
                    repo="angriman/scrooge",
                    pr_num=429,
                    state_dir=state_dir,
                    config={**self.config, "auto_merge_grace_sec": 120},
                    wait=True,
                )
            self.assertFalse(res_none["ok"])
            self.assertEqual(res_none["state"], "no_checks_appeared")

            merged_pr = {**failed_pr, "state": "MERGED"}
            with mock.patch.object(factory_ctl, "gh_json", return_value=merged_pr):
                res_done = factory_ctl.watch_and_merge_pr(
                    repo="angriman/scrooge", pr_num=429, state_dir=state_dir, config=self.config, wait=True
                )
            self.assertTrue(res_done["ok"])
            self.assertEqual(res_done["state"], "already_closed")

    def test_cmd_auto_merge_background_creates_state_dir_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            state_dir = ws / ".agents" / "state" / "scrooge-factory"
            ns = factory_ctl.build_parser().parse_args(
                ["--workspace", str(ws), "auto-merge", "--pr", "430", "--background"]
            )
            ok_proc = subprocess.CompletedProcess(args=["gh"], returncode=0, stdout="", stderr="")

            def check_cwd_exists(args: list[str], *, cwd: Path | None = None) -> dict[str, object]:
                assert cwd is not None and cwd.is_dir()
                return {"isDraft": False, "baseRefName": "main"}

            with (
                mock.patch.object(factory_ctl, "resolve_state_dir", return_value=state_dir),
                mock.patch.object(factory_ctl, "gh_json", side_effect=check_cwd_exists),
                mock.patch.object(factory_ctl, "run_cmd", return_value=ok_proc),
            ):
                res = factory_ctl.cmd_auto_merge(ns, self.config)
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "github_auto")


class TestUiSkillIntegration(unittest.TestCase):
    def test_config_and_references_wire_ui_reviewer_and_scrooge_ui(self) -> None:
        cfg = factory_ctl.load_config()
        self.assertIn("ui_reviewer", cfg["stages"])
        self.assertEqual(cfg["stages"]["ui_reviewer"]["engine"], "antigravity")
        self.assertEqual(cfg["stages"]["ui_reviewer"]["model"], "pro")

        skill_root = factory_ctl.SKILL_DIR
        rubrics = (skill_root / "references" / "review-rubrics.md").read_text(encoding="utf-8")
        tracks = (skill_root / "references" / "tracks.md").read_text(encoding="utf-8")
        self.assertIn("ui_reviewer", rubrics)
        self.assertIn(".agents/skills/scrooge-ui/SKILL.md", rubrics)
        self.assertIn(".agents/skills/scrooge-ui/references/checklist.md", rubrics)
        self.assertIn(".agents/skills/scrooge-ui/SKILL.md", tracks)

    def test_detect_track_and_mini_plan_cover_ui_design_issues(self) -> None:
        self.assertEqual(
            factory_ctl.detect_track("Settings → System: add backup panel", "", ["enhancement"]),
            "ui",
        )
        self.assertEqual(
            factory_ctl.detect_track("Polish Alpine contrast in navbar", "", []),
            "ui",
        )
        run_panel, _ = factory_ctl.should_run_mini_plan(
            {"title": "Add backup panel in Settings", "body": "Short body."},
            "ui",
        )
        self.assertTrue(run_panel)

    def test_pick_free_port_and_capture_media_port_flag(self) -> None:
        import socket

        ephemeral = factory_ctl._pick_free_port(0)
        self.assertGreater(ephemeral, 0)

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as held:
            held.bind(("127.0.0.1", 0))
            held.listen(1)
            busy_port = int(held.getsockname()[1])
            fallback = factory_ctl._pick_free_port(busy_port)
            self.assertGreater(fallback, 0)
            self.assertNotEqual(fallback, busy_port)

        ns = factory_ctl.build_parser().parse_args(
            ["capture-media", "--repo", ".", "--port", "0", "--no-upload"]
        )
        self.assertEqual(ns.port, 0)

    def test_format_pr_body_includes_ui_reviewer_row(self) -> None:
        body = factory_ctl.format_pr_body(
            {"number": 467, "title": "Settings → System", "track": "ui"},
            {
                "status": "approved",
                "summary": "Added Settings → System.",
                "gates": {
                    "verify_diff_ok": True,
                    "make_check_ok": True,
                    "web_check_ran": True,
                    "web_check_ok": True,
                },
                "reviews": [
                    {"reviewer": "spec", "verdict": "approve", "blocking_issues": []},
                    {"reviewer": "invariants", "verdict": "approve", "blocking_issues": []},
                    {"reviewer": "privacy", "verdict": "approve", "blocking_issues": []},
                    {
                        "reviewer": "ui",
                        "verdict": "approve",
                        "blocking_issues": [],
                        "non_blocking_notes": ["Verified Night, Alpine, and 390px mobile"],
                    },
                ],
            },
            "<!-- scrooge-factory -->",
        )
        self.assertIn("| `ui` | `approve` | Verified Night, Alpine, and 390px mobile |", body)


class TestStageSkills(unittest.TestCase):
    def test_strip_skill_preamble_handles_lf_crlf_empty_frontmatter_and_port_note(self) -> None:
        lf_doc = (
            "---\nname: sample\ndescription: x\n---\n\n"
            "**Antigravity port.** Load the adapter.\n\n# Heading\nBody line.\n"
        )
        self.assertEqual(factory_ctl._strip_skill_preamble(lf_doc), "# Heading\nBody line.")

        crlf_doc = "---\r\nname: sample\r\n---\r\n\r\n# Heading\r\nLine 2.\r\n"
        self.assertEqual(factory_ctl._strip_skill_preamble(crlf_doc), "# Heading\nLine 2.")

        empty_fm = "---\n---\n\n# Heading\nOnly body.\n"
        self.assertEqual(factory_ctl._strip_skill_preamble(empty_fm), "# Heading\nOnly body.")

        plain = "# Plain\nNo frontmatter."
        self.assertEqual(factory_ctl._strip_skill_preamble(plain), plain)

    def test_load_stage_skills_dedupes_rejects_traversal_and_handles_missing_or_null(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skills_dir = root / "skills"
            (skills_dir / "good-skill").mkdir(parents=True)
            (skills_dir / "good-skill" / "SKILL.md").write_text(
                "---\nname: good-skill\n---\n\n**Antigravity port.** note\n\n# Good\nRule 1.\n",
                encoding="utf-8",
            )
            (skills_dir / "bad-utf8").mkdir(parents=True)
            (skills_dir / "bad-utf8" / "SKILL.md").write_bytes(b"\xff\xfe\x00")

            cfg = {
                "skill_sources": ["./skills"],
                "stages": {
                    "impl": {
                        "skills": [
                            "good-skill",
                            "good-skill",
                            "../escape",
                            "missing-skill",
                            "bad-utf8",
                        ]
                    },
                    "nulls": {"skills": None},
                },
            }

            out = factory_ctl.load_stage_skills(cfg, "impl", base_dir=root)
            self.assertTrue(out["ok"])
            self.assertEqual(out["loaded"], ["good-skill"])
            self.assertEqual(out["missing"], ["../escape", "missing-skill", "bad-utf8"])
            self.assertIn("# Good\nRule 1.", out["prompt_block"])
            self.assertEqual(out["prompt_block"].count("# Good"), 1)
            self.assertIn("read-only stages must never write, edit, or commit files", out["prompt_block"])
            self.assertNotIn("**Antigravity port.**", out["prompt_block"])

            null_out = factory_ctl.load_stage_skills(cfg, "nulls", base_dir=root)
            self.assertEqual(null_out["loaded"], [])
            self.assertEqual(null_out["missing"], [])
            self.assertEqual(null_out["prompt_block"], "")

            null_sources = factory_ctl.load_stage_skills(
                {"skill_sources": None, "stages": {"impl": {"skills": ["good-skill"]}}},
                "impl",
                base_dir=root,
            )
            self.assertEqual(null_sources["loaded"], [])
            self.assertEqual(null_sources["missing"], ["good-skill"])

    def test_stage_runtime_writes_resolved_stage_skills_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skills_dir = root / "skills"
            (skills_dir / "alpha").mkdir(parents=True)
            (skills_dir / "alpha" / "SKILL.md").write_text(
                "---\nname: alpha\n---\n\n# Alpha\nKeep it small.\n",
                encoding="utf-8",
            )
            cfg_path = root / "config.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "repo": "angriman/scrooge",
                        "skill_sources": ["./skills"],
                        "stages": {
                            "planner": {"engine": "antigravity", "model": "pro", "skills": ["alpha"]},
                            "auditor": {"engine": "antigravity", "model": "pro"},
                        },
                    }
                ),
                encoding="utf-8",
            )
            run_dir = root / "run"
            runtime_dir = factory_ctl._stage_runtime(run_dir, cfg_path)
            staged_path = runtime_dir / "stage_skills.json"
            self.assertTrue(staged_path.is_file())
            staged = json.loads(staged_path.read_text(encoding="utf-8"))
            self.assertIn("planner", staged)
            self.assertNotIn("auditor", staged)
            self.assertIn("# Alpha\nKeep it small.", staged["planner"])

    def test_preflight_reports_stage_skills_without_failing_on_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skills_dir = root / "skills"
            (skills_dir / "present").mkdir(parents=True)
            (skills_dir / "present" / "SKILL.md").write_text("# Present\nBody.\n", encoding="utf-8")
            cfg_path = root / "config.json"
            cfg = {
                "repo": "angriman/scrooge",
                "labels": {"ready": {"name": "factory:ready"}},
                "skill_sources": ["./skills"],
                "stages": {
                    "planner": {"skills": ["present", "absent"]},
                },
            }
            cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
            ns = factory_ctl.build_parser().parse_args(
                ["--workspace", str(root), "--config", str(cfg_path), "preflight"]
            )
            with (
                mock.patch.object(factory_ctl, "resolve_main_repo", return_value=root),
                mock.patch.object(factory_ctl, "run_cmd", return_value=mock.Mock(returncode=0)),
                mock.patch.object(factory_ctl, "gh_json", return_value=[{"name": "factory:ready"}]),
                mock.patch.object(factory_ctl, "find_uv_executable", return_value="uv"),
                mock.patch.object(factory_ctl.shutil, "which", return_value="/usr/bin/uv"),
            ):
                res = factory_ctl.cmd_preflight(ns, cfg)
            self.assertTrue(res["ok"])
            self.assertEqual(res["stage_skills"], {"loaded": ["present"], "missing": ["absent"]})


if __name__ == "__main__":
    unittest.main()
