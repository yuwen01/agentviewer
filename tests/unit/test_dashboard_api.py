"""Tests for the dashboard web application (app.py)."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from agentviewer.dashboard.config import DashboardConfig, WorkstationConfig
from agentviewer.dashboard.poller import DaemonPoller
from agentviewer.models import DiffSummary, SessionInfo, SessionStatus


def _make_session(
    session_id: str = "sess-001",
    hostname: str = "ws-1",
    worktree_path: str = "/home/yuwen/projects/myapp",
    git_branch: str = "main",
    status: SessionStatus = SessionStatus.ACTIVE,
    needs_input: bool = False,
    windsurf_link: str = "windsurf://vscode-remote/ssh-remote+ws-1/home/yuwen/projects/myapp",
    files_changed: int = 3,
    insertions: int = 45,
    deletions: int = 12,
) -> SessionInfo:
    """Helper to create a SessionInfo for tests."""
    return SessionInfo(
        session_id=session_id,
        hostname=hostname,
        worktree_path=worktree_path,
        git_branch=git_branch,
        status=status,
        needs_input=needs_input,
        windsurf_link=windsurf_link,
        diff=DiffSummary(
            files_changed=files_changed,
            insertions=insertions,
            deletions=deletions,
        ),
        last_activity=datetime(2026, 2, 5, 1, 0, 0, tzinfo=timezone.utc),
    )


def _make_mock_poller(
    sessions: list[SessionInfo] | None = None,
    errors: dict[str, str] | None = None,
) -> DaemonPoller:
    """Create a mock DaemonPoller with configurable sessions and errors."""
    mock = MagicMock(spec=DaemonPoller)
    mock.get_all_sessions.return_value = sessions or []
    mock.get_errors.return_value = errors or {}
    mock.config = DashboardConfig(
        workstations=[
            WorkstationConfig(hostname="ws-1", address="100.64.0.1", port=7420),
        ]
    )
    mock.client = httpx.AsyncClient(timeout=5.0)
    mock.close = AsyncMock()
    return mock


@pytest.fixture
def mock_poller():
    """Fixture that provides a mock DaemonPoller and patches it into the app module."""
    mock = _make_mock_poller(sessions=[_make_session()])
    return mock


async def _get_client(mock_poller: DaemonPoller) -> AsyncClient:
    """Create a test client with the mocked poller injected."""
    import agentviewer.dashboard.app as app_module

    # Override the poller so the startup event doesn't try to load config
    app_module.poller = mock_poller

    transport = ASGITransport(app=app_module.app)
    return AsyncClient(transport=transport, base_url="http://testserver")


@pytest.mark.asyncio
async def test_index_page(mock_poller: DaemonPoller) -> None:
    """GET / returns 200, contains 'AgentViewer', includes HTMX script."""
    client = await _get_client(mock_poller)
    try:
        response = await client.get("/")
        assert response.status_code == 200
        body = response.text
        assert "AgentViewer" in body
        assert "htmx.org" in body
        assert "hx-get" in body
        assert "/api/sessions" in body
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_sessions_partial_with_data(mock_poller: DaemonPoller) -> None:
    """GET /api/sessions returns HTML with session cards when data exists."""
    mock_poller.get_all_sessions.return_value = [_make_session()]
    client = await _get_client(mock_poller)
    try:
        response = await client.get("/api/sessions")
        assert response.status_code == 200
        body = response.text
        assert "session-card" in body
        assert "ws-1" in body
        assert "/home/yuwen/projects/myapp" in body
        assert "main" in body
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_sessions_partial_empty(mock_poller: DaemonPoller) -> None:
    """GET /api/sessions returns 'No active sessions found' when empty."""
    mock_poller.get_all_sessions.return_value = []
    client = await _get_client(mock_poller)
    try:
        response = await client.get("/api/sessions")
        assert response.status_code == 200
        body = response.text
        assert "No active sessions found" in body
        assert "session-card" not in body
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_sessions_partial_needs_input(mock_poller: DaemonPoller) -> None:
    """Session card has badge-needs-input class for NEEDS_INPUT status."""
    session = _make_session(
        status=SessionStatus.NEEDS_INPUT,
        needs_input=True,
    )
    mock_poller.get_all_sessions.return_value = [session]
    client = await _get_client(mock_poller)
    try:
        response = await client.get("/api/sessions")
        assert response.status_code == 200
        body = response.text
        assert "badge-needs-input" in body
        assert "NEEDS INPUT" in body
        assert "needs-input" in body  # card class
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_session_diff_expand(mock_poller: DaemonPoller) -> None:
    """GET /api/sessions/{host}/{id}/diff returns highlighted HTML."""
    raw_diff = "diff --git a/hello.py b/hello.py\n--- a/hello.py\n+++ b/hello.py\n@@ -1 +1,2 @@\n-old\n+new\n+added\n"
    diff_json = {
        "files_changed": 1,
        "insertions": 2,
        "deletions": 1,
        "raw_diff": raw_diff,
    }

    # Mock the httpx client's get method on the poller
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = diff_json
    mock_response.raise_for_status = MagicMock()

    mock_poller.client = MagicMock()
    mock_poller.client.get = AsyncMock(return_value=mock_response)

    client = await _get_client(mock_poller)
    try:
        response = await client.get("/api/sessions/ws-1/sess-001/diff")
        assert response.status_code == 200
        body = response.text
        # Pygments generates spans with highlight classes
        assert "<pre" in body
        assert "diff" in body.lower() or "span" in body
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_static_css_served(mock_poller: DaemonPoller) -> None:
    """GET /static/style.css returns 200."""
    client = await _get_client(mock_poller)
    try:
        response = await client.get("/static/style.css")
        assert response.status_code == 200
        body = response.text
        assert "session-card" in body
        assert "badge-needs-input" in body
        assert "badge-active" in body
        assert "badge-idle" in body
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_sessions_sorted_correctly(mock_poller: DaemonPoller) -> None:
    """NEEDS_INPUT sessions appear first in the rendered HTML."""
    sessions = [
        _make_session(
            session_id="idle-sess",
            hostname="ws-1",
            status=SessionStatus.IDLE,
            needs_input=False,
        ),
        _make_session(
            session_id="needs-input-sess",
            hostname="ws-1",
            status=SessionStatus.NEEDS_INPUT,
            needs_input=True,
        ),
        _make_session(
            session_id="active-sess",
            hostname="ws-1",
            status=SessionStatus.ACTIVE,
            needs_input=False,
        ),
    ]
    # The poller's get_all_sessions should return them already sorted
    # (NEEDS_INPUT first), but we pass them unsorted to verify the template
    # renders them in the order provided by the poller
    sorted_sessions = sorted(
        sessions,
        key=lambda s: {
            SessionStatus.NEEDS_INPUT: 0,
            SessionStatus.ACTIVE: 1,
            SessionStatus.IDLE: 2,
        }[s.status],
    )
    mock_poller.get_all_sessions.return_value = sorted_sessions

    client = await _get_client(mock_poller)
    try:
        response = await client.get("/api/sessions")
        assert response.status_code == 200
        body = response.text

        # NEEDS INPUT should appear before ACTIVE and IDLE
        needs_input_pos = body.find("badge-needs-input")
        active_pos = body.find("badge-active")
        idle_pos = body.find("badge-idle")

        assert needs_input_pos != -1
        assert active_pos != -1
        assert idle_pos != -1
        assert needs_input_pos < active_pos
        assert active_pos < idle_pos
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_windsurf_link_present(mock_poller: DaemonPoller) -> None:
    """Session card contains correct windsurf:// link."""
    session = _make_session(
        windsurf_link="windsurf://vscode-remote/ssh-remote+ws-1/home/yuwen/projects/myapp",
    )
    mock_poller.get_all_sessions.return_value = [session]
    client = await _get_client(mock_poller)
    try:
        response = await client.get("/api/sessions")
        assert response.status_code == 200
        body = response.text
        assert "windsurf://vscode-remote/ssh-remote+ws-1/home/yuwen/projects/myapp" in body
        assert "Open in Windsurf" in body
        assert "windsurf-link" in body
    finally:
        await client.aclose()
