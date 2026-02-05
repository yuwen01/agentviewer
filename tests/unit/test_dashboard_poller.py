from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx

from agentviewer.dashboard.config import DashboardConfig, WorkstationConfig
from agentviewer.dashboard.poller import DaemonPoller
from agentviewer.models import SessionInfo, SessionStatus, WorkstationReport


def _make_config(workstations: list[WorkstationConfig] | None = None) -> DashboardConfig:
    """Helper to create a DashboardConfig."""
    if workstations is None:
        workstations = [
            WorkstationConfig(hostname="ws-1", address="100.64.0.1", port=7420),
        ]
    return DashboardConfig(workstations=workstations)


def _make_report(hostname: str, sessions: list[dict] | None = None) -> dict:
    """Helper to create a WorkstationReport JSON dict."""
    if sessions is None:
        sessions = [
            {
                "session_id": "sess-001",
                "hostname": hostname,
                "worktree_path": "/home/yuwen/projects/myapp",
                "git_branch": "main",
                "status": "active",
                "needs_input": False,
                "last_activity": "2026-02-05T01:00:00Z",
                "slug": "happy-dancing-otter",
            }
        ]
    return {
        "hostname": hostname,
        "sessions": sessions,
        "timestamp": "2026-02-05T01:00:00Z",
        "daemon_version": "0.1.0",
    }


@pytest.mark.asyncio
async def test_poll_daemon_success():
    """Test polling a daemon that responds with valid data."""
    config = _make_config()
    poller = DaemonPoller(config)

    with respx.mock:
        respx.get("http://100.64.0.1:7420/sessions").mock(
            return_value=httpx.Response(200, json=_make_report("ws-1"))
        )
        result = await poller.poll_daemon(config.workstations[0])

    assert result is not None
    assert isinstance(result, WorkstationReport)
    assert result.hostname == "ws-1"
    assert len(result.sessions) == 1
    assert result.sessions[0].session_id == "sess-001"
    await poller.close()


@pytest.mark.asyncio
async def test_poll_daemon_timeout():
    """Test that a timeout returns None."""
    config = _make_config()
    poller = DaemonPoller(config)

    with respx.mock:
        respx.get("http://100.64.0.1:7420/sessions").mock(
            side_effect=httpx.ReadTimeout("Connection timed out")
        )
        result = await poller.poll_daemon(config.workstations[0])

    assert result is None
    await poller.close()


@pytest.mark.asyncio
async def test_poll_daemon_connection_error():
    """Test that a connection error returns None."""
    config = _make_config()
    poller = DaemonPoller(config)

    with respx.mock:
        respx.get("http://100.64.0.1:7420/sessions").mock(
            side_effect=httpx.ConnectError("Connection refused")
        )
        result = await poller.poll_daemon(config.workstations[0])

    assert result is None
    await poller.close()


@pytest.mark.asyncio
async def test_poll_daemon_invalid_json():
    """Test that an invalid JSON response returns None."""
    config = _make_config()
    poller = DaemonPoller(config)

    with respx.mock:
        respx.get("http://100.64.0.1:7420/sessions").mock(
            return_value=httpx.Response(200, text="not json at all")
        )
        result = await poller.poll_daemon(config.workstations[0])

    assert result is None
    await poller.close()


@pytest.mark.asyncio
async def test_poll_daemon_enriches_windsurf_link():
    """Test that sessions are enriched with the correct windsurf link."""
    config = _make_config()
    poller = DaemonPoller(config)

    with respx.mock:
        respx.get("http://100.64.0.1:7420/sessions").mock(
            return_value=httpx.Response(200, json=_make_report("ws-1"))
        )
        result = await poller.poll_daemon(config.workstations[0])

    assert result is not None
    session = result.sessions[0]
    expected_link = "windsurf://vscode-remote/ssh-remote+ws-1/home/yuwen/projects/myapp"
    assert session.windsurf_link == expected_link
    await poller.close()


