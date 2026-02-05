"""Tests for dashboard configuration loading."""

import os
from pathlib import Path

import pytest
import yaml

from agentviewer.dashboard.config import (
    DashboardConfig,
    WorkstationConfig,
    load_config,
)


@pytest.fixture
def valid_config_data() -> dict:
    """Full valid configuration data with all fields populated."""
    return {
        "workstations": [
            {"hostname": "linux-ws-1", "address": "100.64.0.1", "port": 7420},
            {"hostname": "linux-ws-2", "address": "100.64.0.2", "port": 8080},
        ],
        "poll_interval_seconds": 15,
        "dashboard_port": 9000,
    }


@pytest.fixture
def minimal_config_data() -> dict:
    """Minimal configuration data with only required fields."""
    return {
        "workstations": [
            {"hostname": "linux-ws-1", "address": "100.64.0.1"},
        ],
    }


@pytest.fixture
def config_file(tmp_path: Path, valid_config_data: dict) -> Path:
    """Write a valid config YAML file and return its path."""
    p = tmp_path / "config.yaml"
    p.write_text(yaml.dump(valid_config_data))
    return p


@pytest.fixture
def minimal_config_file(tmp_path: Path, minimal_config_data: dict) -> Path:
    """Write a minimal config YAML file and return its path."""
    p = tmp_path / "config.yaml"
    p.write_text(yaml.dump(minimal_config_data))
    return p


def test_load_config_valid(config_file: Path) -> None:
    """Test loading a fully populated valid YAML config."""
    cfg = load_config(str(config_file))

    assert isinstance(cfg, DashboardConfig)
    assert len(cfg.workstations) == 2

    ws1 = cfg.workstations[0]
    assert ws1.hostname == "linux-ws-1"
    assert ws1.address == "100.64.0.1"
    assert ws1.port == 7420

    ws2 = cfg.workstations[1]
    assert ws2.hostname == "linux-ws-2"
    assert ws2.address == "100.64.0.2"
    assert ws2.port == 8080

    assert cfg.poll_interval_seconds == 15
    assert cfg.dashboard_port == 9000


def test_load_config_defaults(minimal_config_file: Path) -> None:
    """Test that defaults are applied when optional fields are omitted."""
    cfg = load_config(str(minimal_config_file))

    assert cfg.poll_interval_seconds == 30
    assert cfg.dashboard_port == 7421

    assert len(cfg.workstations) == 1
    ws = cfg.workstations[0]
    assert ws.hostname == "linux-ws-1"
    assert ws.address == "100.64.0.1"
    assert ws.port == 7420


def test_load_config_env_var(config_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that AGENTVIEWER_CONFIG env var is used when no explicit path given."""
    monkeypatch.setenv("AGENTVIEWER_CONFIG", str(config_file))

    cfg = load_config()

    assert isinstance(cfg, DashboardConfig)
    assert len(cfg.workstations) == 2
    assert cfg.poll_interval_seconds == 15


def test_load_config_missing_file() -> None:
    """Test that a missing config file raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError, match="Config file not found"):
        load_config("/nonexistent/path/config.yaml")


def test_load_config_invalid_yaml(tmp_path: Path) -> None:
    """Test that malformed YAML raises an error."""
    bad_file = tmp_path / "bad.yaml"
    bad_file.write_text("workstations:\n  - hostname: missing_colon\n    address")

    with pytest.raises(Exception):
        load_config(str(bad_file))


def test_load_config_empty_workstations(tmp_path: Path) -> None:
    """Test that an empty workstations list is allowed but validated as a list."""
    data = {"workstations": []}
    p = tmp_path / "empty_ws.yaml"
    p.write_text(yaml.dump(data))

    cfg = load_config(str(p))

    assert isinstance(cfg, DashboardConfig)
    assert isinstance(cfg.workstations, list)
    assert len(cfg.workstations) == 0


def test_workstation_config_defaults() -> None:
    """Test that WorkstationConfig port defaults to 7420."""
    ws = WorkstationConfig(hostname="test-host", address="10.0.0.1")

    assert ws.hostname == "test-host"
    assert ws.address == "10.0.0.1"
    assert ws.port == 7420


def test_load_config_explicit_path_takes_precedence(
    config_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that an explicit path argument takes precedence over env var."""
    other_data = {
        "workstations": [{"hostname": "other", "address": "10.0.0.99"}],
        "poll_interval_seconds": 99,
    }
    other_file = tmp_path / "other.yaml"
    other_file.write_text(yaml.dump(other_data))

    monkeypatch.setenv("AGENTVIEWER_CONFIG", str(config_file))

    cfg = load_config(str(other_file))

    assert cfg.poll_interval_seconds == 99
    assert cfg.workstations[0].hostname == "other"


def test_load_config_empty_file(tmp_path: Path) -> None:
    """Test that an empty YAML file raises ValueError."""
    empty_file = tmp_path / "empty.yaml"
    empty_file.write_text("")

    with pytest.raises(ValueError, match="empty"):
        load_config(str(empty_file))
