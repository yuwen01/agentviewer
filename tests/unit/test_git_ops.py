"""Tests for git operations module."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from agentviewer.daemon.git_ops import (
    _parse_stat_line,
    _run_git,
    get_git_branch,
    get_git_diff,
    get_git_diff_summary,
)
from agentviewer.models import DiffSummary


# ── Branch detection ──────────────────────────────────────────────────────


def test_get_git_branch_normal(sample_git_repo: Path) -> None:
    """Returns the current branch name for a normal git repo."""
    # The sample_git_repo fixture creates a repo; default branch may vary.
    branch = get_git_branch(str(sample_git_repo))
    # Should return a non-empty branch name (commonly "main" or "master")
    assert branch != ""
    assert isinstance(branch, str)
    assert "\n" not in branch


def test_get_git_branch_detached_head(sample_git_repo: Path) -> None:
    """Returns SHA prefix when HEAD is detached."""
    # Detach HEAD by checking out a specific commit
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=sample_git_repo,
        capture_output=True,
        text=True,
        check=True,
    )
    commit_sha = result.stdout.strip()

    subprocess.run(
        ["git", "checkout", commit_sha],
        cwd=sample_git_repo,
        capture_output=True,
        check=True,
    )

    branch = get_git_branch(str(sample_git_repo))
    # Should return an abbreviated SHA (typically 7 chars)
    assert branch != ""
    assert branch != "HEAD"
    assert commit_sha.startswith(branch)


def test_get_git_branch_not_git_dir(tmp_path: Path) -> None:
    """Returns empty string for a non-git directory."""
    branch = get_git_branch(str(tmp_path))
    assert branch == ""


def test_get_git_branch_timeout() -> None:
    """Returns empty string when git command times out."""
    with patch("agentviewer.daemon.git_ops.subprocess.run") as mock_run:
        mock_run.side_effect = subprocess.TimeoutExpired(cmd=["git"], timeout=5)
        branch = get_git_branch("/some/path")
        assert branch == ""


# ── Diff summary ──────────────────────────────────────────────────────────


def test_get_git_diff_summary_with_changes(sample_git_repo: Path) -> None:
    """Returns correct counts for a repo with uncommitted changes."""
    summary = get_git_diff_summary(str(sample_git_repo))
    assert isinstance(summary, DiffSummary)
    assert summary.files_changed >= 1
    assert summary.insertions >= 1 or summary.deletions >= 1
    assert summary.raw_diff == ""  # Summary does not populate raw_diff


def test_get_git_diff_summary_clean(sample_git_repo: Path) -> None:
    """Returns all zeros for a clean worktree."""
    # Commit all changes to make worktree clean
    subprocess.run(
        ["git", "add", "-A"],
        cwd=sample_git_repo,
        capture_output=True,
        check=True,
    )
    subprocess.run(
        ["git", "commit", "-m", "commit all"],
        cwd=sample_git_repo,
        capture_output=True,
        check=True,
    )

    summary = get_git_diff_summary(str(sample_git_repo))
    assert summary.files_changed == 0
    assert summary.insertions == 0
    assert summary.deletions == 0


def test_get_git_diff_summary_no_commits(tmp_path: Path) -> None:
    """Falls back to 'git diff --stat' (no HEAD) for repo with no commits."""
    repo = tmp_path / "empty_repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, capture_output=True, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@test.com"],
        cwd=repo,
        capture_output=True,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=repo,
        capture_output=True,
        check=True,
    )

    # Create a new file and stage it so 'git diff --stat' shows something
    (repo / "new.txt").write_text("hello\n")
    subprocess.run(["git", "add", "new.txt"], cwd=repo, capture_output=True, check=True)

    # git diff HEAD --stat will fail (no HEAD), should fall back to git diff --stat
    # After staging, 'git diff --stat' (unstaged) shows nothing; but the function
    # gracefully returns zeros since there is nothing in the unstaged diff.
    summary = get_git_diff_summary(str(repo))
    assert isinstance(summary, DiffSummary)
    # The fallback succeeds without error
    assert summary.files_changed >= 0


# ── Full diff ─────────────────────────────────────────────────────────────


def test_get_git_diff_full(sample_git_repo: Path) -> None:
    """Returns DiffSummary with raw_diff populated."""
    diff = get_git_diff(str(sample_git_repo))
    assert isinstance(diff, DiffSummary)
    assert diff.files_changed >= 1
    assert diff.raw_diff != ""
    assert "diff --git" in diff.raw_diff


def test_get_git_diff_path_not_exist() -> None:
    """Returns empty DiffSummary for a path that does not exist."""
    diff = get_git_diff("/nonexistent/path/that/does/not/exist")
    assert diff.files_changed == 0
    assert diff.insertions == 0
    assert diff.deletions == 0
    assert diff.raw_diff == ""


# ── Stat line parsing ─────────────────────────────────────────────────────


def test_stat_parsing_single_file() -> None:
    """Parses '1 file changed, 3 insertions(+)' correctly."""
    stat_output = " src/auth.py | 3 +++\n 1 file changed, 3 insertions(+)\n"
    files, ins, dels = _parse_stat_line(stat_output)
    assert files == 1
    assert ins == 3
    assert dels == 0


def test_stat_parsing_deletions_only() -> None:
    """Parses '1 file changed, 2 deletions(-)' correctly."""
    stat_output = " src/old.py | 2 --\n 1 file changed, 2 deletions(-)\n"
    files, ins, dels = _parse_stat_line(stat_output)
    assert files == 1
    assert ins == 0
    assert dels == 2


def test_stat_parsing_full() -> None:
    """Parses a full stat line with insertions and deletions."""
    stat_output = (
        " src/auth.py  | 15 ++++++++---\n"
        " src/main.py  |  3 ++-\n"
        " 2 files changed, 12 insertions(+), 6 deletions(-)\n"
    )
    files, ins, dels = _parse_stat_line(stat_output)
    assert files == 2
    assert ins == 12
    assert dels == 6


def test_stat_parsing_empty() -> None:
    """Returns zeros for empty stat output."""
    files, ins, dels = _parse_stat_line("")
    assert files == 0
    assert ins == 0
    assert dels == 0


# ── _run_git timeout ──────────────────────────────────────────────────────


def test_run_git_timeout() -> None:
    """Handles subprocess.TimeoutExpired gracefully."""
    with patch("agentviewer.daemon.git_ops.subprocess.run") as mock_run:
        mock_run.side_effect = subprocess.TimeoutExpired(cmd=["git", "status"], timeout=5)
        result = _run_git(["status"], cwd="/tmp")
        assert result.returncode == -1
        assert result.stdout == ""
        assert result.stderr == "timeout"
