# AgentViewer — Technical Specification

## 1. Overview

AgentViewer is a multi-workstation Claude Code session monitoring system. It consists of two components:

1. **Daemon**: A lightweight Python HTTP server that runs on each Linux workstation (as a Docker container). It discovers active Claude Code sessions, parses their state, and exposes session data via a REST API.
2. **Dashboard**: A web application (FastAPI + HTMX) that runs on the user's Mac. It polls all daemons over Tailscale and presents a unified view of all Claude Code sessions across all workstations.

### Key Features
- See all active Claude Code sessions across all workstations in one place
- Instantly identify sessions that need user input (prominent visual indicator)
- View git diff (all uncommitted changes) per session, with syntax highlighting
- One-click Windsurf SSH Remote link to jump into any session
- See workstation hostname, full worktree path, and git branch per session

## 2. Architecture

```
┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐
│   Linux WS 1     │   │   Linux WS 2     │   │   Linux WS N     │
│  ┌────────────┐  │   │  ┌────────────┐  │   │  ┌────────────┐  │
│  │   Daemon   │  │   │  │   Daemon   │  │   │  │   Daemon   │  │
│  │  :7420     │  │   │  │  :7420     │  │   │  │  :7420     │  │
│  └─────┬──────┘  │   │  └─────┬──────┘  │   │  └─────┬──────┘  │
│        │         │   │        │         │   │        │         │
│  ~/.claude/      │   │  ~/.claude/      │   │  ~/.claude/      │
│  /repo/paths/    │   │  /repo/paths/    │   │  /repo/paths/    │
└────────┬─────────┘   └────────┬─────────┘   └────────┬─────────┘
         │    Tailscale VPN     │                       │
         └──────────┬───────────┘───────────────────────┘
                    │
              HTTP GET /sessions (every 30 seconds)
                    │
            ┌───────▼────────┐
            │   Mac (User)   │
            │  ┌──────────┐  │
            │  │ Dashboard │  │
            │  │  :7421    │  │
            │  └──────────┘  │
            │   Browser UI   │
            └────────────────┘
```

### Communication Model
- **Pull-based**: The Mac dashboard polls each daemon over Tailscale every 30 seconds.
- **No authentication**: Tailscale network membership is the trust boundary.
- **Fixed port**: All daemons listen on port 7420.

## 3. Tech Stack

| Component | Technology |
|-----------|-----------|
| Language | Python 3.12+ |
| Package manager | uv |
| Daemon framework | FastAPI |
| Dashboard framework | FastAPI + Jinja2 + HTMX |
| Diff highlighting | Pygments |
| HTTP client | httpx (async) |
| Config format | YAML (PyYAML) |
| Validation | Pydantic v2 |
| Daemon deployment | Docker |
| Testing | pytest + pytest-asyncio + respx |

## 4. Project Structure

