# T07: Dashboard Configuration

## Summary
Implement YAML configuration loading for the dashboard, including workstation registry and polling settings.

## Scope
**Files to create**:
- `src/agentviewer/dashboard/config.py`
- `config.example.yaml`
- `tests/unit/test_dashboard_config.py`

## Dependencies
- T01 (models)

## Detailed Requirements

### config.py

```python
from pydantic import BaseModel, Field
from pathlib import Path
import yaml
import os

class WorkstationConfig(BaseModel):
    hostname: str              # Display name + SSH host alias
    address: str               # Tailscale IP or hostname
    port: int = 7420           # Daemon port

class DashboardConfig(BaseModel):
    workstations: list[WorkstationConfig]
    poll_interval_seconds: int = 30
    dashboard_port: int = 7421

def load_config(path: str | None = None) -> DashboardConfig:
    """Load config from YAML file.

    Path resolution:
    1. Explicit path argument
    2. AGENTVIEWER_CONFIG env var
    3. ./config.yaml (current directory)
    """
```

### config.example.yaml
```yaml
# AgentViewer Dashboard Configuration
#
# List your workstations below. Each workstation runs an agentviewer daemon.
# The 'hostname' is used for display and Windsurf SSH Remote links.
# The 'address' is the Tailscale IP or DNS name to reach the daemon.

workstations:
  - hostname: linux-ws-1       # Used in Windsurf links: windsurf://vscode-remote/ssh-remote+linux-ws-1/...
    address: 100.64.0.1        # Tailscale IP
    # port: 7420               # Optional, defaults to 7420

  - hostname: linux-ws-2
    address: 100.64.0.2

# How often to poll daemons (seconds). Default: 30
# poll_interval_seconds: 30

# Dashboard HTTP port. Default: 7421
# dashboard_port: 7421
```

### Tests (6+ required)
1. test_load_config_valid — full valid YAML, all fields populated
2. test_load_config_defaults — YAML with only workstations, verify defaults (port=7420, poll=30, dashboard=7421)
3. test_load_config_env_var — AGENTVIEWER_CONFIG env var points to config file
4. test_load_config_missing_file — FileNotFoundError or similar
5. test_load_config_invalid_yaml — malformed YAML content
6. test_load_config_empty_workstations — empty workstations list (should this error or be allowed? Allow but validate it's a list)
7. test_workstation_config_defaults — port defaults to 7420

## Acceptance Criteria
- Config loads from file path, env var, or default location
- Pydantic validates all fields with sensible defaults
- config.example.yaml is well-documented
- `uv run pytest tests/unit/test_dashboard_config.py` passes all 6+ tests
