"""Build metadata for the running app: version, short git commit SHA, and build date.

Resolved once when the web app starts so `/api/session` never spawns subprocesses per request,
and degrades cleanly when `.git` or `git` is absent (Docker images, source tarballs).
"""

from __future__ import annotations

import importlib.metadata
import os
import re
import shutil
import subprocess
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

_PACKAGE = "scrooge"
_SHORT_SHA = 7
_GIT_TIMEOUT = 2.0
_HEX_SHA = re.compile(r"^[0-9a-fA-F]{7,40}$")
_ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True, slots=True)
class Info:
    """Which build of Scrooge is running."""

    version: str | None = None
    sha: str | None = None
    date: str | None = None


def _clean_version(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if cleaned.startswith(("v", "V")):
        cleaned = cleaned[1:].strip()
    return cleaned or None


def _resolve_version(root: Path) -> str | None:
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            data = {}
        project = data.get("project")
        if isinstance(project, dict):
            raw = project.get("version")
            if isinstance(raw, str):
                cleaned = _clean_version(raw)
                if cleaned is not None:
                    return cleaned
    try:
        return _clean_version(importlib.metadata.version(_PACKAGE))
    except importlib.metadata.PackageNotFoundError:
        return None


def _normalize_sha(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not _HEX_SHA.fullmatch(cleaned):
        return None
    return cleaned[:_SHORT_SHA].lower()


def _resolve_sha(root: Path, env: Mapping[str, str]) -> str | None:
    from_env = env.get("SCROOGE_GIT_SHA")
    if from_env is not None and from_env.strip():
        return _normalize_sha(from_env)
    if not (root / ".git").exists():
        return None
    git = shutil.which("git")
    if git is None:
        return None
    try:
        done = subprocess.run(  # noqa: S603  # fixed git binary from shutil.which with constant args
            [git, "rev-parse", "--short=7", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=_GIT_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return _normalize_sha(done.stdout)


def _normalize_date(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not _ISO_DAY.fullmatch(cleaned):
        return None
    try:
        date.fromisoformat(cleaned)
    except ValueError:
        return None
    return cleaned


def current(
    *,
    root: Path = _ROOT,
    env: Mapping[str, str] | None = None,
) -> Info:
    """Resolve the current build's version, short git SHA, and build date."""
    source = os.environ if env is None else env
    return Info(
        version=_resolve_version(root),
        sha=_resolve_sha(root, source),
        date=_normalize_date(source.get("SCROOGE_BUILD_DATE")),
    )
