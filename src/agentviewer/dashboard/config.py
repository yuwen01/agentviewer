from pathlib import Path

import yaml
from pydantic import BaseModel


class WorkstationConfig(BaseModel):
    hostname: str  # Display name + SSH host alias
    address: str  # Tailscale IP or hostname
    port: int = 7420  # Daemon port


class DashboardConfig(BaseModel):
    workstations: list[WorkstationConfig]
    poll_interval_seconds: int = 30
    dashboard_port: int = 7421
    windsurf_link_template: str = (
        "windsurf://vscode-remote/ssh-remote+{hostname}/{path}"
    )
    windsurf_open_mode: str = "url"


def load_config(path: str | None = None) -> DashboardConfig:
    """Load config from YAML file.

    Path resolution:
    1. Explicit path argument
    2. AGENTVIEWER_CONFIG env var
    3. ./config.yaml (current directory)
    """
    import os

    if path is not None:
        config_path = Path(path)
    elif "AGENTVIEWER_CONFIG" in os.environ:
        config_path = Path(os.environ["AGENTVIEWER_CONFIG"])
    else:
        config_path = Path("config.yaml")

    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with open(config_path) as f:
        raw = yaml.safe_load(f)

    if raw is None:
        raise ValueError("Config file is empty or contains no valid YAML")

    if not isinstance(raw, dict):
        raise ValueError(f"Config file must contain a YAML mapping, got {type(raw).__name__}")

    return DashboardConfig(**raw)
