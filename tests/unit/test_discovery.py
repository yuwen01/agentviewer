"""Tests for process detection in agentviewer.daemon.discovery.

Tests cover:
- find_claude_processes: normal detection, no claude processes, permission errors, disappearing processes
- parse_ide_locks: normal lock files, stale PIDs, malformed JSON, missing directory
- is_process_alive: existing and non-existing PIDs
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from agentviewer.daemon.discovery import (
    RunningProcess,
    discover_sessions,
    find_claude_processes,
    is_process_alive,
    parse_ide_locks,
    scan_session_files,
)
from agentviewer.models import SessionStatus


def _create_proc_entry(
    proc_dir: Path,
    pid: int,
    cmdline: str,
    cwd: str | None = None,
    create_stat: bool = True,
) -> None:
    """Helper to create a mock /proc/{pid} entry.

    Args:
        proc_dir: The mock /proc root directory.
        pid: Process ID.
        cmdline: Null-separated command line string (use \\x00 as separator).
        cwd: Working directory to symlink. If None, no cwd link is created.
        create_stat: Whether to create the stat file (process alive indicator).
    """
    pid_dir = proc_dir / str(pid)
    pid_dir.mkdir(parents=True, exist_ok=True)

    # Write cmdline (binary, null-separated)
    (pid_dir / "cmdline").write_bytes(cmdline.encode("utf-8"))

    # Create cwd symlink
    if cwd is not None:
        cwd_link = pid_dir / "cwd"
        if cwd_link.exists() or cwd_link.is_symlink():
            cwd_link.unlink()
        cwd_link.symlink_to(cwd)

    # Create stat file (indicates process is alive)
    if create_stat:
        (pid_dir / "stat").write_text(f"{pid} (node) S 1 {pid} {pid}")


class TestFindClaudeProcesses:
    """Tests for find_claude_processes function."""

    def test_find_claude_processes_normal(self, tmp_path: Path) -> None:
        """Mock /proc with a Claude process — should detect it."""
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        # Create a Claude Code process
        cmdline = "node\x00/home/user/.nvm/versions/node/v20/lib/node_modules/@anthropic-ai/claude-code/cli.js\x00--session-id\x00abc-123-def"
        _create_proc_entry(proc_dir, pid=1234, cmdline=cmdline, cwd="/home/user/projects/myapp")

        results = find_claude_processes(proc_dir=str(proc_dir))

        assert len(results) == 1
        assert results[0].pid == 1234
        assert results[0].cwd == "/home/user/projects/myapp"
        assert results[0].session_id_hint == "abc-123-def"

    def test_find_claude_processes_cli_js_pattern(self, tmp_path: Path) -> None:
        """Detect process using the claude-code/cli.js pattern."""
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        cmdline = "node\x00/usr/local/lib/claude-code/cli.js\x00-s\x00session-xyz"
        _create_proc_entry(proc_dir, pid=5678, cmdline=cmdline, cwd="/home/user/work")

        results = find_claude_processes(proc_dir=str(proc_dir))

        assert len(results) == 1
        assert results[0].pid == 5678
        assert results[0].cwd == "/home/user/work"
        assert results[0].session_id_hint == "session-xyz"

    def test_find_claude_processes_no_claude(self, tmp_path: Path) -> None:
        """Mock /proc with only unrelated processes — should return empty list."""
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        # Create some non-Claude processes
        _create_proc_entry(proc_dir, pid=100, cmdline="bash\x00-l", cwd="/home/user")
        _create_proc_entry(proc_dir, pid=200, cmdline="python3\x00app.py", cwd="/home/user/app")
        _create_proc_entry(proc_dir, pid=300, cmdline="node\x00/some/other/server.js", cwd="/home/user/web")

        results = find_claude_processes(proc_dir=str(proc_dir))

        assert len(results) == 0

    def test_find_claude_processes_permission_error(self, tmp_path: Path) -> None:
        """Process with unreadable cmdline should be skipped without error."""
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        # Create a process directory but make cmdline unreadable
        pid_dir = proc_dir / "999"
        pid_dir.mkdir()
        cmdline_file = pid_dir / "cmdline"
        cmdline_file.write_bytes(b"secret\x00process")
        cmdline_file.chmod(0o000)

        # Also create a valid Claude process to ensure we still find it
        cmdline = "node\x00/path/to/@anthropic-ai/claude-code/cli.js"
        _create_proc_entry(proc_dir, pid=1000, cmdline=cmdline, cwd="/home/user/proj")

        results = find_claude_processes(proc_dir=str(proc_dir))

        # Should still find the readable Claude process
        assert len(results) == 1
        assert results[0].pid == 1000

        # Cleanup: restore permissions so tmp_path cleanup works
        cmdline_file.chmod(0o644)

    def test_find_claude_processes_disappearing(self, tmp_path: Path) -> None:
        """Process that dies mid-scan (FileNotFoundError) should be handled gracefully."""
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        # Create a PID directory that simulates a process that existed during listdir
        # but died before we could read cmdline
        pid_dir = proc_dir / "7777"
        pid_dir.mkdir()
        # No cmdline file — simulates process that vanished

        # Also add a valid Claude process
        cmdline = "node\x00/path/@anthropic-ai/claude-code/cli.js"
        _create_proc_entry(proc_dir, pid=8888, cmdline=cmdline, cwd="/home/user/repo")

        results = find_claude_processes(proc_dir=str(proc_dir))

        # Should find only the valid process, not crash on the disappeared one
        assert len(results) == 1
        assert results[0].pid == 8888

    def test_find_claude_processes_session_id_equals_format(self, tmp_path: Path) -> None:
        """Parse --session-id=VALUE format."""
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        cmdline = "node\x00/path/@anthropic-ai/claude-code/cli.js\x00--session-id=my-session-42"
        _create_proc_entry(proc_dir, pid=2222, cmdline=cmdline, cwd="/tmp/work")

        results = find_claude_processes(proc_dir=str(proc_dir))

        assert len(results) == 1
        assert results[0].session_id_hint == "my-session-42"

    def test_find_claude_processes_no_session_id(self, tmp_path: Path) -> None:
        """Claude process without session ID flag should have empty session_id_hint."""
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        cmdline = "node\x00/path/@anthropic-ai/claude-code/cli.js"
        _create_proc_entry(proc_dir, pid=3333, cmdline=cmdline, cwd="/home/user/proj")

        results = find_claude_processes(proc_dir=str(proc_dir))

        assert len(results) == 1
        assert results[0].session_id_hint == ""

    def test_find_claude_processes_empty_proc(self, tmp_path: Path) -> None:
        """Empty /proc directory should return empty list."""
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        results = find_claude_processes(proc_dir=str(proc_dir))

        assert results == []


class TestParseIdeLocks:
    """Tests for parse_ide_locks function."""

    def test_parse_ide_locks_normal(self, tmp_path: Path) -> None:
        """Valid lock file with alive PID should return a RunningProcess."""
        claude_dir = tmp_path / ".claude"
        ide_dir = claude_dir / "ide"
        ide_dir.mkdir(parents=True)

        # Create a mock /proc with the PID alive
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()
        pid_dir = proc_dir / "4567"
        pid_dir.mkdir()
        (pid_dir / "stat").write_text("4567 (node) S 1 4567 4567")

        # Create lock file
        lock_data = {
            "pid": 4567,
            "workspaceFolders": ["/home/user/projects/myapp", "/home/user/projects/lib"],
        }
        (ide_dir / "4567.lock").write_text(json.dumps(lock_data))

        results = parse_ide_locks(claude_dir, proc_dir=str(proc_dir))

        assert len(results) == 1
        assert results[0].pid == 4567
        assert results[0].cwd == "/home/user/projects/myapp"
        assert results[0].session_id_hint == ""

    def test_parse_ide_locks_stale(self, tmp_path: Path) -> None:
        """Lock file with dead PID (no /proc entry) should be skipped."""
        claude_dir = tmp_path / ".claude"
        ide_dir = claude_dir / "ide"
        ide_dir.mkdir(parents=True)

        # Create a mock /proc WITHOUT the PID
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        # Create lock file referencing a dead PID
        lock_data = {
            "pid": 9999,
            "workspaceFolders": ["/home/user/projects/old"],
        }
        (ide_dir / "9999.lock").write_text(json.dumps(lock_data))

        results = parse_ide_locks(claude_dir, proc_dir=str(proc_dir))

        assert len(results) == 0

    def test_parse_ide_locks_malformed(self, tmp_path: Path) -> None:
        """Corrupt JSON in lock file should be skipped without error."""
        claude_dir = tmp_path / ".claude"
        ide_dir = claude_dir / "ide"
        ide_dir.mkdir(parents=True)

        # Create a malformed lock file
        (ide_dir / "bad.lock").write_text("this is not json{{{")

        # Create a valid lock file with alive PID
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()
        pid_dir = proc_dir / "1111"
        pid_dir.mkdir()
        (pid_dir / "stat").write_text("1111 (node) S 1 1111 1111")

        lock_data = {"pid": 1111, "workspaceFolders": ["/home/user/valid"]}
        (ide_dir / "1111.lock").write_text(json.dumps(lock_data))

        results = parse_ide_locks(claude_dir, proc_dir=str(proc_dir))

        # Should skip the malformed one but still find the valid one
        assert len(results) == 1
        assert results[0].pid == 1111

    def test_parse_ide_locks_no_directory(self, tmp_path: Path) -> None:
        """Missing ide/ directory should return empty list without error."""
        claude_dir = tmp_path / ".claude"
        # Deliberately not creating ide/ directory
        claude_dir.mkdir(parents=True)

        results = parse_ide_locks(claude_dir)

        assert results == []

    def test_parse_ide_locks_missing_pid_field(self, tmp_path: Path) -> None:
        """Lock file without pid field should be skipped."""
        claude_dir = tmp_path / ".claude"
        ide_dir = claude_dir / "ide"
        ide_dir.mkdir(parents=True)

        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        # Lock file missing pid field
        lock_data = {"workspaceFolders": ["/home/user/proj"]}
        (ide_dir / "nopid.lock").write_text(json.dumps(lock_data))

        results = parse_ide_locks(claude_dir, proc_dir=str(proc_dir))

        assert results == []

    def test_parse_ide_locks_empty_workspace_folders(self, tmp_path: Path) -> None:
        """Lock file with empty workspaceFolders should use empty cwd."""
        claude_dir = tmp_path / ".claude"
        ide_dir = claude_dir / "ide"
        ide_dir.mkdir(parents=True)

        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()
        pid_dir = proc_dir / "2222"
        pid_dir.mkdir()
        (pid_dir / "stat").write_text("2222 (node) S 1 2222 2222")

        lock_data = {"pid": 2222, "workspaceFolders": []}
        (ide_dir / "2222.lock").write_text(json.dumps(lock_data))

        results = parse_ide_locks(claude_dir, proc_dir=str(proc_dir))

        assert len(results) == 1
        assert results[0].pid == 2222
        assert results[0].cwd == ""


class TestIsProcessAlive:
    """Tests for is_process_alive function."""

    def test_is_process_alive_true(self, tmp_path: Path) -> None:
        """Existing PID with stat file should return True."""
        proc_dir = tmp_path / "proc"
        pid_dir = proc_dir / "12345"
        pid_dir.mkdir(parents=True)
        (pid_dir / "stat").write_text("12345 (node) S 1 12345 12345")

        assert is_process_alive(12345, proc_dir=str(proc_dir)) is True

    def test_is_process_alive_false(self, tmp_path: Path) -> None:
        """Non-existing PID (no /proc entry) should return False."""
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        assert is_process_alive(99999, proc_dir=str(proc_dir)) is False


class TestRunningProcessDataclass:
    """Tests for the RunningProcess dataclass."""

    def test_running_process_defaults(self) -> None:
        """RunningProcess should have correct default for session_id_hint."""
        proc = RunningProcess(pid=100, cwd="/tmp/work")
        assert proc.pid == 100
        assert proc.cwd == "/tmp/work"
        assert proc.session_id_hint == ""

    def test_running_process_with_session_id(self) -> None:
        """RunningProcess should store session_id_hint when provided."""
        proc = RunningProcess(pid=200, cwd="/home/user", session_id_hint="sess-abc")
        assert proc.session_id_hint == "sess-abc"


# ──────────────────────────────────────────────────────────
# T04: Session discovery + correlation tests
# ──────────────────────────────────────────────────────────


def _write_jsonl(filepath: Path, lines: list[dict]) -> None:
    """Helper to write a list of dicts as JSONL lines to a file."""
    with open(filepath, "w") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")


def _make_user_line(
    cwd: str,
    session_id: str,
    git_branch: str = "main",
    slug: str = "test-slug",
    uuid: str = "msg-u-1",
    timestamp: str = "2026-02-05T00:30:00.000Z",
) -> dict:
    """Build a realistic user JSONL line."""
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
    timestamp: str = "2026-02-05T00:30:05.000Z",
) -> dict:
    """Build a realistic assistant text JSONL line (triggers needs_input)."""
    return {
        "parentUuid": "msg-u-1",
        "isSidechain": False,
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "text", "text": "Here is the result."}],
        },
        "uuid": uuid,
        "timestamp": timestamp,
    }


def _make_assistant_tool_use_line(
    uuid: str = "msg-a-2",
    timestamp: str = "2026-02-05T00:30:05.000Z",
) -> dict:
    """Build a realistic assistant tool_use JSONL line (does NOT trigger needs_input)."""
    return {
        "parentUuid": "msg-u-1",
        "isSidechain": False,
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": "toolu_01ABC",
                    "name": "Write",
                    "input": {"file_path": "/tmp/test.py", "content": "pass"},
                }
            ],
        },
        "uuid": uuid,
        "timestamp": timestamp,
    }


class TestScanSessionFiles:
    """Tests for scan_session_files function."""

    def test_scan_session_files_normal(self, sample_claude_dir: Path) -> None:
        """2 projects, 3 sessions total — should find all 3."""
        results = scan_session_files(sample_claude_dir)

        assert len(results) == 3

        session_ids = {r["session_id"] for r in results}
        assert session_ids == {"session-aaa-111", "session-aaa-222", "session-bbb-111"}

        # Verify metadata was extracted
        for r in results:
            assert r["cwd"] != ""
            assert r["session_id"] != ""
            assert r["last_activity"] is not None

    def test_scan_session_files_empty(self, tmp_path: Path) -> None:
        """No projects directory — should return empty list."""
        claude_dir = tmp_path / ".claude"
        claude_dir.mkdir()
        # No projects dir at all

        results = scan_session_files(claude_dir)
        assert results == []

    def test_scan_session_files_no_jsonl(self, tmp_path: Path) -> None:
        """Project dir with no JSONL files — should return empty list."""
        claude_dir = tmp_path / ".claude"
        projects_dir = claude_dir / "projects"
        project_dir = projects_dir / "-home-user-proj"
        project_dir.mkdir(parents=True)

        # Only non-JSONL files
        (project_dir / "memory").mkdir()
        (project_dir / "notes.txt").write_text("hello")

        results = scan_session_files(claude_dir)
        assert results == []

    def test_scan_session_files_parse_error(self, tmp_path: Path) -> None:
        """JSONL file that fails to parse (no user message) should be skipped, not crash."""
        claude_dir = tmp_path / ".claude"
        projects_dir = claude_dir / "projects"
        project_dir = projects_dir / "-home-user-proj"
        project_dir.mkdir(parents=True)

        # Bad JSONL file — contains only garbage, no valid user message
        bad_file = project_dir / "bad-session.jsonl"
        bad_file.write_text("this is not json\n{}\n{\"type\": \"progress\"}\n")

        # Good JSONL file alongside it
        good_file = project_dir / "good-session.jsonl"
        _write_jsonl(good_file, [
            _make_user_line(
                cwd="/home/user/proj",
                session_id="good-session",
                slug="good-slug",
            ),
            _make_assistant_text_line(),
        ])

        results = scan_session_files(claude_dir)

        # Should only find the good session
        assert len(results) == 1
        assert results[0]["session_id"] == "good-session"


class TestDiscoverSessions:
    """Tests for discover_sessions function — correlation logic."""

    def _setup_session(
        self,
        tmp_path: Path,
        claude_dir: Path,
        session_id: str,
        cwd: str,
        git_branch: str = "main",
        slug: str = "test-slug",
        needs_input: bool = False,
    ) -> Path:
        """Helper to create a JSONL session file inside the proper projects structure."""
        # Derive project dir name from cwd (replace / with -)
        project_name = cwd.replace("/", "-")
        project_dir = claude_dir / "projects" / project_name
        project_dir.mkdir(parents=True, exist_ok=True)

        lines = [
            _make_user_line(
                cwd=cwd,
                session_id=session_id,
                git_branch=git_branch,
                slug=slug,
            ),
        ]
        if needs_input:
            lines.append(_make_assistant_text_line())
        else:
            lines.append(_make_assistant_tool_use_line())

        filepath = project_dir / f"{session_id}.jsonl"
        _write_jsonl(filepath, lines)
        return filepath

    def _setup_proc_claude(
        self,
        proc_dir: Path,
        pid: int,
        cwd: str,
    ) -> None:
        """Helper to create a mock /proc entry for a running Claude process."""
        pid_dir = proc_dir / str(pid)
        pid_dir.mkdir(parents=True, exist_ok=True)

        cmdline = f"node\x00/path/@anthropic-ai/claude-code/cli.js"
        (pid_dir / "cmdline").write_bytes(cmdline.encode("utf-8"))
        (pid_dir / "stat").write_text(f"{pid} (node) S 1 {pid} {pid}")

        # Create the cwd target directory so the symlink resolves
        cwd_path = Path(cwd)
        cwd_path.mkdir(parents=True, exist_ok=True)

        cwd_link = pid_dir / "cwd"
        if cwd_link.exists() or cwd_link.is_symlink():
            cwd_link.unlink()
        cwd_link.symlink_to(cwd)

    def test_discover_sessions_active(self, tmp_path: Path) -> None:
        """Session with matching running process, needs_input=False -> ACTIVE."""
        claude_dir = tmp_path / ".claude"
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        cwd = str(tmp_path / "projects" / "myapp")
        self._setup_session(tmp_path, claude_dir, "sess-1", cwd, needs_input=False)
        self._setup_proc_claude(proc_dir, pid=1000, cwd=cwd)

        sessions = discover_sessions(claude_dir, max_age_hours=9999, proc_dir=str(proc_dir))

        assert len(sessions) == 1
        assert sessions[0].session_id == "sess-1"
        assert sessions[0].status == SessionStatus.ACTIVE
        assert sessions[0].needs_input is False

    def test_discover_sessions_needs_input(self, tmp_path: Path) -> None:
        """Session with matching process, needs_input=True -> NEEDS_INPUT."""
        claude_dir = tmp_path / ".claude"
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        cwd = str(tmp_path / "projects" / "myapp")
        self._setup_session(tmp_path, claude_dir, "sess-2", cwd, needs_input=True)
        self._setup_proc_claude(proc_dir, pid=2000, cwd=cwd)

        sessions = discover_sessions(claude_dir, max_age_hours=9999, proc_dir=str(proc_dir))

        assert len(sessions) == 1
        assert sessions[0].session_id == "sess-2"
        assert sessions[0].status == SessionStatus.NEEDS_INPUT
        assert sessions[0].needs_input is True

    def test_discover_sessions_idle(self, tmp_path: Path) -> None:
        """Session with no matching process -> IDLE."""
        claude_dir = tmp_path / ".claude"
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        cwd = str(tmp_path / "projects" / "myapp")
        self._setup_session(tmp_path, claude_dir, "sess-3", cwd, needs_input=False)
        # No running process

        sessions = discover_sessions(claude_dir, max_age_hours=9999, proc_dir=str(proc_dir))

        assert len(sessions) == 1
        assert sessions[0].session_id == "sess-3"
        assert sessions[0].status == SessionStatus.IDLE

    def test_discover_sessions_max_age_filter(self, tmp_path: Path) -> None:
        """Old session (older than max_age_hours) should be filtered out."""
        claude_dir = tmp_path / ".claude"
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        cwd = str(tmp_path / "projects" / "myapp")
        filepath = self._setup_session(tmp_path, claude_dir, "sess-old", cwd)

        # Set the file modification time to 48 hours ago
        old_time = datetime.now(tz=timezone.utc).timestamp() - (48 * 3600)
        os.utime(filepath, (old_time, old_time))

        sessions = discover_sessions(claude_dir, max_age_hours=24, proc_dir=str(proc_dir))

        assert len(sessions) == 0

    def test_discover_sessions_multiple_workstations(self, tmp_path: Path) -> None:
        """Multiple sessions across different cwds, some active, some idle."""
        claude_dir = tmp_path / ".claude"
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        cwd_a = str(tmp_path / "projects" / "app-a")
        cwd_b = str(tmp_path / "projects" / "app-b")
        cwd_c = str(tmp_path / "projects" / "app-c")

        self._setup_session(tmp_path, claude_dir, "sess-a", cwd_a, needs_input=False)
        self._setup_session(tmp_path, claude_dir, "sess-b", cwd_b, needs_input=True)
        self._setup_session(tmp_path, claude_dir, "sess-c", cwd_c, needs_input=False)

        # Only app-a and app-b have running processes
        self._setup_proc_claude(proc_dir, pid=3001, cwd=cwd_a)
        self._setup_proc_claude(proc_dir, pid=3002, cwd=cwd_b)

        sessions = discover_sessions(claude_dir, max_age_hours=9999, proc_dir=str(proc_dir))

        assert len(sessions) == 3
        status_map = {s.session_id: s.status for s in sessions}
        assert status_map["sess-a"] == SessionStatus.ACTIVE
        assert status_map["sess-b"] == SessionStatus.NEEDS_INPUT
        assert status_map["sess-c"] == SessionStatus.IDLE

    def test_discover_sessions_symlink_resolution(self, tmp_path: Path) -> None:
        """CWD with symlinks should still match the process cwd after resolution."""
        claude_dir = tmp_path / ".claude"
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        # Create a real directory
        real_dir = tmp_path / "real_projects" / "myapp"
        real_dir.mkdir(parents=True)

        # Create a symlink to it
        symlink_dir = tmp_path / "symlinked_projects"
        symlink_dir.mkdir(parents=True)
        symlink_path = symlink_dir / "myapp"
        symlink_path.symlink_to(real_dir)

        # Session JSONL uses the symlink path as cwd
        cwd_in_jsonl = str(symlink_path)
        self._setup_session(tmp_path, claude_dir, "sess-sym", cwd_in_jsonl, needs_input=False)

        # Process is running with the real resolved path
        self._setup_proc_claude(proc_dir, pid=4000, cwd=str(real_dir))

        sessions = discover_sessions(claude_dir, max_age_hours=9999, proc_dir=str(proc_dir))

        assert len(sessions) == 1
        assert sessions[0].session_id == "sess-sym"
        assert sessions[0].status == SessionStatus.ACTIVE

    def test_discover_sessions_empty(self, tmp_path: Path) -> None:
        """No sessions found — empty claude dir returns empty list."""
        claude_dir = tmp_path / ".claude"
        claude_dir.mkdir()
        proc_dir = tmp_path / "proc"
        proc_dir.mkdir()

        sessions = discover_sessions(claude_dir, max_age_hours=9999, proc_dir=str(proc_dir))

        assert sessions == []
