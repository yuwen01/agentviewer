"""Process and session discovery for running Claude Code instances.

Scans /proc and parses IDE lock files to find active Claude Code processes.
Scans the filesystem for JSONL session files and correlates them with running
processes to produce a list of SessionInfo objects.
"""

from __future__ import annotations

import json
import logging
import os
import socket
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from agentviewer.daemon.jsonl_parser import determine_needs_input, parse_session_metadata
from agentviewer.models import SessionInfo, SessionStatus

logger = logging.getLogger(__name__)


@dataclass
class RunningProcess:
    """Represents a detected running Claude Code process."""

    pid: int
    cwd: str
    session_id_hint: str = ""  # From cmdline args if available


def is_process_alive(pid: int, proc_dir: str = "/proc") -> bool:
    """Check if a process with the given PID is alive.

    Args:
        pid: The process ID to check.
        proc_dir: Path to the proc filesystem (allows mocking in tests).

    Returns:
        True if /proc/{pid}/stat exists, False otherwise.
    """
    try:
        stat_path = os.path.join(proc_dir, str(pid), "stat")
        return os.path.exists(stat_path)
    except (OSError, ValueError):
        return False


def _parse_cmdline(cmdline_bytes: bytes) -> list[str]:
    """Parse a /proc/{pid}/cmdline file's contents into argument list.

    /proc cmdline uses null bytes as separators between arguments.
    """
    # cmdline is null-separated
    text = cmdline_bytes.decode("utf-8", errors="replace")
    # Strip trailing null byte(s) and split
    return text.strip("\x00").split("\x00")


def _is_claude_process(args: list[str]) -> bool:
    """Check if the command line arguments indicate a Claude Code process."""
    cmdline_str = " ".join(args)
    return "claude-code/cli.js" in cmdline_str or "@anthropic-ai/claude-code" in cmdline_str


def _extract_session_id_hint(args: list[str]) -> str:
    """Extract session ID hint from --session-id or -s flags in command line args."""
    for i, arg in enumerate(args):
        # Handle --session-id VALUE or --session-id=VALUE
        if arg == "--session-id" and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith("--session-id="):
            return arg.split("=", 1)[1]
        # Handle -s VALUE
        if arg == "-s" and i + 1 < len(args):
            return args[i + 1]
    return ""


def find_claude_processes(proc_dir: str = "/proc") -> list[RunningProcess]:
    """Scan /proc for running Claude Code processes.

    Looks for processes whose cmdline contains "claude-code/cli.js" or
    "@anthropic-ai/claude-code". For each match, reads the process's cwd
    and parses command line arguments for session ID hints.

    Args:
        proc_dir: Path to the proc filesystem root. Defaults to "/proc".
                  Can be overridden for testing with a mock filesystem.

    Returns:
        List of RunningProcess instances for each detected Claude Code process.
    """
    results: list[RunningProcess] = []

    try:
        entries = os.listdir(proc_dir)
    except (OSError, PermissionError):
        return results

    for entry in entries:
        # Only look at numeric directories (PIDs)
        if not entry.isdigit():
            continue

        pid = int(entry)
        pid_dir = os.path.join(proc_dir, entry)

        try:
            # Read cmdline
            cmdline_path = os.path.join(pid_dir, "cmdline")
            with open(cmdline_path, "rb") as f:
                cmdline_bytes = f.read()

            if not cmdline_bytes:
                continue

            args = _parse_cmdline(cmdline_bytes)

            if not _is_claude_process(args):
                continue

            # Read cwd (symlink)
            cwd_path = os.path.join(pid_dir, "cwd")
            try:
                cwd = os.readlink(cwd_path)
            except (OSError, PermissionError):
                cwd = ""

            # Extract session ID hint from args
            session_id_hint = _extract_session_id_hint(args)

            results.append(
                RunningProcess(
                    pid=pid,
                    cwd=cwd,
                    session_id_hint=session_id_hint,
                )
            )

        except PermissionError:
            # Skip processes we don't have permission to read
            continue
        except FileNotFoundError:
            # Process died between listing and reading
            continue
        except ProcessLookupError:
            # Process died between listing and reading
            continue

    return results


def parse_ide_locks(claude_dir: Path, proc_dir: str = "/proc") -> list[RunningProcess]:
    """Parse IDE lock files to find running Claude Code instances.

    Reads all {claude_dir}/ide/*.lock files. Each lock file contains JSON
    with a pid and workspaceFolders. Only returns processes whose PIDs are
    still alive.

    Args:
        claude_dir: Path to the Claude data directory (e.g., ~/.claude).
        proc_dir: Path to the proc filesystem root. Defaults to "/proc".
                  Can be overridden for testing.

    Returns:
        List of RunningProcess instances for each alive IDE-locked process.
    """
    results: list[RunningProcess] = []
    ide_dir = claude_dir / "ide"

    try:
        lock_files = list(ide_dir.glob("*.lock"))
    except (OSError, FileNotFoundError):
        return results

    for lock_file in lock_files:
        try:
            text = lock_file.read_text(encoding="utf-8")
            data = json.loads(text)

            pid = data.get("pid")
            if pid is None or not isinstance(pid, int):
                continue

            workspace_folders = data.get("workspaceFolders", [])
            if not isinstance(workspace_folders, list):
                continue

            # Use first workspace folder as cwd
            cwd = workspace_folders[0] if workspace_folders else ""

            # Only include if PID is still alive
            if not is_process_alive(pid, proc_dir=proc_dir):
                continue

            results.append(
                RunningProcess(
                    pid=pid,
                    cwd=str(cwd),
                )
            )

        except (json.JSONDecodeError, ValueError, TypeError):
            # Malformed JSON or unexpected data types — skip
            continue
        except (OSError, PermissionError):
            # Can't read the lock file — skip
            continue

    return results


