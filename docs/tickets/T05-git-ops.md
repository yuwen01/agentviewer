# T05: Git Operations Module

## Summary
Implement git branch detection and diff operations for session worktrees.

## Scope
**Files to create**:
- `src/agentviewer/daemon/git_ops.py`
- `tests/unit/test_git_ops.py`

## Dependencies
- T01 (models — DiffSummary)

## Detailed Requirements

### Functions to implement

**`get_git_branch(worktree_path: str) -> str`**
- Run: `git -C {path} rev-parse --abbrev-ref HEAD`
- Return branch name string
- Handle: non-git dir -> "", subprocess timeout -> "", detached HEAD -> return SHA prefix

**`get_git_diff_summary(worktree_path: str) -> DiffSummary`**
- Run: `git -C {path} diff HEAD --stat`
- Parse the last summary line: `N files changed, N insertions(+), N deletions(-)`
- Return DiffSummary with files_changed, insertions, deletions (raw_diff empty)
- Handle: no commits -> use `git diff --stat` (no HEAD), clean worktree -> zeros

**`get_git_diff(worktree_path: str) -> DiffSummary`**
- Run both: `git -C {path} diff HEAD --stat` AND `git -C {path} diff HEAD`
- Return DiffSummary with all fields populated including raw_diff
- Handle same edge cases as summary

**`_run_git(args: list[str], cwd: str, timeout: int = 5) -> subprocess.CompletedProcess`**
- Internal helper: runs git commands with timeout
- Captures stdout and stderr
- Returns CompletedProcess, raises no exceptions (returns empty on failure)

### Stat line parsing
The `--stat` output looks like:
```
 src/auth.py  | 15 ++++++++---
 src/main.py  |  3 ++-
 2 files changed, 12 insertions(+), 6 deletions(-)
```
Parse the last line. Handle variations: "1 file changed" (singular), missing insertions or deletions clause.

### Tests (10+ required)
1. test_get_git_branch_normal — returns "main"
2. test_get_git_branch_detached_head — returns SHA
3. test_get_git_branch_not_git_dir — returns ""
4. test_get_git_branch_timeout — returns ""
5. test_get_git_diff_summary_with_changes — correct counts
6. test_get_git_diff_summary_clean — all zeros
7. test_get_git_diff_summary_no_commits — uses git diff without HEAD
8. test_get_git_diff_full — raw_diff populated
9. test_get_git_diff_path_not_exist — returns empty DiffSummary
10. test_stat_parsing_single_file — "1 file changed, 3 insertions(+)"
11. test_stat_parsing_deletions_only — "1 file changed, 2 deletions(-)"
12. test_run_git_timeout — subprocess.TimeoutExpired handled

## Acceptance Criteria
- All subprocess calls use timeout=5
- No unhandled exceptions for any git edge case
- `uv run pytest tests/unit/test_git_ops.py` passes all 10+ tests
