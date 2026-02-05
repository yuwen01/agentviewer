"""Integration tests for the AgentViewer daemon.

Tests exercise the full daemon stack — from session discovery (using real
temp directories with JSONL files) through the FastAPI endpoints — to verify
end-to-end behaviour without requiring a real Claude Code installation or
network access.
"""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from agentviewer.daemon.app import app, config


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_jsonl(path: Path, lines: list[dict]) -> None:
    """Write a list of dicts as JSONL to *path*."""
    with open(path, "w") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")


def _make_user_line(
    cwd: str,
    session_id: str = "session-int-001",
    slug: str = "test-integration-slug",
    git_branch: str = "main",
    uuid: str = "msg-u-1",
    timestamp: str = "2026-02-05T00:30:00.000Z",
) -> dict:
    return {
        "parentUuid": "00000000-0000-0000-0000-000000000000",
        "isSidechain": False,
        "cwd": cwd,
        "sessionId": session_id,
        "version": "2.1.31",
        "gitBranch": git_branch,
        "slug": slug,
        "type": "user",
        "message": {"role": "user", "content": "do something"},
        "uuid": uuid,
        "timestamp": timestamp,
    }


def _make_assistant_text_line(
    uuid: str = "msg-a-1",
    parent_uuid: str = "msg-u-1",
    text: str = "Here is the result.",
    timestamp: str = "2026-02-05T00:30:05.000Z",
) -> dict:
    return {
        "parentUuid": parent_uuid,
        "isSidechain": False,
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "text", "text": text}],
        },
        "uuid": uuid,
        "timestamp": timestamp,
    }


def _make_claude_dir(
    tmp_path: Path,
    session_id: str,
    cwd: str,
    slug: str = "test-slug",
    git_branch: str = "main",
    extra_lines: list[dict] | None = None,
) -> Path:
    """Create a minimal ~/.claude-like directory with one project/session.

    Returns the claude_dir path.
    """
    claude_dir = tmp_path / ".claude"
    # Derive project dir name from cwd (slashes -> dashes, leading dash)
    project_name = cwd.replace("/", "-")
    project_dir = claude_dir / "projects" / project_name
    project_dir.mkdir(parents=True)

    lines: list[dict] = [
        _make_user_line(
            cwd=cwd,
            session_id=session_id,
            slug=slug,
            git_branch=git_branch,
        ),
    ]
    if extra_lines:
        lines.extend(extra_lines)

    _write_jsonl(project_dir / f"{session_id}.jsonl", lines)
    return claude_dir


