# T01: Project Scaffolding + Shared Models

## Summary
Set up the Python project with uv, create the package structure, implement all shared Pydantic models, and create test fixtures.

## Scope
**Files to create**:
- `pyproject.toml`
- `src/agentviewer/__init__.py`
- `src/agentviewer/models.py`
- `src/agentviewer/daemon/__init__.py`
- `src/agentviewer/dashboard/__init__.py`
- `tests/__init__.py`
- `tests/conftest.py`
- `tests/unit/__init__.py`
- `tests/unit/test_models.py`
- `tests/integration/__init__.py`

## Dependencies
None — this is the first ticket.

## Detailed Requirements

### pyproject.toml
- Project name: `agentviewer`
- Python: `>=3.12`
- Build system: use uv/hatchling
- Dependencies: `fastapi>=0.115`, `uvicorn[standard]>=0.34`, `httpx>=0.28`, `pyyaml>=6.0`, `jinja2>=3.1`, `pygments>=2.18`, `pydantic>=2.10`
- Dev dependencies group: `pytest>=8.0`, `pytest-asyncio>=0.24`, `pytest-cov>=6.0`, `respx>=0.22`, `httpx>=0.28`

### models.py
Implement these Pydantic v2 models exactly:

```python
from __future__ import annotations
from pydantic import BaseModel, Field
from datetime import datetime
from enum import Enum

class SessionStatus(str, Enum):
    ACTIVE = "active"
    NEEDS_INPUT = "needs_input"
    IDLE = "idle"

class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"

class SessionMessage(BaseModel):
    role: MessageRole
    content_type: str       # "text", "tool_use", "tool_result", "thinking"
    text: str = ""
    timestamp: datetime
    uuid: str

class DiffSummary(BaseModel):
    files_changed: int = 0
    insertions: int = 0
    deletions: int = 0
    raw_diff: str = ""

class SessionInfo(BaseModel):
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
    hostname: str
    sessions: list[SessionInfo]
    timestamp: datetime
    daemon_version: str = "0.1.0"

class DaemonHealthResponse(BaseModel):
    hostname: str
    status: str = "ok"
    session_count: int = 0
    version: str = "0.1.0"
```

### tests/conftest.py
Create fixtures providing:
- `sample_user_message_dict()` — a realistic JSONL user message line as dict
- `sample_assistant_text_dict()` — assistant message with text content block
- `sample_assistant_tool_use_dict()` — assistant message with tool_use content block
- `sample_progress_dict()` — progress line
- `sample_session_jsonl(tmp_path)` — creates a complete JSONL file with a realistic conversation (user, assistant text, user, assistant tool_use, assistant text)
- `sample_claude_dir(tmp_path)` — creates a ~/.claude-like directory with 2 project dirs, each with 1-2 session JSONL files
- `sample_git_repo(tmp_path)` — creates a git repo with a committed file and an uncommitted modification

Use realistic data matching Claude Code's actual JSONL format:
```json
{"parentUuid":"...","isSidechain":false,"cwd":"/path/to/project","sessionId":"uuid","version":"2.1.31","gitBranch":"main","slug":"funny-name","type":"user","message":{"role":"user","content":"..."},"uuid":"msg-uuid","timestamp":"2026-02-05T00:44:24.874Z"}
```

### tests/unit/test_models.py
Write at least 8 tests:
1. test_session_status_enum_values
2. test_message_role_enum_values
3. test_session_message_creation
4. test_diff_summary_defaults
5. test_session_info_minimal
6. test_session_info_full
7. test_workstation_report_serialization
8. test_daemon_health_response_defaults

## Acceptance Criteria
- `uv sync` installs all dependencies without errors
- `uv run pytest tests/unit/test_models.py` passes all 8+ tests
- All Pydantic models can be instantiated and serialized to JSON
- conftest.py fixtures are usable by other test files
