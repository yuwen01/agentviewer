# T03: Process Detection Module

## Summary
Implement process detection for running Claude Code instances by scanning /proc and parsing IDE lock files.

## Scope
**Files to create**:
- `src/agentviewer/daemon/discovery.py` (process detection portion only — discovery correlation is T04)
- `tests/unit/test_discovery.py` (process detection tests)

## Dependencies
- T01 (models)

## Detailed Requirements

### Data class
```python
@dataclass
class RunningProcess:
    pid: int
    cwd: str
    session_id_hint: str = ""  # From cmdline args if available
```

### Functions to implement

**`find_claude_processes(proc_dir: str = "/proc") -> list[RunningProcess]`**
- Scan `/proc/*/cmdline` for processes containing "claude-code/cli.js" or "@anthropic-ai/claude-code"
- For each match, read `/proc/{pid}/cwd` (symlink) for working directory
- Parse cmdline for `--session-id` or `-s` flags as session_id_hint
- `proc_dir` parameter allows mocking in tests
- Handle: PermissionError (skip), FileNotFoundError (process died mid-scan), ProcessLookupError

**`parse_ide_locks(claude_dir: Path) -> list[RunningProcess]`**
- Read all `{claude_dir}/ide/*.lock` files
- Each contains JSON: `{"pid": N, "workspaceFolders": ["/path/to/project"]}`
- Verify PID is alive: check `/proc/{pid}/stat` exists
- Return RunningProcess for each alive lock (cwd = first workspaceFolder)
- Handle: malformed JSON, stale locks (PID dead), missing ide/ directory

**`is_process_alive(pid: int) -> bool`**
- Check if `/proc/{pid}/stat` exists
- Handle FileNotFoundError -> False

### Tests (8+ required)
1. test_find_claude_processes_normal — mock /proc with claude process, verify detection
2. test_find_claude_processes_no_claude — mock /proc with unrelated processes only
3. test_find_claude_processes_permission_error — process with unreadable cmdline
4. test_find_claude_processes_disappearing — process dies mid-scan (FileNotFoundError)
5. test_parse_ide_locks_normal — valid lock file with alive PID
6. test_parse_ide_locks_stale — lock file with dead PID
7. test_parse_ide_locks_malformed — corrupt JSON in lock file
8. test_parse_ide_locks_no_directory — ide/ doesn't exist
9. test_is_process_alive_true — existing PID
10. test_is_process_alive_false — non-existing PID

## Acceptance Criteria
- All /proc access goes through `proc_dir` parameter (mockable)
- All Claude dir access goes through `claude_dir` parameter (mockable)
- No unhandled exceptions for any /proc edge case
- `uv run pytest tests/unit/test_discovery.py` passes all 8+ tests
