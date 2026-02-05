# T11: Integration Tests

## Summary
Write end-to-end integration tests for both the daemon and dashboard.

## Scope
**Files to create**:
- `tests/integration/test_daemon_integration.py`
- `tests/integration/test_dashboard_integration.py`

## Dependencies
- T06 (daemon app)
- T09 (dashboard app)

## Detailed Requirements

### test_daemon_integration.py

**test_daemon_discovers_sessions**:
1. Create a temp directory mimicking ~/.claude/projects/
2. Create a project directory with a realistic JSONL file (user message with cwd, then assistant text)
3. Override daemon config to point to temp dir
4. Start daemon app with httpx.AsyncClient
5. Hit GET /sessions
6. Verify: session appears with correct worktree_path, slug, status=IDLE (no process running)

**test_daemon_needs_input_detection**:
1. Create JSONL file where last message is assistant text
2. Hit GET /sessions
3. Verify: session has needs_input=False and status=IDLE (no process, so IDLE not NEEDS_INPUT)

**test_daemon_git_diff**:
1. Create a temp git repo: `git init`, commit a file, modify the file (don't commit)
2. Create a JSONL file with cwd pointing to the temp git repo
3. Hit GET /sessions
4. Verify: diff.files_changed > 0, diff.insertions > 0

**test_daemon_session_diff_endpoint**:
1. Same setup as above
2. Hit GET /sessions/{session_id}/diff
3. Verify: raw_diff is non-empty, contains the file name

**test_daemon_health**:
1. Hit GET /health
2. Verify: status=ok, hostname set

### test_dashboard_integration.py

**test_dashboard_with_mock_daemon**:
1. Start a mock HTTP server (or use respx) that returns a WorkstationReport
2. Configure dashboard to poll this mock daemon
3. Start dashboard app
4. Hit GET /api/sessions
5. Verify: HTML contains session card with correct hostname, worktree path, windsurf link

**test_dashboard_empty_state**:
1. Configure dashboard with no workstations (or all unreachable)
2. Hit GET /api/sessions
3. Verify: HTML shows "No active sessions" or error message

**test_dashboard_diff_expand**:
1. Mock daemon returns session + diff endpoint returns raw diff
2. Hit GET /api/sessions/{hostname}/{session_id}/diff
3. Verify: HTML contains syntax-highlighted diff

## Acceptance Criteria
- All tests can run without a real Claude Code installation
- All tests can run without network access (mocked HTTP)
- Git integration tests use real temp repos
- `uv run pytest tests/integration/` passes all 5+ tests
