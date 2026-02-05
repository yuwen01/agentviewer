import uvicorn

from agentviewer.dashboard.config import load_config

config = load_config()
uvicorn.run("agentviewer.dashboard.app:app", host="0.0.0.0", port=config.dashboard_port)
