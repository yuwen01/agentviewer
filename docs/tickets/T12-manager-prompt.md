# T12: Manager Prompt + README

## Summary
Write the manager Claude prompt for orchestrating ticket implementation via subagents, and a project README.

## Scope
**Files to create**:
- `manager/prompt.md`
- `README.md`

## Dependencies
- All other tickets (for documentation accuracy)

## Detailed Requirements

### manager/prompt.md

The prompt must instruct a "manager Claude" to:

1. **Read the spec** at docs/spec.md and all tickets in docs/tickets/
2. **Execute tickets in dependency order** following the phase grouping:
   - Phase 1: T01
   - Phase 2: T02, T03, T05, T07 (parallel)
   - Phase 3: T04, T08 (parallel)
   - Phase 4: T06, T09 (parallel)
   - Phase 5: T10, T11 (parallel)
   - Phase 6: T12 (already done by this point)

3. **For each ticket**, spawn a subagent with:
   - Full ticket text from the ticket file
   - The shared models definition (so every agent has the same contract)
   - The JSONL format reference (so parser and fixtures are consistent)
   - List of files the agent is allowed to create/modify
   - Instruction to run `uv run pytest {relevant_test_file}` and ensure all tests pass

4. **After each phase**, the manager should:
   - Run `uv run pytest` to verify cross-module integration
   - Check for import errors
   - Fix any integration issues before proceeding

5. **Validation at the end**:
   - Run `uv run pytest --cov=agentviewer --cov-report=term-missing`
   - Verify coverage is >80%
   - Manually verify the daemon starts: `uv run python scripts/run_daemon.py`
   - Manually verify the dashboard starts: `uv run python scripts/run_dashboard.py`

The prompt should include:
- The complete data model definitions (copy from spec)
- The JSONL format documentation (copy from spec)
- The API contracts (copy from spec)
- Clear instructions for error handling and recovery

### README.md

Sections:
1. **AgentViewer** — one-line description
2. **Overview** — 2-3 paragraph description with architecture diagram (ASCII)
3. **Quick Start**
   - Prerequisites (Python 3.12+, uv, Docker)
   - Dashboard setup (clone, config, run)
   - Daemon setup (Docker on each workstation)
4. **Configuration** — config.yaml format with examples
5. **Architecture** — daemon/dashboard explanation, communication model
6. **Development**
   - Setup: `uv sync`
   - Run tests: `uv run pytest`
   - Run daemon locally: `uv run python scripts/run_daemon.py`
   - Run dashboard locally: `uv run python scripts/run_dashboard.py`

## Acceptance Criteria
- manager/prompt.md is a complete, self-contained prompt that a Claude instance can follow
- README.md accurately describes the project
- Both are well-formatted Markdown
