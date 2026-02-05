from __future__ import annotations

import json
from datetime import datetime, timezone

from agentviewer.models import (
    DaemonHealthResponse,
    DiffSummary,
    MessageRole,
    SessionInfo,
    SessionMessage,
    SessionStatus,
    WorkstationReport,
)


def test_session_status_enum_values():
    """SessionStatus enum has the correct string values."""
    assert SessionStatus.ACTIVE == "active"
    assert SessionStatus.NEEDS_INPUT == "needs_input"
    assert SessionStatus.IDLE == "idle"
    # Verify all members are present
    assert len(SessionStatus) == 3
    # Verify string behavior
    assert SessionStatus("active") is SessionStatus.ACTIVE
    assert SessionStatus("needs_input") is SessionStatus.NEEDS_INPUT
    assert SessionStatus("idle") is SessionStatus.IDLE


def test_message_role_enum_values():
    """MessageRole enum has the correct string values."""
    assert MessageRole.USER == "user"
    assert MessageRole.ASSISTANT == "assistant"
    assert len(MessageRole) == 2
    assert MessageRole("user") is MessageRole.USER
    assert MessageRole("assistant") is MessageRole.ASSISTANT


def test_session_message_creation():
    """SessionMessage can be created with all required fields."""
    ts = datetime(2026, 2, 5, 0, 44, 30, tzinfo=timezone.utc)
    msg = SessionMessage(
        role=MessageRole.ASSISTANT,
        content_type="text",
        text="I'll implement the middleware.",
        timestamp=ts,
        uuid="msg-asst-001",
    )
    assert msg.role == MessageRole.ASSISTANT
    assert msg.content_type == "text"
    assert msg.text == "I'll implement the middleware."
    assert msg.timestamp == ts
    assert msg.uuid == "msg-asst-001"

    # Test with default text value
    msg_minimal = SessionMessage(
        role=MessageRole.USER,
        content_type="tool_result",
        timestamp=ts,
        uuid="msg-user-001",
    )
    assert msg_minimal.text == ""


def test_diff_summary_defaults():
    """DiffSummary fields default to zero/empty."""
    diff = DiffSummary()
    assert diff.files_changed == 0
    assert diff.insertions == 0
    assert diff.deletions == 0
    assert diff.raw_diff == ""

    # Test with explicit values
    diff_full = DiffSummary(
        files_changed=3,
        insertions=45,
        deletions=12,
        raw_diff="diff --git a/src/auth.py b/src/auth.py\n...",
    )
    assert diff_full.files_changed == 3
    assert diff_full.insertions == 45
    assert diff_full.deletions == 12
    assert "diff --git" in diff_full.raw_diff


def test_session_info_minimal():
    """SessionInfo can be created with only required fields, defaults are correct."""
    session = SessionInfo(
        session_id="0695cd86-6f78-4bd1-a079-6d043bbb7f9b",
        hostname="linux-ws-1",
        worktree_path="/home/yuwen/projects/myapp",
        status=SessionStatus.ACTIVE,
    )
    assert session.session_id == "0695cd86-6f78-4bd1-a079-6d043bbb7f9b"
    assert session.hostname == "linux-ws-1"
    assert session.worktree_path == "/home/yuwen/projects/myapp"
    assert session.status == SessionStatus.ACTIVE
    # Check defaults
    assert session.git_branch == ""
    assert session.needs_input is False
    assert session.diff == DiffSummary()
    assert session.recent_messages == []
    assert session.last_activity is None
    assert session.slug == ""
    assert session.windsurf_link == ""


def test_session_info_full():
    """SessionInfo can be created with all fields populated."""
    ts = datetime(2026, 2, 5, 0, 55, 30, tzinfo=timezone.utc)
    msg = SessionMessage(
        role=MessageRole.ASSISTANT,
        content_type="text",
        text="I've implemented the authentication middleware...",
        timestamp=ts,
        uuid="msg-abc123",
    )
    diff = DiffSummary(
        files_changed=3,
        insertions=45,
        deletions=12,
        raw_diff="diff --git a/src/auth.py b/src/auth.py\n...",
    )
    session = SessionInfo(
        session_id="0695cd86-6f78-4bd1-a079-6d043bbb7f9b",
        hostname="linux-ws-1",
        worktree_path="/home/yuwen/projects/myapp",
        git_branch="feature/auth",
        status=SessionStatus.NEEDS_INPUT,
        needs_input=True,
        diff=diff,
        recent_messages=[msg],
        last_activity=ts,
        slug="humble-giggling-piglet",
        windsurf_link="windsurf://vscode-remote/ssh-remote+linux-ws-1/home/yuwen/projects/myapp",
    )
    assert session.git_branch == "feature/auth"
    assert session.needs_input is True
    assert session.status == SessionStatus.NEEDS_INPUT
    assert session.diff.files_changed == 3
    assert len(session.recent_messages) == 1
    assert session.recent_messages[0].role == MessageRole.ASSISTANT
    assert session.last_activity == ts
    assert session.slug == "humble-giggling-piglet"
    assert "windsurf://" in session.windsurf_link


