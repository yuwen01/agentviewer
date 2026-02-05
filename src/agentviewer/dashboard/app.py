"""Dashboard web application with HTMX-powered live polling."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import httpx
import subprocess
from fastapi import FastAPI, Request
from fastapi import HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import DiffLexer

from agentviewer.dashboard.config import load_config
from agentviewer.dashboard.poller import DaemonPoller
from agentviewer.models import DiffSummary

logger = logging.getLogger(__name__)

_PACKAGE_DIR = Path(__file__).parent
_TEMPLATES_DIR = _PACKAGE_DIR / "templates"
_STATIC_DIR = _PACKAGE_DIR / "static"

app = FastAPI(title="AgentViewer Dashboard")

templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))

app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

# Module-level poller; set during startup or overridden in tests
poller: DaemonPoller | None = None

_poll_task: asyncio.Task | None = None  # type: ignore[type-arg]


async def _poll_loop(p: DaemonPoller, interval: int) -> None:
    """Background loop that polls all daemons at the configured interval."""
    while True:
        try:
            await p.poll_all()
        except Exception:
            logger.exception("Error during poll cycle")
        await asyncio.sleep(interval)


@app.on_event("startup")
async def startup() -> None:
    global poller, _poll_task
    if poller is None:
        config = load_config()
        poller = DaemonPoller(config)
        _poll_task = asyncio.create_task(
            _poll_loop(poller, config.poll_interval_seconds)
        )


@app.on_event("shutdown")
async def shutdown() -> None:
    global _poll_task
    if _poll_task is not None:
        _poll_task.cancel()
        _poll_task = None
    if poller is not None:
        await poller.close()


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    """Render the main dashboard page."""
    return templates.TemplateResponse(request, "index.html")


@app.get("/api/sessions", response_class=HTMLResponse)
async def sessions_partial(request: Request) -> HTMLResponse:
    """Return HTML partial with all session cards (HTMX endpoint)."""
    assert poller is not None
    sessions = poller.get_all_sessions()
    errors = poller.get_errors()
    return templates.TemplateResponse(
        request,
        "partials/session_list.html",
        {"sessions": sessions, "errors": errors},
    )


@app.get("/api/sessions/{hostname}/{session_id}/diff", response_class=HTMLResponse)
async def session_diff(request: Request, hostname: str, session_id: str) -> HTMLResponse:
    """Fetch full diff from the daemon and return syntax-highlighted HTML partial."""
    assert poller is not None

    # Find the workstation address for this hostname
    ws_config = None
    for ws in poller.config.workstations:
        if ws.hostname == hostname:
            ws_config = ws
            break

    highlighted_html = ""
    if ws_config is not None:
        url = f"http://{ws_config.address}:{ws_config.port}/sessions/{session_id}/diff"
        try:
            response = await poller.client.get(url)
            response.raise_for_status()
            diff_data = DiffSummary.model_validate(response.json())
            if diff_data.raw_diff:
                formatter = HtmlFormatter(nowrap=True)
                highlighted_html = highlight(diff_data.raw_diff, DiffLexer(), formatter)
        except Exception:
            logger.exception("Error fetching diff for %s/%s", hostname, session_id)
            highlighted_html = "Error fetching diff"

    return templates.TemplateResponse(
        request,
        "partials/diff_full.html",
        {"highlighted_diff": highlighted_html},
    )


@app.get("/api/open/{hostname}/{session_id}")
async def open_session(hostname: str, session_id: str) -> RedirectResponse:
    """Open a session worktree in Windsurf using the local CLI."""
    assert poller is not None

    target = None
    for session in poller.get_all_sessions():
        if session.hostname == hostname and session.session_id == session_id:
            target = session
            break

    if target is None:
        raise HTTPException(status_code=404, detail="Session not found")

    try:
        subprocess.run(
            ["surf", "--reuse-window", target.worktree_path],
            timeout=5,
            check=False,
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=500, detail="surf CLI not found") from e
    except subprocess.TimeoutExpired as e:
        raise HTTPException(status_code=504, detail="surf command timed out") from e

    return RedirectResponse(url="/", status_code=302)
