from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class SessionStatus(str, Enum):
    """Status of a Claude Code session."""

    ACTIVE = "active"
    NEEDS_INPUT = "needs_input"
    IDLE = "idle"


class MessageRole(str, Enum):
    """Role of a message in the conversation."""

    USER = "user"
    ASSISTANT = "assistant"


class SessionMessage(BaseModel):
    """A simplified message from the JSONL session log."""

    role: MessageRole
    content_type: str  # "text", "tool_use", "tool_result", "thinking"
    text: str = ""
    timestamp: datetime
    uuid: str


class DiffSummary(BaseModel):
    """Summary of git diff for a session's worktree."""

    files_changed: int = 0
    insertions: int = 0
    deletions: int = 0
    raw_diff: str = ""


class SessionInfo(BaseModel):
    """Complete information about a single Claude Code session."""

    session_id: str
    hostname: str
    worktree_path: str
    git_branch: str = ""
    status: SessionStatus
    needs_input: bool = False
    diff: DiffSummary = Field(default_factory=DiffSummary)
    recent_messages: list[SessionMessage] = Field(default_factory=list)
    last_activity: datetime | None = None
    slug: str = ""
    windsurf_link: str = ""


class WorkstationReport(BaseModel):
    """Report from a single daemon (one workstation)."""

    hostname: str
    sessions: list[SessionInfo]
    timestamp: datetime
    daemon_version: str = "0.1.0"


class DaemonHealthResponse(BaseModel):
    """Health check response from daemon."""

    hostname: str
    status: str = "ok"
    session_count: int = 0
    version: str = "0.1.0"