def _init_git_repo(repo_dir: Path) -> None:
    """Initialise a git repo, commit an initial file, then make an uncommitted change."""
    repo_dir.mkdir(parents=True, exist_ok=True)

    subprocess.run(["git", "init"], cwd=repo_dir, capture_output=True, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo_dir, capture_output=True, check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=repo_dir, capture_output=True, check=True,
    )

    hello = repo_dir / "hello.py"
    hello.write_text('def greet():\n    return "Hello, World!"\n')
    subprocess.run(["git", "add", "hello.py"], cwd=repo_dir, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-m", "Initial commit"],
        cwd=repo_dir, capture_output=True, check=True,
    )

    # Uncommitted modification
    hello.write_text(
        'def greet(name: str = "World"):\n'
        '    return f"Hello, {name}!"\n\n\n'
        'def farewell():\n'
        '    return "Goodbye!"\n'
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def _patch_config(tmp_path: Path):
    """Monkeypatch the daemon module-level config to use a temp claude_dir.

    Also patches process detection to return nothing (no running Claude Code
    processes), so all sessions appear IDLE.
    """
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir(exist_ok=True)

    original_claude_dir = config.claude_dir
    original_hostname = config.hostname
    original_max_age = config.max_age_hours

    config.claude_dir = str(claude_dir)
    config.hostname = "test-host"
    config.max_age_hours = 9999  # Do not filter by age

    yield claude_dir

    config.claude_dir = original_claude_dir
    config.hostname = original_hostname
    config.max_age_hours = original_max_age


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_daemon_discovers_sessions(tmp_path: Path) -> None:
    """A JSONL file in the projects dir results in a session in GET /sessions."""
    cwd = "/home/yuwen/projects/myapp"
    session_id = "session-discover-001"
    slug = "happy-test-session"

    claude_dir = _make_claude_dir(
        tmp_path, session_id=session_id, cwd=cwd, slug=slug,
    )

    original_claude_dir = config.claude_dir
    original_hostname = config.hostname
    original_max_age = config.max_age_hours

    config.claude_dir = str(claude_dir)
    config.hostname = "test-host"
    config.max_age_hours = 9999

    try:
        # Patch process detection so no running process is found -> IDLE
        with patch("agentviewer.daemon.discovery.find_claude_processes", return_value=[]):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/sessions")
    finally:
        config.claude_dir = original_claude_dir
        config.hostname = original_hostname
        config.max_age_hours = original_max_age

    assert resp.status_code == 200
    data = resp.json()
    assert len(data["sessions"]) >= 1

    session = data["sessions"][0]
    assert session["session_id"] == session_id
    assert session["worktree_path"] == cwd
    assert session["slug"] == slug
    assert session["status"] == "idle"


@pytest.mark.asyncio
async def test_daemon_needs_input_detection(tmp_path: Path) -> None:
    """Session where last message is assistant text has needs_input=True in JSONL,
    but status is IDLE because no running process is matched."""
    cwd = "/home/yuwen/projects/myapp"
    session_id = "session-needsinput-001"

    claude_dir = _make_claude_dir(
        tmp_path,
        session_id=session_id,
        cwd=cwd,
        extra_lines=[_make_assistant_text_line()],
    )

    original_claude_dir = config.claude_dir
    original_hostname = config.hostname
    original_max_age = config.max_age_hours

    config.claude_dir = str(claude_dir)
    config.hostname = "test-host"
    config.max_age_hours = 9999

    try:
        with patch("agentviewer.daemon.discovery.find_claude_processes", return_value=[]):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/sessions")
    finally:
        config.claude_dir = original_claude_dir
        config.hostname = original_hostname
        config.max_age_hours = original_max_age

    assert resp.status_code == 200
    data = resp.json()
    assert len(data["sessions"]) >= 1

    session = data["sessions"][0]
    # needs_input is True in the JSONL (last msg is assistant text),
    # but status is IDLE because there is no running process.
    assert session["needs_input"] is True
    assert session["status"] == "idle"


@pytest.mark.asyncio
async def test_daemon_git_diff(tmp_path: Path) -> None:
    """Session whose cwd points to a real git repo shows non-zero diff stats."""
    repo_dir = tmp_path / "repo"
    _init_git_repo(repo_dir)

    session_id = "session-gitdiff-001"
    claude_dir = _make_claude_dir(
        tmp_path,
        session_id=session_id,
        cwd=str(repo_dir),
    )

    original_claude_dir = config.claude_dir
    original_hostname = config.hostname
    original_max_age = config.max_age_hours

    config.claude_dir = str(claude_dir)
    config.hostname = "test-host"
    config.max_age_hours = 9999

    try:
        with patch("agentviewer.daemon.discovery.find_claude_processes", return_value=[]):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/sessions")
    finally:
        config.claude_dir = original_claude_dir
        config.hostname = original_hostname
        config.max_age_hours = original_max_age

    assert resp.status_code == 200
    data = resp.json()
    assert len(data["sessions"]) >= 1

    session = data["sessions"][0]
    diff = session["diff"]
    assert diff["files_changed"] > 0
    assert diff["insertions"] > 0


@pytest.mark.asyncio
async def test_daemon_session_diff_endpoint(tmp_path: Path) -> None:
    """GET /sessions/{session_id}/diff returns raw_diff containing the changed file."""
    repo_dir = tmp_path / "repo"
    _init_git_repo(repo_dir)

    session_id = "session-diffendpoint-001"
    claude_dir = _make_claude_dir(
        tmp_path,
        session_id=session_id,
        cwd=str(repo_dir),
    )

    original_claude_dir = config.claude_dir
    original_hostname = config.hostname
    original_max_age = config.max_age_hours

    config.claude_dir = str(claude_dir)
    config.hostname = "test-host"
    config.max_age_hours = 9999

    try:
        with patch("agentviewer.daemon.discovery.find_claude_processes", return_value=[]):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get(f"/sessions/{session_id}/diff")
    finally:
        config.claude_dir = original_claude_dir
        config.hostname = original_hostname
        config.max_age_hours = original_max_age

    assert resp.status_code == 200
    data = resp.json()
    assert data["raw_diff"] != ""
    assert "hello.py" in data["raw_diff"]


@pytest.mark.asyncio
async def test_daemon_health() -> None:
    """GET /health returns status=ok and hostname."""
    with patch("agentviewer.daemon.app.discover_sessions", return_value=[]):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/health")

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["hostname"] != ""
    assert "version" in data
