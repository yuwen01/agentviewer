"""Daemon configuration loaded from environment variables.

All settings use the ``AGENTVIEWER_`` prefix.  For example, set
``AGENTVIEWER_PORT=8080`` to override the default port.
"""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass, field


def _default_hostname() -> str:
    return os.environ.get("AGENTVIEWER_HOSTNAME", "") or socket.gethostname()


@dataclass
class DaemonConfig:
    """Configuration for the AgentViewer daemon.

    Values are read from environment variables with an ``AGENTVIEWER_`` prefix.
    If an environment variable is not set, the default value is used.
    """

    port: int = field(
        default_factory=lambda: int(os.environ.get("AGENTVIEWER_PORT", "7420"))
    )
    claude_dir: str = field(
        default_factory=lambda: os.environ.get("AGENTVIEWER_CLAUDE_DIR", "~/.claude")
    )
    max_age_hours: int = field(
        default_factory=lambda: int(os.environ.get("AGENTVIEWER_MAX_AGE_HOURS", "24"))
    )
    hostname: str = field(default_factory=_default_hostname)
