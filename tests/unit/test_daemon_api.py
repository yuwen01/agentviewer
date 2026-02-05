"""Tests for the daemon FastAPI application endpoints.

All tests mock ``discover_sessions`` and ``get_git_*`` functions to isolate
the API layer from filesystem/process concerns.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from agentviewer.daemon.app import app, config
from agentviewer.models import DiffSummary, SessionInfo, SessionStatus


def _make_session(
    session_id: str = "sess-001",
    worktree_path: str = "/home/yuwen/projects/myapp",
    git_branch: str = "main",
    status: SessionStatus = SessionStatus.ACTIVE,
    needs_input: bool = False,
    slug: str = "happy-dancing-otter",
) -> SessionInfo:
    """Helper to create a SessionInfo for testing."""
    return SessionInfo(
        session_id=session_id,
        hostname=config.hostname,
        worktree_path=worktree_path,
        git_branch=git_branch,
        status=status,
        needs_input=needs_input,
        last_activity=datetime(2026, 2, 5, 1, 0, 0, tzinfo=timezone.utc),
        slug=slug,
    )


@pytest.mark.asyncio
async def test_health_endpoint():
    """GET /health returns 200 with correct structure."""
    with patch("agentviewer.daemon.app.discover_sessions", return_value=[]):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/health")

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "hostname" in data
    assert "session_count" in data
    assert "version" in data
    assert data["version"] == "0.1.0"


@pytest.mark.asyncio
async def test_sessions_endpoint_with_sessions():
    """GET /sessions returns WorkstationReport with sessions."""
    sessions = [
        _make_session(session_id="sess-001", slug="happy-dancing-otter"),
        _make_session(session_id="sess-002", slug="clever-jumping-fox"),
    ]

    with (
        patch("agentviewer.daemon.app.discover_sessions", return_value=sessions),
        patch("agentviewer.daemon.app.get_git_branch", return_value="main"),
        patch(
            "agentviewer.daemon.app.get_git_diff_summary",
            return_value=DiffSummary(files_changed=2, insertions=10, deletions=3),
        ),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/sessions")

    assert resp.status_code == 200
    data = resp.json()
    assert "hostname" in data
    assert "sessions" in data
    assert "timestamp" in data
    assert "daemon_version" in data
    assert len(data["sessions"]) == 2
    assert data["sessions"][0]["session_id"] == "sess-001"
    assert data["sessions"][1]["session_id"] == "sess-002"


@pytest.mark.asyncio
async def test_sessions_endpoint_empty():
    """GET /sessions returns report with empty sessions list."""
    with (
        patch("agentviewer.daemon.app.discover_sessions", return_value=[]),
        patch("agentviewer.daemon.app.get_git_branch", return_value=""),
        patch(
            "agentviewer.daemon.app.get_git_diff_summary",
            return_value=DiffSummary(),
        ),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/sessions")

    assert resp.status_code == 200
    data = resp.json()
    assert data["sessions"] == []
    assert data["hostname"] == config.hostname


@pytest.mark.asyncio
async def test_session_diff_endpoint():
    """GET /sessions/{session_id}/diff returns full DiffSummary."""
    sessions = [_make_session(session_id="sess-001")]
    full_diff = DiffSummary(
        files_changed=3,
        insertions=45,
        deletions=12,
        raw_diff="diff --git a/foo.py b/foo.py\n+new line\n",
    )

    with (
        patch("agentviewer.daemon.app.discover_sessions", return_value=sessions),
        patch("agentviewer.daemon.app.get_git_diff", return_value=full_diff),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/sessions/sess-001/diff")

    assert resp.status_code == 200
    data = resp.json()
    assert data["files_changed"] == 3
    assert data["insertions"] == 45
    assert data["deletions"] == 12
    assert "diff --git" in data["raw_diff"]


@pytest.mark.asyncio
async def test_session_diff_not_found():
    """GET /sessions/{session_id}/diff returns 404 for unknown session."""
    with patch("agentviewer.daemon.app.discover_sessions", return_value=[]):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/sessions/nonexistent-session/diff")

    assert resp.status_code == 404
    data = resp.json()
    assert "detail" in data


@pytest.mark.asyncio
async def test_sessions_includes_git_info():
    """GET /sessions populates diff summary and git branch for each session."""
    sessions = [_make_session(session_id="sess-001", git_branch="old-branch")]
    diff_summary = DiffSummary(files_changed=5, insertions=100, deletions=20)

    with (
        patch("agentviewer.daemon.app.discover_sessions", return_value=sessions),
        patch("agentviewer.daemon.app.get_git_branch", return_value="feature/new-branch"),
        patch("agentviewer.daemon.app.get_git_diff_summary", return_value=diff_summary),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/sessions")

    assert resp.status_code == 200
    data = resp.json()
    session = data["sessions"][0]
    assert session["git_branch"] == "feature/new-branch"
    assert session["diff"]["files_changed"] == 5
    assert session["diff"]["insertions"] == 100
    assert session["diff"]["deletions"] == 20
    assert session["diff"]["raw_diff"] == ""  # Summary only, no raw_diff


@pytest.mark.asyncio
async def test_health_includes_session_count():
    """GET /health session_count matches the number of discovered sessions."""
    sessions = [
        _make_session(session_id="sess-001"),
        _make_session(session_id="sess-002"),
        _make_session(session_id="sess-003"),
    ]

    with patch("agentviewer.daemon.app.discover_sessions", return_value=sessions):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/health")

    assert resp.status_code == 200
    data = resp.json()
    assert data["session_count"] == 3


@pytest.mark.asyncio
async def test_hostname_in_response():
    """GET /health and /sessions hostname matches config."""
    with patch("agentviewer.daemon.app.discover_sessions", return_value=[]):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            health_resp = await client.get("/health")

    assert health_resp.status_code == 200
    assert health_resp.json()["hostname"] == config.hostname

    with (
        patch("agentviewer.daemon.app.discover_sessions", return_value=[]),
        patch("agentviewer.daemon.app.get_git_branch", return_value=""),
        patch("agentviewer.daemon.app.get_git_diff_summary", return_value=DiffSummary()),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            sessions_resp = await client.get("/sessions")

    assert sessions_resp.status_code == 200
    assert sessions_resp.json()["hostname"] == config.hostname


@pytest.mark.asyncio
async def test_discovery_error_returns_empty():
    """Errors in discovery don't crash the API; endpoints return empty results."""
    with patch(
        "agentviewer.daemon.app.discover_sessions",
        side_effect=RuntimeError("filesystem error"),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            health_resp = await client.get("/health")
            sessions_resp = await client.get("/sessions")

    assert health_resp.status_code == 200
    assert health_resp.json()["session_count"] == 0

    assert sessions_resp.status_code == 200
    assert sessions_resp.json()["sessions"] == []
