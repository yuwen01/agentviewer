"""Entry point for the AgentViewer daemon.

Run with:
    uv run python scripts/run_daemon.py
"""

import uvicorn

from agentviewer.daemon.config import DaemonConfig

config = DaemonConfig()
uvicorn.run("agentviewer.daemon.app:app", host="0.0.0.0", port=config.port)