@pytest.mark.asyncio
async def test_poll_all_all_succeed():
    """Test polling 3 daemons that all respond successfully."""
    workstations = [
        WorkstationConfig(hostname="ws-1", address="100.64.0.1", port=7420),
        WorkstationConfig(hostname="ws-2", address="100.64.0.2", port=7420),
        WorkstationConfig(hostname="ws-3", address="100.64.0.3", port=7420),
    ]
    config = _make_config(workstations)
    poller = DaemonPoller(config)

    with respx.mock:
        for ws in workstations:
            respx.get(f"http://{ws.address}:{ws.port}/sessions").mock(
                return_value=httpx.Response(200, json=_make_report(ws.hostname))
            )
        results = await poller.poll_all()

    assert len(results) == 3
    assert all(isinstance(r, WorkstationReport) for r in results)
    assert poller.get_errors() == {}
    await poller.close()


@pytest.mark.asyncio
async def test_poll_all_partial_failure():
    """Test that 2 succeed and 1 fails, returning 2 reports."""
    workstations = [
        WorkstationConfig(hostname="ws-1", address="100.64.0.1", port=7420),
        WorkstationConfig(hostname="ws-2", address="100.64.0.2", port=7420),
        WorkstationConfig(hostname="ws-3", address="100.64.0.3", port=7420),
    ]
    config = _make_config(workstations)
    poller = DaemonPoller(config)

    with respx.mock:
        respx.get("http://100.64.0.1:7420/sessions").mock(
            return_value=httpx.Response(200, json=_make_report("ws-1"))
        )
        respx.get("http://100.64.0.2:7420/sessions").mock(
            side_effect=httpx.ConnectError("Connection refused")
        )
        respx.get("http://100.64.0.3:7420/sessions").mock(
            return_value=httpx.Response(200, json=_make_report("ws-3"))
        )
        results = await poller.poll_all()

    assert len(results) == 2
    errors = poller.get_errors()
    assert "ws-2" in errors
    assert "ws-1" not in errors
    assert "ws-3" not in errors
    await poller.close()


@pytest.mark.asyncio
async def test_poll_all_all_fail():
    """Test that when all daemons fail, 0 reports are returned and errors tracked."""
    workstations = [
        WorkstationConfig(hostname="ws-1", address="100.64.0.1", port=7420),
        WorkstationConfig(hostname="ws-2", address="100.64.0.2", port=7420),
    ]
    config = _make_config(workstations)
    poller = DaemonPoller(config)

    with respx.mock:
        respx.get("http://100.64.0.1:7420/sessions").mock(
            side_effect=httpx.ConnectError("Connection refused")
        )
        respx.get("http://100.64.0.2:7420/sessions").mock(
            side_effect=httpx.ReadTimeout("Timeout")
        )
        results = await poller.poll_all()

    assert len(results) == 0
    errors = poller.get_errors()
    assert "ws-1" in errors
    assert "ws-2" in errors
    await poller.close()


