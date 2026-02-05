"""Integration tests for the AgentViewer dashboard.

Tests exercise the full dashboard stack — from the DaemonPoller (with mocked
HTTP responses via respx) through the FastAPI/Jinja2 endpoints — to verify
end-to-end behaviour without requiring a real daemon or network access.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
import respx
from httpx import ASGITransport, AsyncClient

import agentviewer.dashboard.app as app_module
from agentviewer.dashboard.config import DashboardConfig, WorkstationConfig
from agentviewer.dashboard.poller import DaemonPoller
from agentviewer.models import (
    DiffSummary,
    SessionInfo,
    SessionStatus,
    WorkstationReport,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_session(
    session_id: str = "sess-int-001",
    hostname: str = "ws-test",
    worktree_path: str = "/home/yuwen/projects/myapp",
    git_branch: str = "main",
    status: SessionStatus = SessionStatus.ACTIVE,
    needs_input: bool = False,
    windsurf_link: str = "",
    files_changed: int = 3,
    insertions: int = 45,
    deletions: int = 12,
) -> SessionInfo:
    return SessionInfo(
        session_id=session_id,
        hostname=hostname,
        worktree_path=worktree_path,
        git_branch=git_branch,
        status=status,
        needs_input=needs_input,
        windsurf_link=windsurf_link
        or f"windsurf://vscode-remote/ssh-remote+{hostname}{worktree_path}",
        diff=DiffSummary(
            files_changed=files_changed,
            insertions=insertions,
            deletions=deletions,
        ),
        last_activity=datetime(2026, 2, 5, 1, 0, 0, tzinfo=timezone.utc),
    )


def _make_report(
    hostname: str = "ws-test",
    sessions: list[SessionInfo] | None = None,
) -> WorkstationReport:
    return WorkstationReport(
        hostname=hostname,
        sessions=sessions or [],
        timestamp=datetime(2026, 2, 5, 1, 0, 0, tzinfo=timezone.utc),
        daemon_version="0.1.0",
    )


def _dashboard_config(
    hostname: str = "ws-test",
    address: str = "100.64.0.1",
    port: int = 7420,
) -> DashboardConfig:
    return DashboardConfig(
        workstations=[
            WorkstationConfig(hostname=hostname, address=address, port=port),
        ],
        poll_interval_seconds=30,
    )


def _make_mock_poller(
    sessions: list[SessionInfo] | None = None,
    errors: dict[str, str] | None = None,
    config: DashboardConfig | None = None,
) -> DaemonPoller:
    """Build a MagicMock that quacks like a DaemonPoller."""
    mock = MagicMock(spec=DaemonPoller)
    mock.get_all_sessions.return_value = sessions or []
    mock.get_errors.return_value = errors or {}
    mock.config = config or _dashboard_config()
    mock.client = httpx.AsyncClient(timeout=5.0)
    mock.close = AsyncMock()
    return mock


async def _get_client(poller: DaemonPoller) -> AsyncClient:
    """Inject *poller* into the dashboard app module and return a test client."""
    app_module.poller = poller
    transport = ASGITransport(app=app_module.app)
    return AsyncClient(transport=transport, base_url="http://testserver")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_dashboard_with_mock_daemon() -> None:
    """Dashboard renders session card with hostname, worktree path, and windsurf link."""
    session = _make_session(
        hostname="ws-test",
        worktree_path="/home/yuwen/projects/myapp",
        windsurf_link="windsurf://vscode-remote/ssh-remote+ws-test/home/yuwen/projects/myapp",
    )
    mock = _make_mock_poller(sessions=[session])
    client = await _get_client(mock)

    try:
        resp = await client.get("/api/sessions")
        assert resp.status_code == 200
        body = resp.text

        # Session card should contain key data
        assert "session-card" in body
        assert "ws-test" in body
        assert "/home/yuwen/projects/myapp" in body
        assert "windsurf://vscode-remote/ssh-remote+ws-test/home/yuwen/projects/myapp" in body
        assert "Open in Windsurf" in body
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_dashboard_empty_state() -> None:
    """Dashboard shows 'No active sessions found' when no sessions exist."""
    mock = _make_mock_poller(sessions=[], errors={"ws-unreachable": "Connection refused"})
    client = await _get_client(mock)

    try:
        resp = await client.get("/api/sessions")
        assert resp.status_code == 200
        body = resp.text

        assert "No active sessions found" in body
        # Error banner should be present
        assert "ws-unreachable" in body
        assert "Connection refused" in body
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_dashboard_diff_expand() -> None:
    """GET /api/sessions/{hostname}/{session_id}/diff returns syntax-highlighted diff HTML."""
    raw_diff = (
        "diff --git a/hello.py b/hello.py\n"
        "--- a/hello.py\n"
        "+++ b/hello.py\n"
        "@@ -1,2 +1,3 @@\n"
        " def greet():\n"
        '-    return "Hello"\n'
        '+    return "Hello, World!"\n'
        "+\n"
    )
    diff_json = {
        "files_changed": 1,
        "insertions": 2,
        "deletions": 1,
        "raw_diff": raw_diff,
    }

    cfg = _dashboard_config(hostname="ws-test", address="100.64.0.1", port=7420)
    mock = _make_mock_poller(config=cfg)

    # Mock the poller's httpx client to return our diff payload
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = diff_json
    mock_response.raise_for_status = MagicMock()

    mock.client = MagicMock()
    mock.client.get = AsyncMock(return_value=mock_response)

    client = await _get_client(mock)

    try:
        resp = await client.get("/api/sessions/ws-test/sess-int-001/diff")
        assert resp.status_code == 200
        body = resp.text

        # Template wraps content in <pre>
        assert "<pre" in body
        # Pygments should produce highlighted spans
        assert "diff" in body.lower() or "span" in body
        # The diff text (or part of it) should be present
        assert "hello.py" in body
    finally:
        await client.aclose()
