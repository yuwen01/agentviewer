"""Git operations for session worktrees: branch detection, diff summary, full diff."""

from __future__ import annotations

import logging
import re
import subprocess

from agentviewer.models import DiffSummary

logger = logging.getLogger(__name__)


def _run_git(args: list[str], cwd: str, timeout: int = 5) -> subprocess.CompletedProcess:
    """Run a git command with timeout, capturing stdout and stderr.

    Returns CompletedProcess on success. On any failure (timeout, non-zero exit,
    missing path, etc.) returns a CompletedProcess with empty stdout/stderr and
    returncode=-1.
    """
    try:
        return subprocess.run(
            ["git"] + args,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        logger.warning("Git command timed out: git %s (cwd=%s)", " ".join(args), cwd)
        return subprocess.CompletedProcess(
            args=["git"] + args, returncode=-1, stdout="", stderr="timeout"
        )
    except Exception as exc:
        logger.warning("Git command failed: git %s (cwd=%s): %s", " ".join(args), cwd, exc)
        return subprocess.CompletedProcess(
            args=["git"] + args, returncode=-1, stdout="", stderr=str(exc)
        )


def _parse_stat_line(stat_output: str) -> tuple[int, int, int]:
    """Parse the summary line from git diff --stat output.

    The last line looks like:
        2 files changed, 12 insertions(+), 6 deletions(-)
    or variants like:
        1 file changed, 3 insertions(+)
        1 file changed, 2 deletions(-)

    Returns (files_changed, insertions, deletions).
    """
    lines = stat_output.strip().splitlines()
    if not lines:
        return 0, 0, 0

    # The summary line is always the last line
    summary = lines[-1].strip()

    files_changed = 0
    insertions = 0
    deletions = 0

    files_match = re.search(r"(\d+) files? changed", summary)
    if files_match:
        files_changed = int(files_match.group(1))

    ins_match = re.search(r"(\d+) insertions?\(\+\)", summary)
    if ins_match:
        insertions = int(ins_match.group(1))

    del_match = re.search(r"(\d+) deletions?\(-\)", summary)
    if del_match:
        deletions = int(del_match.group(1))

    return files_changed, insertions, deletions


def get_git_branch(worktree_path: str) -> str:
    """Get the current git branch for a worktree path.

    Returns:
        Branch name string. Empty string if not a git directory or on error.
        For detached HEAD, returns the abbreviated SHA.
    """
    result = _run_git(["-C", worktree_path, "rev-parse", "--abbrev-ref", "HEAD"], cwd=worktree_path)
    if result.returncode != 0:
        return ""

    branch = result.stdout.strip()

    # Detached HEAD returns "HEAD" from --abbrev-ref
    if branch == "HEAD":
        sha_result = _run_git(
            ["-C", worktree_path, "rev-parse", "--short", "HEAD"], cwd=worktree_path
        )
        if sha_result.returncode == 0:
            return sha_result.stdout.strip()
        return ""

    return branch


def get_git_diff_summary(worktree_path: str) -> DiffSummary:
    """Get a summary of uncommitted changes in the worktree.

    Returns DiffSummary with files_changed, insertions, deletions (raw_diff empty).
    """
    # Try diff HEAD --stat first
    result = _run_git(["-C", worktree_path, "diff", "HEAD", "--stat"], cwd=worktree_path)

    if result.returncode != 0:
        # Might be a repo with no commits; try without HEAD
        result = _run_git(["-C", worktree_path, "diff", "--stat"], cwd=worktree_path)
        if result.returncode != 0:
            return DiffSummary()

    files_changed, insertions, deletions = _parse_stat_line(result.stdout)
    return DiffSummary(
        files_changed=files_changed,
        insertions=insertions,
        deletions=deletions,
    )


def get_git_diff(worktree_path: str) -> DiffSummary:
    """Get full diff information including raw unified diff text.

    Returns DiffSummary with all fields populated including raw_diff.
    """
    # Try stat first
    stat_result = _run_git(["-C", worktree_path, "diff", "HEAD", "--stat"], cwd=worktree_path)
    diff_result = _run_git(["-C", worktree_path, "diff", "HEAD"], cwd=worktree_path)

    if stat_result.returncode != 0 or diff_result.returncode != 0:
        # Might be a repo with no commits; try without HEAD
        stat_result = _run_git(["-C", worktree_path, "diff", "--stat"], cwd=worktree_path)
        diff_result = _run_git(["-C", worktree_path, "diff"], cwd=worktree_path)
        if stat_result.returncode != 0 or diff_result.returncode != 0:
            return DiffSummary()

    files_changed, insertions, deletions = _parse_stat_line(stat_result.stdout)
    return DiffSummary(
        files_changed=files_changed,
        insertions=insertions,
        deletions=deletions,
        raw_diff=diff_result.stdout,
    )
