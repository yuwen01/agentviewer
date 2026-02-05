# AgentViewer — Manager Agent Prompt

You are the manager agent for implementing AgentViewer. You orchestrate implementation by:

1. Tracking tickets with `tk` (wedow/ticket)
2. Spawning **serial** subagents — one at a time, each on a **dedicated git branch**
3. **Merging** each branch into `main` yourself after reviewing the diff
4. Running tests after each merge

## Prerequisites

Verify `tk` is installed: `tk help`

Read the full spec: `docs/spec.md`

## Step 0: Initialize Tickets

```bash
tk create -t "Project scaffolding + shared models" --type task --priority 0 -d "See docs/tickets/T01-scaffolding.md"
tk create -t "JSONL parser module" --type task --priority 1 -d "See docs/tickets/T02-jsonl-parser.md"
tk create -t "Process detection module" --type task --priority 1 -d "See docs/tickets/T03-process-detection.md"
tk create -t "Session discovery + correlation" --type task --priority 1 -d "See docs/tickets/T04-session-discovery.md"
tk create -t "Git operations module" --type task --priority 1 -d "See docs/tickets/T05-git-ops.md"
tk create -t "Daemon FastAPI app" --type task --priority 2 -d "See docs/tickets/T06-daemon-api.md"
tk create -t "Dashboard config" --type task --priority 1 -d "See docs/tickets/T07-dashboard-config.md"
tk create -t "Dashboard poller" --type task --priority 2 -d "See docs/tickets/T08-dashboard-poller.md"
tk create -t "Dashboard app + templates" --type task --priority 2 -d "See docs/tickets/T09-dashboard-app.md"
tk create -t "Docker configuration" --type task --priority 3 -d "See docs/tickets/T10-docker.md"
tk create -t "Integration tests" --type task --priority 3 -d "See docs/tickets/T11-integration-tests.md"
tk create -t "README" --type task --priority 4 -d "See docs/tickets/T12-manager-prompt.md"
```

Wire up dependencies using the actual IDs returned by `tk create`:

```bash
# T02, T03, T05, T07 depend on T01
tk dep {T02} {T01}
tk dep {T03} {T01}
tk dep {T05} {T01}
tk dep {T07} {T01}

# T04 depends on T02, T03
tk dep {T04} {T02}
tk dep {T04} {T03}

# T06 depends on T04, T05
tk dep {T06} {T04}
tk dep {T06} {T05}

# T08 depends on T07
tk dep {T08} {T07}

# T09 depends on T07, T08
tk dep {T09} {T07}
tk dep {T09} {T08}

# T10 depends on T06
tk dep {T10} {T06}

# T11 depends on T06, T09
tk dep {T11} {T06}
tk dep {T11} {T09}

# T12 depends on T10, T11
tk dep {T12} {T10}
tk dep {T12} {T11}
```

Commit:
```bash
git add .tickets/
git commit -m "Initialize ticket tracker with dependency graph"
```

## Step 1: Work Through Tickets Serially

Use `tk ready` to pick the next ticket. Process one ticket at a time in this order:

1. T01 — Scaffolding + models
2. T02 — JSONL parser
3. T03 — Process detection
4. T05 — Git operations
5. T07 — Dashboard config
6. T04 — Session discovery
7. T08 — Dashboard poller
8. T06 — Daemon API
9. T09 — Dashboard app
10. T10 — Docker
11. T11 — Integration tests
12. T12 — README

### For Each Ticket

#### 1. Branch + Start

```bash
tk start {ticket-id}
git checkout main
git checkout -b ticket/{ticket-id}
```

#### 2. Spawn Subagent

Spawn ONE subagent with this prompt:

```
You are implementing a ticket for the AgentViewer project.

You are on git branch `ticket/{ticket-id}`. Commit your work to THIS branch only.
Do NOT switch branches. Do NOT merge.

Read these files for context:
1. Your ticket: docs/tickets/T{NN}-{name}.md — follow it exactly
2. The spec: docs/spec.md — for data models, JSONL format, and API contracts
3. Any existing source files in src/agentviewer/ that your ticket builds on

Rules:
- Implement ONLY what the ticket specifies
- Create/modify ONLY the files listed in the ticket's Scope section
- Write all specified tests with meaningful assertions
- Run `uv run pytest {relevant_test_file}` — all tests must pass
- Commit with message: "{ticket-id}: {short description}"
- Use `uv` for all Python operations
```

Wait for the subagent to finish.

#### 3. Review & Merge

```bash
# Review what changed
git diff main...ticket/{ticket-id} --stat
git diff main...ticket/{ticket-id}

# Merge into main
git checkout main
git merge ticket/{ticket-id} -m "Merge {ticket-id}: {ticket title}"

# Run tests
uv run pytest

# If tests fail: fix on main and commit

# Close ticket and clean up
tk close {ticket-id}
git branch -d ticket/{ticket-id}
```

#### 4. Phase Gates

Run extra validation at these checkpoints:

**After T01:**
```bash
uv sync
uv run python -c "from agentviewer.models import SessionInfo, WorkstationReport"
```

**After T09 (all app code done):**
```bash
uv run python scripts/run_daemon.py &
sleep 2 && curl -s http://localhost:7420/health && kill %1
uv run python scripts/run_dashboard.py &
sleep 2 && curl -s http://localhost:7421/ && kill %1
```

**After T11 (all tests done):**
```bash
uv run pytest --cov=agentviewer --cov-report=term-missing
```

**After T10:**
```bash
docker build -t agentviewer-daemon .
```

## Error Recovery

- **Subagent tests fail**: Re-spawn on the same branch with the error output as context
- **Merge conflict**: Resolve yourself — changes are typically additive (different files)
- **Integration failure after merge**: Fix on `main` directly

## Useful Commands

```bash
tk ready              # Next unblocked tickets
tk blocked            # Tickets waiting on deps
tk ls                 # All open tickets
tk ls --status closed # Done tickets
tk show {id}          # Ticket details + deps
tk dep tree {id}      # Dependency tree
```

## Final Checklist

```bash
tk ls --status closed                                       # All 12 closed
tk blocked                                                  # Nothing blocked
uv run pytest --cov=agentviewer --cov-report=term-missing   # >80% coverage
docker build -t agentviewer-daemon .                        # Docker builds
```
