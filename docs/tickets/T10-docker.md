# T10: Docker Configuration

## Summary
Create Dockerfile and docker-compose.yml for deploying the daemon as a container.

## Scope
**Files to create**:
- `Dockerfile`
- `docker-compose.yml`
- `.dockerignore`

## Dependencies
- T06 (daemon app)

## Detailed Requirements

### Dockerfile
Multi-stage build:

```dockerfile
# Stage 1: Build
FROM python:3.12-slim AS builder
# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --frozen
COPY src/ src/
COPY scripts/ scripts/

# Stage 2: Runtime
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN useradd -m -s /bin/bash app
WORKDIR /app
COPY --from=builder /app /app
USER app
EXPOSE 7420
CMD ["uv", "run", "python", "scripts/run_daemon.py"]
```

Key considerations:
- `git` must be installed in runtime stage (needed for diff operations)
- Run as non-root user
- uv binary must be available in runtime stage (copy from builder or install)

### docker-compose.yml
```yaml
version: "3.8"

services:
  agentviewer-daemon:
    build: .
    ports:
      - "7420:7420"
    volumes:
      # Mount Claude data (read-only)
      - ${HOME}/.claude:/home/app/.claude:ro
      # Mount your project directories (read-only) — customize per workstation
      - /home/yuwen/projects:/home/yuwen/projects:ro
      # Add more volume mounts as needed for other project directories
    environment:
      - HOSTNAME=${HOSTNAME:-my-workstation}
      - AGENTVIEWER_CLAUDE_DIR=/home/app/.claude
    restart: unless-stopped
```

### .dockerignore
```
.git
tests/
docs/
manager/
*.md
__pycache__
.pytest_cache
.mypy_cache
.ruff_cache
```

## Acceptance Criteria
- `docker build -t agentviewer-daemon .` succeeds
- Container starts and daemon responds on port 7420
- `git` is available inside the container
- Claude data is readable (mounted read-only)