def test_workstation_report_serialization():
    """WorkstationReport can be serialized to JSON and deserialized back."""
    ts = datetime(2026, 2, 5, 1, 0, 0, tzinfo=timezone.utc)
    msg_ts = datetime(2026, 2, 5, 0, 55, 30, tzinfo=timezone.utc)

    session = SessionInfo(
        session_id="0695cd86-6f78-4bd1-a079-6d043bbb7f9b",
        hostname="linux-ws-1",
        worktree_path="/home/yuwen/projects/myapp",
        git_branch="feature/auth",
        status=SessionStatus.NEEDS_INPUT,
        needs_input=True,
        diff=DiffSummary(files_changed=3, insertions=45, deletions=12),
        recent_messages=[
            SessionMessage(
                role=MessageRole.ASSISTANT,
                content_type="text",
                text="I've implemented the authentication middleware...",
                timestamp=msg_ts,
                uuid="msg-abc123",
            )
        ],
        last_activity=msg_ts,
        slug="humble-giggling-piglet",
    )

    report = WorkstationReport(
        hostname="linux-ws-1",
        sessions=[session],
        timestamp=ts,
        daemon_version="0.1.0",
    )

    # Serialize to JSON
    json_str = report.model_dump_json()
    parsed = json.loads(json_str)

    assert parsed["hostname"] == "linux-ws-1"
    assert parsed["daemon_version"] == "0.1.0"
    assert len(parsed["sessions"]) == 1
    assert parsed["sessions"][0]["session_id"] == "0695cd86-6f78-4bd1-a079-6d043bbb7f9b"
    assert parsed["sessions"][0]["status"] == "needs_input"
    assert parsed["sessions"][0]["diff"]["files_changed"] == 3

    # Deserialize back
    restored = WorkstationReport.model_validate_json(json_str)
    assert restored.hostname == report.hostname
    assert restored.sessions[0].session_id == session.session_id
    assert restored.sessions[0].status == SessionStatus.NEEDS_INPUT
    assert restored.sessions[0].diff.insertions == 45
    assert restored.sessions[0].recent_messages[0].text == "I've implemented the authentication middleware..."


def test_daemon_health_response_defaults():
    """DaemonHealthResponse has correct defaults and can be customized."""
    # With only required field
    health = DaemonHealthResponse(hostname="linux-ws-1")
    assert health.hostname == "linux-ws-1"
    assert health.status == "ok"
    assert health.session_count == 0
    assert health.version == "0.1.0"

    # With all fields
    health_full = DaemonHealthResponse(
        hostname="linux-ws-2",
        status="ok",
        session_count=5,
        version="0.2.0",
    )
    assert health_full.hostname == "linux-ws-2"
    assert health_full.session_count == 5
    assert health_full.version == "0.2.0"

    # Serialization round-trip
    json_str = health_full.model_dump_json()
    restored = DaemonHealthResponse.model_validate_json(json_str)
    assert restored.hostname == "linux-ws-2"
    assert restored.session_count == 5


def test_session_info_default_factory_independence():
    """Ensure default_factory creates independent instances (no shared mutable state)."""
    session1 = SessionInfo(
        session_id="sess-1",
        hostname="ws-1",
        worktree_path="/path/1",
        status=SessionStatus.ACTIVE,
    )
    session2 = SessionInfo(
        session_id="sess-2",
        hostname="ws-2",
        worktree_path="/path/2",
        status=SessionStatus.IDLE,
    )

    # Mutating session1's diff should not affect session2
    session1.diff.files_changed = 10
    assert session2.diff.files_changed == 0

    # Mutating session1's recent_messages should not affect session2
    session1.recent_messages.append(
        SessionMessage(
            role=MessageRole.USER,
            content_type="text",
            text="hello",
            timestamp=datetime(2026, 2, 5, tzinfo=timezone.utc),
            uuid="msg-test",
        )
    )
    assert len(session2.recent_messages) == 0


def test_workstation_report_empty_sessions():
    """WorkstationReport works correctly with an empty sessions list."""
    ts = datetime(2026, 2, 5, 1, 0, 0, tzinfo=timezone.utc)
    report = WorkstationReport(
        hostname="linux-ws-1",
        sessions=[],
        timestamp=ts,
    )
    assert report.hostname == "linux-ws-1"
    assert len(report.sessions) == 0
    assert report.daemon_version == "0.1.0"

    # Serialize and verify
    data = report.model_dump()
    assert data["sessions"] == []
    assert data["daemon_version"] == "0.1.0"