```
agentviewer/
├── pyproject.toml                   # uv project: single package, two entry points
├── Dockerfile                       # Daemon Docker image
├── docker-compose.yml               # Example daemon deployment
├── .dockerignore
├── config.example.yaml              # Example dashboard config
│
├── src/
│   └── agentviewer/
│       ├── __init__.py
│       ├── models.py                # Shared Pydantic models
│       │
│       ├── daemon/
│       │   ├── __init__.py
│       │   ├── app.py               # FastAPI app (endpoints)
│       │   ├── config.py            # Env-var based configuration
│       │   ├── discovery.py         # Session discovery (filesystem + process)
│       │   ├── jsonl_parser.py      # JSONL tail-reading, metadata, needs-input
│       │   └── git_ops.py           # Git diff, branch detection
│       │
│       └── dashboard/
│           ├── __init__.py
│           ├── app.py               # FastAPI app (pages + HTMX partials)
│           ├── config.py            # YAML config loader
│           ├── poller.py            # Async daemon polling
│           ├── static/
│           │   └── style.css        # Dashboard CSS
│           └── templates/
│               ├── base.html        # Base layout (includes HTMX CDN)
│               ├── index.html       # Main page
│               └── partials/
│                   ├── session_list.html    # All session cards
│                   ├── session_card.html    # Single session card
│                   ├── diff_summary.html    # Collapsed diff stats
│                   └── diff_full.html       # Expanded syntax-highlighted diff
│
├── tests/
│   ├── conftest.py                  # Shared fixtures
│   ├── unit/
│   │   ├── test_models.py           # 8+ tests
│   │   ├── test_jsonl_parser.py     # 15+ tests
│   │   ├── test_discovery.py        # 12+ tests (process) + 10+ (correlation)
│   │   ├── test_git_ops.py          # 10+ tests
│   │   ├── test_daemon_api.py       # 8+ tests
│   │   ├── test_dashboard_config.py # 6+ tests
│   │   ├── test_dashboard_poller.py # 10+ tests
│   │   └── test_dashboard_api.py    # 8+ tests
│   └── integration/
│       ├── test_daemon_integration.py
│       └── test_dashboard_integration.py
│
├── scripts/
│   ├── run_daemon.py                # uvicorn entry point for daemon
│   └── run_dashboard.py             # uvicorn entry point for dashboard
│
├── docs/
│   ├── spec.md                      # This file
│   └── tickets/                     # Individual ticket files
│
└── manager/
    └── prompt.md                    # Manager Claude prompt
```

## 5. Data Models

All models live in `src/agentviewer/models.py` and are shared between daemon and dashboard.

```python
from __future__ import annotations
from pydantic import BaseModel, Field
from datetime import datetime
from enum import Enum


class SessionStatus(str, Enum):
    """Status of a Claude Code session."""
    ACTIVE = "active"           # Process running, assistant generating or executing tools
    NEEDS_INPUT = "needs_input" # Process running, last message is assistant text (waiting)
    IDLE = "idle"               # No running process, session file exists but stale


class MessageRole(str, Enum):
    """Role of a message in the conversation."""
    USER = "user"
    ASSISTANT = "assistant"


class SessionMessage(BaseModel):
    """A simplified message from the JSONL session log."""
    role: MessageRole
    content_type: str           # "text", "tool_use", "tool_result", "thinking"
    text: str = ""              # Content text (truncated for large outputs)
    timestamp: datetime
    uuid: str


class DiffSummary(BaseModel):
    """Summary of git diff for a session's worktree."""
    files_changed: int = 0
    insertions: int = 0
    deletions: int = 0
    raw_diff: str = ""          # Full unified diff text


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
    slug: str = ""              # Human-readable session name (e.g., "humble-giggling-piglet")
    windsurf_link: str = ""     # Computed on dashboard side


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
```

## 6. Daemon API

Base URL: `http://{workstation_tailscale_ip}:7420`

### `GET /health`

Health check endpoint.

**Response**: `DaemonHealthResponse`
```json
{
  "hostname": "linux-ws-1",
  "status": "ok",
  "session_count": 3,
  "version": "0.1.0"
}
```

### `GET /sessions`

Returns all active/recent Claude Code sessions on this workstation.

**Response**: `WorkstationReport`
```json
{
  "hostname": "linux-ws-1",
  "timestamp": "2026-02-05T01:00:00Z",
  "daemon_version": "0.1.0",
  "sessions": [
    {
      "session_id": "0695cd86-6f78-4bd1-a079-6d043bbb7f9b",
      "hostname": "linux-ws-1",
      "worktree_path": "/home/yuwen/projects/myapp",
      "git_branch": "feature/auth",
      "status": "needs_input",
      "needs_input": true,
      "diff": {
        "files_changed": 3,
        "insertions": 45,
        "deletions": 12,
        "raw_diff": ""
      },
      "recent_messages": [
        {
          "role": "assistant",
          "content_type": "text",
          "text": "I've implemented the authentication middleware...",
          "timestamp": "2026-02-05T00:55:30Z",
          "uuid": "msg-abc123"
        }
      ],
      "last_activity": "2026-02-05T00:55:30Z",
      "slug": "humble-giggling-piglet",
      "windsurf_link": ""
    }
  ]
}
```

