"""Process detection for running Claude Code instances.

Scans /proc and parses IDE lock files to find active Claude Code processes.
Session correlation (matching processes to JSONL sessions) is handled separately in T04.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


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
