"""FastAPI application for the AgentViewer daemon.

Exposes health, session listing, and per-session diff endpoints.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException

from agentviewer.daemon.config import DaemonConfig
from agentviewer.daemon.discovery import discover_sessions
from agentviewer.daemon.git_ops import get_git_branch, get_git_diff, get_git_diff_summary
from agentviewer.models import DaemonHealthResponse, DiffSummary, SessionInfo, WorkstationReport

logger = logging.getLogger(__name__)

config = DaemonConfig()
app = FastAPI(title="AgentViewer Daemon", version="0.1.0")


def _resolve_claude_dir() -> Path:
    """Resolve the configured claude_dir, expanding ``~``."""
    return Path(config.claude_dir).expanduser()


def _discover() -> list[SessionInfo]:
    """Run session discovery, returning empty list on any error."""
    try:
        claude_dir = _resolve_claude_dir()
        return discover_sessions(claude_dir, max_age_hours=config.max_age_hours)
    except Exception:
        logger.exception("Error during session discovery")
        return []


@app.get("/health", response_model=DaemonHealthResponse)
async def health() -> DaemonHealthResponse:
    """Health check endpoint."""
    sessions = _discover()
    return DaemonHealthResponse(
        hostname=config.hostname,
        status="ok",
        session_count=len(sessions),
        version="0.1.0",
    )


@app.get("/sessions", response_model=WorkstationReport)
async def sessions() -> WorkstationReport:
    """Return all active/recent Claude Code sessions on this workstation."""
    discovered = _discover()

    # Enrich each session with current git info
    for session in discovered:
        try:
            branch = get_git_branch(session.worktree_path)
            if branch:
                session.git_branch = branch
        except Exception:
            logger.warning("Failed to get git branch for %s", session.worktree_path)

        try:
            diff_summary = get_git_diff_summary(session.worktree_path)
            session.diff = diff_summary  # raw_diff is empty in summary
        except Exception:
            logger.warning("Failed to get git diff summary for %s", session.worktree_path)

    return WorkstationReport(
        hostname=config.hostname,
        sessions=discovered,
        timestamp=datetime.now(tz=timezone.utc),
        daemon_version="0.1.0",
    )


@app.get("/sessions/{session_id}/diff", response_model=DiffSummary)
async def session_diff(session_id: str) -> DiffSummary:
    """Return the full git diff for a specific session's worktree."""
    discovered = _discover()

    for session in discovered:
        if session.session_id == session_id:
            try:
                return get_git_diff(session.worktree_path)
            except Exception:
                logger.warning("Failed to get git diff for session %s", session_id)
                return DiffSummary()

    raise HTTPException(status_code=404, detail="Session not found")