Note: `raw_diff` is empty in the `/sessions` response to keep payloads small. Use the per-session diff endpoint for full diff content.

### `GET /sessions/{session_id}/diff`

Returns the full git diff for a specific session's worktree.

**Response**: `DiffSummary`
```json
{
  "files_changed": 3,
  "insertions": 45,
  "deletions": 12,
  "raw_diff": "diff --git a/src/auth.py b/src/auth.py\n..."
}
```

## 7. Session Discovery Algorithm

### 7.1 Filesystem Scan

Claude Code stores session data in `~/.claude/projects/`. Each project directory name is derived from the absolute path of the project (with `/` replaced by `-`).

**Directory structure**:
```
~/.claude/projects/
├── -home-yuwen-projects-myapp/
│   ├── abc123.jsonl              # Session conversation
│   ├── def456.jsonl              # Another session
│   └── memory/                   # Project memory (ignore)
├── -home-yuwen-projects-webapp/
│   └── ghi789.jsonl
```

**Algorithm**:
1. List all directories in `~/.claude/projects/`
2. For each directory, list all `*.jsonl` files (exclude files in subdirectories like `subagents/`)
3. For each JSONL file, the session_id is the filename without `.jsonl`
4. Extract metadata from the JSONL (see Section 8)

### 7.2 Process Detection

Claude Code runs as a Node.js process. Detection methods:

1. **`/proc` scan**: Read `/proc/{pid}/cmdline` for all processes. Look for processes containing `claude-code/cli.js` or `@anthropic-ai/claude-code`. Read `/proc/{pid}/cwd` for working directory.
2. **IDE lock files**: Read `~/.claude/ide/{pid}.lock` files. Each contains JSON: `{"pid": N, "workspaceFolders": [...]}`. Check if PID is still alive via `/proc/{pid}/stat`.

**Output**: List of `RunningProcess(pid, cwd, session_id_hint)`

### 7.3 Correlation

Match sessions to processes:

| Session has JSONL | Process running with matching cwd | Status |
|---|---|---|
| Yes | Yes, needs-input=true | `NEEDS_INPUT` |
| Yes | Yes, needs-input=false | `ACTIVE` |
| Yes | No | `IDLE` |

Sessions with `last_activity` older than 24 hours (configurable) are excluded entirely.

## 8. JSONL Parsing

### 8.1 File Format

Each line in a session JSONL file is a JSON object. Relevant line types:

**User message**:
```json
{
  "type": "user",
  "message": {"role": "user", "content": "implement auth middleware"},
  "cwd": "/home/yuwen/projects/myapp",
  "sessionId": "0695cd86-...",
  "gitBranch": "feature/auth",
  "slug": "humble-giggling-piglet",
  "uuid": "msg-abc123",
  "timestamp": "2026-02-05T00:44:24.874Z"
}
```

**Assistant message** (one line per content block):
```json
{
  "type": "assistant",
  "message": {"role": "assistant", "content": [{"type": "text", "text": "I'll implement..."}]},
  "uuid": "msg-def456",
  "timestamp": "2026-02-05T00:44:30.274Z"
}
```

```json
{
  "type": "assistant",
  "message": {"role": "assistant", "content": [{"type": "tool_use", "name": "Write", "input": {...}}]},
  "uuid": "msg-def456",
  "timestamp": "2026-02-05T00:44:31.000Z"
}
```

**Progress** (subagent updates):
```json
{
  "type": "progress",
  "content": {"agentId": "abc", "status": "running"},
  "timestamp": "2026-02-05T00:44:32.000Z"
}
```

**File history snapshot** (ignore):
```json
{
  "type": "file-history-snapshot",
  ...
}
```

### 8.2 Efficient Tail Reading

Session JSONL files can be very large (100+ MB). We MUST NOT read the entire file. Instead:

