# AgentViewer

Multi-workstation Claude Code session monitoring system.

## Overview

AgentViewer lets you see all active Claude Code sessions across multiple Linux workstations from a single web dashboard. It consists of two components: a lightweight **daemon** that runs on each workstation (as a Docker container), and a **dashboard** web application that runs on your Mac. The daemon discovers active Claude Code sessions by scanning `~/.claude/projects/`, parses JSONL conversation logs, detects running processes, and exposes session data via a REST API.

The dashboard polls all configured daemons over your Tailscale VPN network every 30 seconds and presents a unified view. Sessions that need user input are prominently highlighted with a pulsing red badge, making it easy to see at a glance which Claude agents are waiting on you. Each session card shows the workstation hostname, worktree path, git branch, uncommitted diff stats, and a one-click Windsurf SSH Remote link to jump directly into the session.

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

## Quick Start

### Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) package manager
- Tailscale VPN connecting your workstations and dashboard machine
- Docker (optional, for containerized daemon deployment)

### Dashboard Setup

1. Clone the repository:

   ```bash
   git clone https://github.com/your-org/agentviewer.git
   cd agentviewer
   ```

2. Install dependencies:

   ```bash
   uv sync
   ```

3. Create your configuration file:

   ```bash
   cp config.example.yaml config.yaml
   ```

   Edit `config.yaml` to list your workstations (see [Configuration](#configuration) below).

4. Run the dashboard:

   ```bash
   uv run python scripts/run_dashboard.py
   ```

   Open `http://localhost:7421` in your browser.

### Daemon Setup

On each Linux workstation, run the daemon either directly or via Docker.

#### Option A: Direct (recommended)

1. Clone the repo and install dependencies on the workstation:

   ```bash
   git clone https://github.com/your-org/agentviewer.git
   cd agentviewer
   uv sync
   ```

2. Start the daemon:

   ```bash
   uv run python scripts/run_daemon.py
   ```

   To run it in the background:

   ```bash
   nohup uv run python scripts/run_daemon.py > /tmp/agentviewer-daemon.log 2>&1 &
   ```

   The daemon starts on port 7420 and discovers sessions from `~/.claude/projects/`.

#### Option B: Docker

1. Build the image:

   ```bash
   docker build -t agentviewer-daemon .
   ```

2. Run with docker-compose (edit `docker-compose.yml` to match your workstation):

   ```bash
   docker compose up -d
   ```

   Or run directly:

   ```bash
   docker run -d \
     --name agentviewer-daemon \
     -p 7420:7420 \
     -v ~/.claude:/home/app/.claude:ro \
     -v /home/$USER/projects:/home/$USER/projects:ro \
     -e HOSTNAME=$(hostname) \
     -e AGENTVIEWER_CLAUDE_DIR=/home/app/.claude \
     --restart unless-stopped \
     agentviewer-daemon
   ```

   Mount all directories containing your git worktrees as read-only volumes so the daemon can compute diffs.

## Configuration

### Dashboard Configuration (`config.yaml`)

```yaml
workstations:
  - hostname: linux-ws-1       # Display name and Windsurf SSH host
    address: 100.64.0.1        # Tailscale IP or DNS name
    # port: 7420               # Optional, defaults to 7420

  - hostname: linux-ws-2
    address: 100.64.0.2

# How often to poll daemons (seconds). Default: 30
# poll_interval_seconds: 30

# Dashboard HTTP port. Default: 7421
# dashboard_port: 7421

# How to open Windsurf from the dashboard:
# - "url": use windsurf:// URL scheme (default)
# - "reuse_window": call local `surf --reuse-window` (reuses existing window)
# windsurf_open_mode: "url"

# Windsurf link template. Available fields:
# - {hostname}: workstation hostname (SSH alias)
# - {path}: worktree path without leading slash
# - {worktree_path}: original worktree path
# - {session_id}: session identifier
# Default:
# windsurf://vscode-remote/ssh-remote+{hostname}/{path}
# windsurf_link_template: "windsurf://vscode-remote/ssh-remote+{hostname}/{path}"
```

- **hostname**: Used for display and to build Windsurf SSH Remote links (default `windsurf://vscode-remote/ssh-remote+<hostname>/...`). Can be a simple name like `linux-ws-1` or `user@host` format like `yuwen@my-server`. Must match an entry in your `~/.ssh/config` or be otherwise SSH-resolvable for the Windsurf links to work.
- **address**: The Tailscale IP or DNS name the dashboard uses to reach the daemon's HTTP API. This is separate from `hostname` so you can use a friendly SSH alias while polling via Tailscale IP.
- **windsurf_open_mode**: Choose how the dashboard opens Windsurf. Use `reuse_window` to reuse your existing window via the `surf` CLI.
- **windsurf_link_template**: Optional format string to customize how the Windsurf link is generated when `windsurf_open_mode` is `url`. See fields above.

The config file is loaded from the `AGENTVIEWER_CONFIG` environment variable, or `./config.yaml` by default.

### Daemon Configuration (Environment Variables)

| Variable | Default | Description |
|----------|---------|-------------|
| `AGENTVIEWER_PORT` | `7420` | HTTP API port |
| `AGENTVIEWER_CLAUDE_DIR` | `~/.claude` | Path to Claude data directory |
| `AGENTVIEWER_MAX_AGE_HOURS` | `24` | Ignore sessions older than this |
| `HOSTNAME` | system hostname | Reported hostname |

## Architecture

### Daemon

The daemon is a FastAPI application that runs on each Linux workstation. It:

- Scans `~/.claude/projects/` for JSONL session files
- Detects running Claude Code processes via `/proc` and IDE lock files
- Correlates sessions with processes to determine status (ACTIVE, NEEDS_INPUT, or IDLE)
- Reads the tail of JSONL files efficiently (last 200 lines) to extract metadata and detect needs-input state
- Computes git diff summaries for each session's worktree
- Exposes a REST API on port 7420 with endpoints: `GET /health`, `GET /sessions`, and `GET /sessions/{session_id}/diff`

### Dashboard

The dashboard is a FastAPI + HTMX web application that runs on your Mac. It:

- Loads workstation configuration from a YAML file
- Polls all configured daemons concurrently every 30 seconds using `httpx.AsyncClient`
- Handles partial failures gracefully (if one daemon is down, others still display)
- Enriches sessions with Windsurf SSH Remote links for one-click access
- Renders session cards sorted by status: NEEDS_INPUT first, then ACTIVE, then IDLE
- Provides on-demand syntax-highlighted diff viewing via Pygments

### Communication Model

- **Pull-based**: The dashboard polls each daemon; daemons do not push data.
- **No authentication**: Tailscale network membership is the trust boundary.
- **Fixed port**: All daemons listen on port 7420. The dashboard listens on port 7421.

## Development

### Setup

```bash
uv sync
```

### Run Tests

```bash
uv run pytest
```

With coverage:

```bash
uv run pytest --cov=agentviewer --cov-report=term-missing
```

### Run Daemon Locally

```bash
uv run python scripts/run_daemon.py
```

The daemon starts on port 7420 (configurable via `AGENTVIEWER_PORT`).

### Run Dashboard Locally

```bash
uv run python scripts/run_dashboard.py
```

The dashboard starts on port 7421 (configurable via `dashboard_port` in `config.yaml`). Make sure `config.yaml` exists with your workstation list.

## Troubleshooting

### Verify daemon is running on a workstation

From your Mac, check the health endpoint:

```bash
curl http://<tailscale-ip>:7420/health
```

Expected response:

```json
{"hostname":"my-workstation","status":"ok","session_count":5,"version":"0.1.0"}
```

### Daemon not reachable

1. **Check Tailscale connectivity**: `ping <tailscale-ip>`
2. **SSH in and verify the daemon process**: `ssh <host> "ss -tlnp | grep 7420"`
3. **Check daemon logs**: If running in the background, check `/tmp/agentviewer-daemon.log`
4. **Start the daemon** if it's not running:
   ```bash
   ssh <host> "cd /path/to/agentviewer && nohup uv run python scripts/run_daemon.py > /tmp/agentviewer-daemon.log 2>&1 &"
   ```

### Dashboard shows a workstation as offline

The dashboard handles partial failures gracefully — if one daemon is unreachable, other workstations still display. Check the daemon on the affected workstation using the steps above.
