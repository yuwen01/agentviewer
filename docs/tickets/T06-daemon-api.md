# T06: Daemon FastAPI Application

## Summary
Implement the daemon's FastAPI app with health, sessions, and per-session diff endpoints.

## Scope
**Files to create**:
- `src/agentviewer/daemon/app.py`
- `src/agentviewer/daemon/config.py`
- `scripts/run_daemon.py`
- `tests/unit/test_daemon_api.py`

## Dependencies
- T04 (session discovery)
- T05 (git operations)

## Detailed Requirements

### config.py
```python
from pydantic_settings import BaseSettings

class DaemonConfig(BaseSettings):
    port: int = 7420
    claude_dir: str = "~/.claude"
    max_age_hours: int = 24
    hostname: str = ""  # Auto-detect if empty

    model_config = {"env_prefix": "AGENTVIEWER_"}
```
If using pydantic-settings, add it to pyproject.toml deps. Otherwise use a simple dataclass with os.environ.get().

Auto-detect hostname via `socket.gethostname()` if not set.

### app.py

**`GET /health`**
- Return `DaemonHealthResponse` with hostname, status="ok", session_count, version

**`GET /sessions`**
- Call `discover_sessions(claude_dir, max_age_hours)`
- For each session, call `get_git_diff_summary()` to populate diff (summary only, no raw_diff)
- Update `git_branch` from `get_git_branch()` (more current than JSONL metadata)
- Return `WorkstationReport`

**`GET /sessions/{session_id}/diff`**
- Find the session by ID from discovery
- Call `get_git_diff()` for full diff including raw_diff
- Return `DiffSummary`
- 404 if session not found

### scripts/run_daemon.py
```python
import uvicorn
from agentviewer.daemon.config import DaemonConfig

config = DaemonConfig()
uvicorn.run("agentviewer.daemon.app:app", host="0.0.0.0", port=config.port)
```

### Tests (8+ required)
1. test_health_endpoint — returns 200 with correct structure
2. test_sessions_endpoint_with_sessions — returns WorkstationReport with sessions
3. test_sessions_endpoint_empty — returns report with empty sessions list
4. test_session_diff_endpoint — returns full DiffSummary
5. test_session_diff_not_found — returns 404
6. test_sessions_includes_git_info — diff summary and branch populated
7. test_health_includes_session_count — count matches number of sessions
8. test_hostname_in_response — hostname matches config

Mock `discover_sessions` and `get_git_*` functions in all tests. Use `httpx.AsyncClient` with `app` as transport.

## Acceptance Criteria
- All 3 endpoints return correct JSON matching Pydantic models
- Errors in discovery don't crash the API (return empty results)
- `uv run pytest tests/unit/test_daemon_api.py` passes all 8+ tests