def scan_session_files(claude_dir: Path) -> list[dict]:
    """Scan the Claude projects directory for session JSONL files.

    Lists all directories in ``{claude_dir}/projects/``, then for each
    directory lists all ``*.jsonl`` files (not in subdirectories). For each
    JSONL file, extracts metadata (cwd, git_branch, slug) and the
    needs_input flag.

    Args:
        claude_dir: Path to the Claude data directory (e.g., ``~/.claude``).

    Returns:
        List of dicts, each containing:
        - ``session_id``: The filename without ``.jsonl``
        - ``cwd``: Working directory from the JSONL metadata
        - ``git_branch``: Git branch from the JSONL metadata
        - ``slug``: Human-readable session name
        - ``needs_input``: Whether the session is waiting for user input
        - ``last_activity``: File modification time as a datetime
        - ``filepath``: The Path to the JSONL file
    """
    results: list[dict] = []
    projects_dir = claude_dir / "projects"

    try:
        if not projects_dir.is_dir():
            return results
        project_dirs = [d for d in projects_dir.iterdir() if d.is_dir()]
    except (OSError, PermissionError):
        return results

    for project_dir in project_dirs:
        try:
            # Only list *.jsonl files directly in the project dir (not subdirectories)
            jsonl_files = [f for f in project_dir.iterdir() if f.is_file() and f.suffix == ".jsonl"]
        except (OSError, PermissionError):
            continue

        for jsonl_file in jsonl_files:
            try:
                session_id = jsonl_file.stem

                # Parse metadata from the first user message
                metadata = parse_session_metadata(jsonl_file)
                if not metadata:
                    logger.warning("Failed to parse metadata for session %s", session_id)
                    continue

                # Determine needs_input flag
                needs_input = determine_needs_input(jsonl_file)

                # Get file modification time
                stat = jsonl_file.stat()
                last_activity = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)

                results.append(
                    {
                        "session_id": session_id,
                        "cwd": metadata.get("cwd", ""),
                        "git_branch": metadata.get("git_branch", ""),
                        "slug": metadata.get("slug", ""),
                        "needs_input": needs_input,
                        "last_activity": last_activity,
                        "filepath": jsonl_file,
                    }
                )
            except Exception:
                # Individual session parse failures should not crash the whole scan
                logger.warning("Error scanning session file %s", jsonl_file, exc_info=True)
                continue

    return results


def discover_sessions(
    claude_dir: Path,
    max_age_hours: int = 24,
    proc_dir: str = "/proc",
) -> list[SessionInfo]:
    """Discover all Claude Code sessions and correlate with running processes.

    Combines filesystem scanning (JSONL session files) with process detection
    (/proc scan + IDE lock files) to produce a complete list of SessionInfo
    objects with correct status.

    Args:
        claude_dir: Path to the Claude data directory (e.g., ``~/.claude``).
        max_age_hours: Ignore sessions with last_activity older than this many hours.
        proc_dir: Path to the proc filesystem root (for testing).

    Returns:
        List of :class:`SessionInfo` objects, one per discovered session.
        Sessions older than ``max_age_hours`` are excluded.
    """
    # 1. Scan filesystem for session files
    session_data = scan_session_files(claude_dir)

    # 2. Get running processes from /proc and IDE locks
    proc_processes = find_claude_processes(proc_dir=proc_dir)
    ide_processes = parse_ide_locks(claude_dir, proc_dir=proc_dir)

    # Combine and deduplicate by PID
    all_processes: dict[int, RunningProcess] = {}
    for proc in proc_processes + ide_processes:
        if proc.pid not in all_processes:
            all_processes[proc.pid] = proc

    # Build a set of resolved cwds from running processes for fast lookup
    process_cwds: set[str] = set()
    for proc in all_processes.values():
        if proc.cwd:
            try:
                resolved = os.path.realpath(proc.cwd)
                process_cwds.add(resolved)
            except (OSError, ValueError):
                process_cwds.add(proc.cwd)

    # 3. Filter by max_age_hours and determine status
    now = datetime.now(tz=timezone.utc)
    hostname = socket.gethostname()
    sessions: list[SessionInfo] = []

    for data in session_data:
        last_activity = data["last_activity"]

        # Filter out old sessions
        age_hours = (now - last_activity).total_seconds() / 3600
        if age_hours > max_age_hours:
            continue

        # Determine status by matching cwd to running processes
        session_cwd = data.get("cwd", "")
        try:
            resolved_session_cwd = os.path.realpath(session_cwd) if session_cwd else ""
        except (OSError, ValueError):
            resolved_session_cwd = session_cwd

        has_matching_process = resolved_session_cwd in process_cwds if resolved_session_cwd else False

        if has_matching_process:
            if data["needs_input"]:
                status = SessionStatus.NEEDS_INPUT
            else:
                status = SessionStatus.ACTIVE
        else:
            status = SessionStatus.IDLE

        sessions.append(
            SessionInfo(
                session_id=data["session_id"],
                hostname=hostname,
                worktree_path=session_cwd,
                git_branch=data.get("git_branch", ""),
                status=status,
                needs_input=data["needs_input"],
                last_activity=last_activity,
                slug=data.get("slug", ""),
            )
        )

    return sessions
