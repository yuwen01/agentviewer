# T04: Session Discovery + Correlation

## Summary
Implement the full session discovery pipeline that combines filesystem scanning, process detection, and correlation to produce a complete list of SessionInfo objects.

## Scope
**Files to modify**:
- `src/agentviewer/daemon/discovery.py` (add filesystem scan + correlation logic)
- `tests/unit/test_discovery.py` (add correlation tests)

## Dependencies
- T02 (jsonl_parser)
- T03 (process detection)

## Detailed Requirements

### Functions to implement

**`scan_session_files(claude_dir: Path) -> list[dict]`**
- List all directories in `{claude_dir}/projects/`
- For each directory, list all `*.jsonl` files (not in subdirectories)
- For each JSONL file:
  - session_id = filename without .jsonl
  - Call `parse_session_metadata()` for cwd, git_branch, slug
  - Call `determine_needs_input()` for needs_input flag
  - Get file modification time as last_activity
- Return list of dicts with all extracted info
- Handle: empty projects dir, projects with no JSONL files, JSONL parse failures

**`discover_sessions(claude_dir: Path, max_age_hours: int = 24, proc_dir: str = "/proc") -> list[SessionInfo]`**
- Call `scan_session_files()` for filesystem data
- Call `find_claude_processes()` and `parse_ide_locks()` for running processes
- Filter sessions to those with last_activity within max_age_hours
- For each session, determine status:
  - If a running process has matching cwd -> ACTIVE or NEEDS_INPUT (based on JSONL analysis)
  - If no matching process -> IDLE
- Return list of SessionInfo (without git diff — that's added by the API layer)

### Correlation logic
Match sessions to processes by comparing the session's `cwd` (from JSONL metadata) to the process's `cwd` (from /proc). Use `os.path.realpath()` on both to handle symlinks. A session matches a process if their resolved cwds are equal.

### Tests (10+ required)
1. test_scan_session_files_normal — 2 projects, 3 sessions
2. test_scan_session_files_empty — no projects directory
3. test_scan_session_files_no_jsonl — project dir with no JSONL files
4. test_scan_session_files_parse_error — JSONL file that fails to parse (should skip, not crash)
5. test_discover_sessions_active — session with matching running process, not needs-input
6. test_discover_sessions_needs_input — session with matching process, needs-input=True
7. test_discover_sessions_idle — session with no matching process
8. test_discover_sessions_max_age_filter — old session filtered out
9. test_discover_sessions_multiple_workstations — multiple sessions across different cwds
10. test_discover_sessions_symlink_resolution — cwd with symlinks still matches
11. test_discover_sessions_empty — no sessions found

## Acceptance Criteria
- `discover_sessions()` correctly correlates sessions with processes
- Old sessions are filtered out
- Parse failures in individual sessions don't crash the whole discovery
- `uv run pytest tests/unit/test_discovery.py` passes all tests (T03 + T04)
