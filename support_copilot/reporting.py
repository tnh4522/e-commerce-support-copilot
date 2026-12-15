"""Reproducible evaluation inputs and destinations shared by both CLIs."""

from __future__ import annotations

import argparse
import hashlib
import subprocess
from pathlib import Path

from .config import PROJECT_ROOT


def text_sha256(path: Path) -> str:
    """Hash UTF-8 text with LF newlines so Git's CRLF conversion is immaterial."""
    return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def git_metadata() -> dict[str, str | bool | None]:
    """A source archive without a Git checkout can still run offline."""
    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", *args], cwd=PROJECT_ROOT, stderr=subprocess.DEVNULL, text=True, timeout=5
        ).strip()

    commit = None
    dirty = None
    try:
        commit = git("rev-parse", "HEAD")
        dirty = bool(git("status", "--porcelain", "--", "support_copilot", "data"))
    except (OSError, subprocess.SubprocessError):
        pass
    return {"git_commit": commit, "source_or_data_dirty": dirty}


def report_destination(value: str) -> Path:
    """Never use a frozen reference as the destination of a new run."""
    path = Path(value)
    target = path.resolve()
    reports = PROJECT_ROOT / "reports"
    if target.is_relative_to(PROJECT_ROOT / "data" / "eval"):
        raise argparse.ArgumentTypeError("Evaluation inputs cannot be used as report destinations.")
    if target.is_relative_to(reports / "baselines") or target in {
        reports / "baseline-test.json",
        reports / "baseline-test-evaluation.json",
        reports / "human-review-template.csv",
    }:
        raise argparse.ArgumentTypeError(f"Frozen baseline file: {value}. Choose a new output path.")
    return path