```python
def tail_jsonl(filepath: Path, n_lines: int = 200) -> list[str]:
    """Read the last n_lines from a JSONL file by seeking from the end."""
    with open(filepath, 'rb') as f:
        f.seek(0, 2)  # Seek to end
        file_size = f.tell()
        chunk_size = min(8192, file_size)
        lines = []
        position = file_size
        while len(lines) <= n_lines and position > 0:
            position = max(0, position - chunk_size)
            f.seek(position)
            chunk = f.read(min(chunk_size, file_size - position))
            lines = chunk.decode('utf-8', errors='replace').split('\n') + lines
        return lines[-n_lines:]
```

### 8.3 Metadata Extraction

Extract from the first `type: "user"` line in the file:
- `cwd` → worktree path
- `sessionId` → session ID (should match filename)
- `gitBranch` → branch at session start
- `slug` → human-readable session name

Cache this per session_id (it won't change within a session).

### 8.4 Needs-Input Detection

1. Read the last ~200 lines of the JSONL
2. Filter to `type: "user"` and `type: "assistant"` lines
3. Group assistant lines by message UUID (multiple content blocks per message)
4. Find the last message group by timestamp
5. Determine needs_input:

```
IF last message role == "user":
    → ACTIVE (assistant is generating)
ELIF last message role == "assistant":
    IF last content block type == "tool_use":
        → ACTIVE (tool is executing)
    ELIF last content block type == "text":
        IF recent progress lines exist (within last 60s):
            → ACTIVE (subagent is running)
        ELSE:
            → NEEDS_INPUT (waiting for user)
```

## 9. Git Operations

For each session's `worktree_path`:

### Branch Detection
```bash
git -C {worktree_path} rev-parse --abbrev-ref HEAD
```

### Diff Summary (for session list)
```bash
git -C {worktree_path} diff HEAD --stat
```
Parse output to extract files_changed, insertions, deletions.

### Full Diff (on demand)
```bash
git -C {worktree_path} diff HEAD
```
Return as `raw_diff` string.

### Error Handling
- Non-git directory: return empty DiffSummary
- No commits yet: use `git diff` (no HEAD)
- Detached HEAD: use `git diff HEAD`
- Path doesn't exist: return empty DiffSummary
- Timeout (5 seconds): return empty DiffSummary with error logged
- All subprocess calls use `subprocess.run(timeout=5)`

## 10. Dashboard

### 10.1 Configuration (YAML)

```yaml
# config.yaml
workstations:
  - hostname: linux-ws-1       # Display name + Windsurf SSH host
    address: 100.64.0.1        # Tailscale IP or hostname
    port: 7420                 # Optional, defaults to 7420
  - hostname: linux-ws-2
    address: 100.64.0.2

poll_interval_seconds: 30      # Optional, defaults to 30
dashboard_port: 7421           # Optional, defaults to 7421
```

Config path: env var `AGENTVIEWER_CONFIG` or `./config.yaml` by default.

### 10.2 Polling

The `DaemonPoller` class:
- Runs as a background asyncio task
- Every `poll_interval_seconds`, polls all daemons concurrently via `asyncio.gather`
- Uses `httpx.AsyncClient` with a 5-second timeout per request
- Stores latest `WorkstationReport` per workstation in memory
- Handles partial failures: if one daemon is down, other results still display
- Enriches each session with `windsurf_link`: `windsurf://vscode-remote/ssh-remote+{hostname}/{worktree_path}`

### 10.3 HTMX Frontend

**Main page** (`GET /`):
- Serves `index.html` with HTMX loaded from CDN
- Contains a `div#session-list` with `hx-get="/api/sessions"` and `hx-trigger="load, every 30s"`

**Session list partial** (`GET /api/sessions`):
- Returns HTML fragment with all session cards
- Sorted: NEEDS_INPUT first, then ACTIVE, then IDLE
- Groups by workstation

**Session card**:
- Status badge: "NEEDS INPUT" (pulsing red), "ACTIVE" (green), "IDLE" (gray)
- Workstation hostname
- Full worktree path
- Git branch name
- Windsurf link (clickable)
- Diff summary (files changed, +N/-N) — click to expand

**Diff expand** (`GET /api/sessions/{hostname}/{session_id}/diff`):
- Fetches full diff from the appropriate daemon
- Returns syntax-highlighted HTML using Pygments `DiffLexer` + `HtmlFormatter`
- Injected into the card via `hx-swap="innerHTML"`

### 10.4 CSS Design

- Card-based layout with subtle borders
- "NEEDS INPUT" badge: red/orange background, CSS pulse animation
- "ACTIVE" badge: green
- "IDLE" badge: gray
- Monospace font for paths, branches, diffs
- Responsive: works on any screen width
- Diff highlighting via Pygments CSS classes

## 11. Daemon Configuration

Via environment variables (for Docker):

| Env Var | Default | Description |
|---------|---------|-------------|
| `AGENTVIEWER_PORT` | `7420` | HTTP API port |
| `AGENTVIEWER_CLAUDE_DIR` | `~/.claude` | Path to Claude data directory |
| `AGENTVIEWER_MAX_AGE_HOURS` | `24` | Ignore sessions older than this |
| `HOSTNAME` | system hostname | Reported hostname |

## 12. Docker Deployment

### Dockerfile
- Multi-stage build: builder stage with uv, runtime stage with slim Python
- Installs `git` in runtime stage (needed for diff operations)
- Runs as non-root user
- Exposes port 7420

### Volumes (read-only)
- `~/.claude:/home/app/.claude:ro` — Claude session data
- Git worktree directories must be mounted individually per workstation

### docker-compose.yml (example)
```yaml
services:
  agentviewer-daemon:
    build: .
    ports:
      - "7420:7420"
    volumes:
      - ~/.claude:/home/app/.claude:ro
      - /home/yuwen/projects:/home/yuwen/projects:ro
    environment:
      - HOSTNAME=linux-ws-1
    restart: unless-stopped
```

## 13. Windsurf Link Format

Generated on the dashboard side:
```
windsurf://vscode-remote/ssh-remote+{hostname}/{worktree_path}
```

Where:
- `{hostname}` is from the dashboard config (the SSH host alias)
- `{worktree_path}` is the absolute path from the daemon's session data

Example:
```
windsurf://vscode-remote/ssh-remote+linux-ws-1/home/yuwen/projects/myapp
```

## 14. Testing Strategy

### Unit Tests (~77 tests)

| Module | Tests | Key Scenarios |
|--------|-------|---------------|
| models.py | 8 | Instantiation, serialization, enum values, defaults |
| jsonl_parser.py | 15 | Tail reading, metadata, needs-input (6 scenarios), dedup, corrupt data, empty files |
| discovery.py | 20 | Process scan, IDE locks, filesystem scan, correlation, stale filtering |
| git_ops.py | 10 | Branch, diff parsing, --stat, errors, timeout, detached HEAD |
| daemon/app.py | 8 | Each endpoint, error responses, empty state |
| dashboard/config.py | 6 | Valid YAML, defaults, missing file, invalid data |
| dashboard/poller.py | 10 | Poll success, timeout, partial failure, windsurf enrichment |
| dashboard/app.py | 8 | Pages, partials, HTMX headers, diff expand, empty state |

### Integration Tests (~5 tests)

1. Daemon e2e with temp `~/.claude` directory and sample JSONL files
2. Dashboard e2e with mock daemon
3. Needs-input detection across multiple scenarios
4. Git diff with a real temporary git repository
5. Error resilience when one daemon is unreachable

### Test Fixtures

`tests/conftest.py` provides:
- Realistic JSONL data matching Claude Code's actual format
- Temp directory structures mimicking `~/.claude/projects/`
- Mock `/proc` filesystem entries
- Temp git repositories with uncommitted changes