@pytest.mark.asyncio
async def test_get_all_sessions_sorted():
    """Test that sessions are sorted: NEEDS_INPUT first, then ACTIVE, then IDLE."""
    workstations = [
        WorkstationConfig(hostname="ws-1", address="100.64.0.1", port=7420),
        WorkstationConfig(hostname="ws-2", address="100.64.0.2", port=7420),
    ]
    config = _make_config(workstations)
    poller = DaemonPoller(config)

    report1 = _make_report("ws-1", sessions=[
        {
            "session_id": "idle-sess",
            "hostname": "ws-1",
            "worktree_path": "/home/yuwen/projects/idle",
            "status": "idle",
            "last_activity": "2026-02-05T00:30:00Z",
        },
        {
            "session_id": "active-sess",
            "hostname": "ws-1",
            "worktree_path": "/home/yuwen/projects/active",
            "status": "active",
            "last_activity": "2026-02-05T01:00:00Z",
        },
    ])
    report2 = _make_report("ws-2", sessions=[
        {
            "session_id": "needs-input-sess",
            "hostname": "ws-2",
            "worktree_path": "/home/yuwen/projects/waiting",
            "status": "needs_input",
            "needs_input": True,
            "last_activity": "2026-02-05T00:45:00Z",
        },
        {
            "session_id": "active-sess-2",
            "hostname": "ws-2",
            "worktree_path": "/home/yuwen/projects/active2",
            "status": "active",
            "last_activity": "2026-02-05T00:50:00Z",
        },
    ])

    with respx.mock:
        respx.get("http://100.64.0.1:7420/sessions").mock(
            return_value=httpx.Response(200, json=report1)
        )
        respx.get("http://100.64.0.2:7420/sessions").mock(
            return_value=httpx.Response(200, json=report2)
        )
        await poller.poll_all()

    sessions = poller.get_all_sessions()
    assert len(sessions) == 4

    # NEEDS_INPUT should be first
    assert sessions[0].status == SessionStatus.NEEDS_INPUT
    assert sessions[0].session_id == "needs-input-sess"

    # ACTIVE sessions next, sorted by last_activity descending
    assert sessions[1].status == SessionStatus.ACTIVE
    assert sessions[2].status == SessionStatus.ACTIVE
    assert sessions[1].session_id == "active-sess"  # 01:00 > 00:50
    assert sessions[2].session_id == "active-sess-2"

    # IDLE last
    assert sessions[3].status == SessionStatus.IDLE
    assert sessions[3].session_id == "idle-sess"

    await poller.close()


@pytest.mark.asyncio
async def test_get_all_sessions_empty():
    """Test that get_all_sessions returns empty list when no data is available."""
    config = _make_config()
    poller = DaemonPoller(config)

    sessions = poller.get_all_sessions()
    assert sessions == []
    await poller.close()


@pytest.mark.asyncio
async def test_get_errors_tracked():
    """Test that failed daemon hostname appears in errors dict."""
    workstations = [
        WorkstationConfig(hostname="ws-fail", address="100.64.0.99", port=7420),
    ]
    config = _make_config(workstations)
    poller = DaemonPoller(config)

    with respx.mock:
        respx.get("http://100.64.0.99:7420/sessions").mock(
            side_effect=httpx.ConnectError("Connection refused")
        )
        await poller.poll_all()

    errors = poller.get_errors()
    assert "ws-fail" in errors
    assert isinstance(errors["ws-fail"], str)
    assert len(errors["ws-fail"]) > 0
    await poller.close()


@pytest.mark.asyncio
async def test_poll_all_concurrent():
    """Verify asyncio.gather is used for concurrent polling (not sequential).

    We patch asyncio.gather to verify it's called, and confirm all workstations
    are polled in the same gather call.
    """
    workstations = [
        WorkstationConfig(hostname="ws-1", address="100.64.0.1", port=7420),
        WorkstationConfig(hostname="ws-2", address="100.64.0.2", port=7420),
        WorkstationConfig(hostname="ws-3", address="100.64.0.3", port=7420),
    ]
    config = _make_config(workstations)
    poller = DaemonPoller(config)

    gather_called_with_count = None
    original_gather = asyncio.gather

    async def mock_gather(*args, **kwargs):
        nonlocal gather_called_with_count
        gather_called_with_count = len(args)
        return await original_gather(*args, **kwargs)

    with respx.mock:
        for ws in workstations:
            respx.get(f"http://{ws.address}:{ws.port}/sessions").mock(
                return_value=httpx.Response(200, json=_make_report(ws.hostname))
            )
        with patch("agentviewer.dashboard.poller.asyncio.gather", side_effect=mock_gather):
            await poller.poll_all()

    # asyncio.gather should have been called with 3 coroutines (one per workstation)
    assert gather_called_with_count == 3
    await poller.close()
