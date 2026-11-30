"""Build metadata resolution (`scrooge.build`)."""

from __future__ import annotations

import importlib.metadata
import shutil
import subprocess
from pathlib import Path

import pytest

from scrooge import build


def test_version_reads_pyproject_toml_and_normalizes_prefix(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.4.2"\n', encoding="utf-8")
    assert build.current(root=tmp_path, env={}).version == "0.4.2"

    (tmp_path / "pyproject.toml").write_text('[project]\nversion = " v1.2.3 "\n', encoding="utf-8")
    assert build.current(root=tmp_path, env={}).version == "1.2.3"


def test_version_falls_back_to_package_metadata_when_pyproject_missing_or_invalid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(importlib.metadata, "version", lambda _name: "0.9.1")
    assert build.current(root=tmp_path, env={}).version == "0.9.1"

    (tmp_path / "pyproject.toml").write_text("not valid = [toml", encoding="utf-8")
    assert build.current(root=tmp_path, env={}).version == "0.9.1"

    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "   "\n', encoding="utf-8")
    assert build.current(root=tmp_path, env={}).version == "0.9.1"

    (tmp_path / "pyproject.toml").write_text("[tool.other]\nfoo = 1\n", encoding="utf-8")
    assert build.current(root=tmp_path, env={}).version == "0.9.1"

    (tmp_path / "pyproject.toml").write_text("[project]\nversion = 123\n", encoding="utf-8")
    assert build.current(root=tmp_path, env={}).version == "0.9.1"


def test_version_returns_none_when_package_metadata_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(name: str) -> str:
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", missing)
    assert build.current(root=tmp_path, env={}).version is None
    assert build._clean_version(None) is None


def test_sha_reads_and_normalizes_env_var(tmp_path: Path) -> None:
    full_sha = "CCFA0C1D2E3F4A5B6C7D8E9F0A1B2C3D4E5F6A7B"
    assert build.current(root=tmp_path, env={"SCROOGE_GIT_SHA": full_sha}).sha == "ccfa0c1"
    assert build.current(root=tmp_path, env={"SCROOGE_GIT_SHA": "abc1234"}).sha == "abc1234"
    assert build.current(root=tmp_path, env={"SCROOGE_GIT_SHA": "not-a-sha"}).sha is None
    assert build.current(root=tmp_path, env={"SCROOGE_GIT_SHA": "abc"}).sha is None
    assert build._normalize_sha(None) is None


def test_sha_resolves_via_git_for_dir_and_worktree_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".git").write_text("gitdir: /some/worktree\n", encoding="utf-8")
    monkeypatch.setattr(shutil, "which", lambda _cmd: "/usr/bin/git")

    def fake_run(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        assert args == ["/usr/bin/git", "rev-parse", "--short=7", "HEAD"]
        return subprocess.CompletedProcess(args, 0, stdout="CCFA0C1\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert build.current(root=tmp_path, env={"SCROOGE_GIT_SHA": "  "}).sha == "ccfa0c1"


def test_sha_degrades_gracefully_when_git_unavailable_or_failing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Missing .git
    assert build.current(root=tmp_path, env={}).sha is None

    # .git exists, but git binary is absent from PATH
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(shutil, "which", lambda _cmd: None)
    assert build.current(root=tmp_path, env={}).sha is None

    # git exits non-zero
    monkeypatch.setattr(shutil, "which", lambda _cmd: "/usr/bin/git")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda args, **_kwargs: subprocess.CompletedProcess(args, 128, stdout="", stderr="err"),
    )
    assert build.current(root=tmp_path, env={}).sha is None

    # subprocess raises OSError
    def raise_oserror(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise OSError("cannot execute")

    monkeypatch.setattr(subprocess, "run", raise_oserror)
    assert build.current(root=tmp_path, env={}).sha is None

    # subprocess times out
    def raise_timeout(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(["git"], 2.0)

    monkeypatch.setattr(subprocess, "run", raise_timeout)
    assert build.current(root=tmp_path, env={}).sha is None


def test_build_date_validates_iso_day(tmp_path: Path) -> None:
    assert (
        build.current(root=tmp_path, env={"SCROOGE_BUILD_DATE": "2026-11-30"}).date == "2026-11-30"
    )
    assert (
        build.current(root=tmp_path, env={"SCROOGE_BUILD_DATE": " 2026-11-30 "}).date
        == "2026-11-30"
    )
    assert build.current(root=tmp_path, env={}).date is None
    assert build.current(root=tmp_path, env={"SCROOGE_BUILD_DATE": ""}).date is None
    assert build.current(root=tmp_path, env={"SCROOGE_BUILD_DATE": "20261130"}).date is None
    assert build.current(root=tmp_path, env={"SCROOGE_BUILD_DATE": "2026-02-30"}).date is None
    assert build.current(root=tmp_path, env={"SCROOGE_BUILD_DATE": "not-a-date"}).date is None


def test_current_resolves_repository_defaults() -> None:
    info = build.current(env={})
    assert info.version is not None
    assert info.date is None
    if info.sha is not None:
        assert len(info.sha) == 7
