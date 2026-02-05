# T08: Dashboard Poller

## Summary
Implement the async daemon polling service that fetches session data from all workstations concurrently.

## Scope
**Files to create**:
- `src/agentviewer/dashboard/poller.py`
- `tests/unit/test_dashboard_poller.py`

## Dependencies
- T01 (models — WorkstationReport, SessionInfo)
- T07 (dashboard config — WorkstationConfig)

## Detailed Requirements

### poller.py

```python
class DaemonPoller:
    def __init__(self, config: DashboardConfig):
        self.config = config
        self.client = httpx.AsyncClient(timeout=5.0)
        self._latest: dict[str, WorkstationReport] = {}  # hostname -> latest report
        self._errors: dict[str, str] = {}                  # hostname -> error message

    async def poll_daemon(self, ws: WorkstationConfig) -> WorkstationReport | None:
        """Poll a single daemon. Returns None on error."""
        # GET http://{ws.address}:{ws.port}/sessions
        # Parse response as WorkstationReport
        # Enrich each session with windsurf_link
        # Handle: ConnectError, TimeoutException, invalid JSON

    async def poll_all(self) -> list[WorkstationReport]:
        """Poll all daemons concurrently."""
        # Use asyncio.gather with return_exceptions=True
        # Update self._latest and self._errors
        # Return list of successful reports

    def get_all_sessions(self) -> list[SessionInfo]:
        """Get all sessions from latest poll results, sorted."""
        # Flatten all sessions from self._latest
        # Sort: NEEDS_INPUT first, then ACTIVE, then IDLE
        # Within each group, sort by last_activity descending

    def get_errors(self) -> dict[str, str]:
        """Get workstations that failed to respond."""
        return dict(self._errors)

    async def close(self):
        await self.client.aclose()
```

### Windsurf link enrichment
For each session in a WorkstationReport:
```python
session.windsurf_link = f"windsurf://vscode-remote/ssh-remote+{ws.hostname}/{session.worktree_path}"
```

### Tests (10+ required)
1. test_poll_daemon_success — mock HTTP 200, verify WorkstationReport parsed
2. test_poll_daemon_timeout — mock timeout, returns None
3. test_poll_daemon_connection_error — mock connection refused, returns None
4. test_poll_daemon_invalid_json — mock non-JSON response, returns None
5. test_poll_daemon_enriches_windsurf_link — verify windsurf link format
6. test_poll_all_all_succeed — 3 daemons all respond
7. test_poll_all_partial_failure — 2 succeed, 1 fails, returns 2 reports
8. test_poll_all_all_fail — 0 reports returned, errors tracked
9. test_get_all_sessions_sorted — NEEDS_INPUT before ACTIVE before IDLE
10. test_get_all_sessions_empty — no data returns empty list
11. test_get_errors_tracked — failed daemon hostname in errors dict
12. test_poll_all_concurrent — verify asyncio.gather is used (not sequential)

Use `respx` to mock HTTP responses in tests.

## Acceptance Criteria
- Polling is concurrent (asyncio.gather), not sequential
- Partial failures don't prevent other results from showing
- Windsurf links are correctly formatted
- `uv run pytest tests/unit/test_dashboard_poller.py` passes all 10+ tests
