from __future__ import annotations

import asyncio
import logging

import httpx

from agentviewer.dashboard.config import DashboardConfig, WorkstationConfig
from agentviewer.models import SessionInfo, SessionStatus, WorkstationReport

logger = logging.getLogger(__name__)


class DaemonPoller:
    """Async polling service that fetches session data from all workstations concurrently."""

    def __init__(self, config: DashboardConfig):
        self.config = config
        self.client = httpx.AsyncClient(timeout=5.0)
        self._latest: dict[str, WorkstationReport] = {}  # hostname -> latest report
        self._errors: dict[str, str] = {}  # hostname -> error message

    async def poll_daemon(self, ws: WorkstationConfig) -> WorkstationReport | None:
        """Poll a single daemon. Returns None on error."""
        url = f"http://{ws.address}:{ws.port}/sessions"
        try:
            response = await self.client.get(url)
            response.raise_for_status()
            report = WorkstationReport.model_validate(response.json())
            # Enrich each session with windsurf_link
            for session in report.sessions:
                if self.config.windsurf_open_mode == "reuse_window":
                    session.windsurf_link = (
                        f"/api/open/{ws.hostname}/{session.session_id}"
                    )
                else:
                    path = session.worktree_path.lstrip("/")
                    try:
                        session.windsurf_link = (
                            self.config.windsurf_link_template.format(
                                hostname=ws.hostname,
                                path=path,
                                worktree_path=session.worktree_path,
                                session_id=session.session_id,
                            )
                        )
                    except (KeyError, ValueError) as e:
                        logger.warning(
                            "Invalid windsurf_link_template (%s); falling back to default",
                            e,
                        )
                        session.windsurf_link = (
                            f"windsurf://vscode-remote/ssh-remote+{ws.hostname}/{path}"
                        )
            return report
        except httpx.ConnectError as e:
            logger.warning("Connection error polling %s: %s", ws.hostname, e)
            return None
        except httpx.TimeoutException as e:
            logger.warning("Timeout polling %s: %s", ws.hostname, e)
            return None
        except Exception as e:
            logger.warning("Error polling %s: %s", ws.hostname, e)
            return None

    async def poll_all(self) -> list[WorkstationReport]:
        """Poll all daemons concurrently."""
        tasks = [self.poll_daemon(ws) for ws in self.config.workstations]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        successful: list[WorkstationReport] = []
        # Reset errors for this poll cycle
        self._errors = {}

        for ws, result in zip(self.config.workstations, results):
            if isinstance(result, BaseException):
                self._errors[ws.hostname] = str(result)
                logger.warning("Exception polling %s: %s", ws.hostname, result)
            elif result is None:
                self._errors[ws.hostname] = "Failed to poll daemon"
            else:
                self._latest[ws.hostname] = result
                successful.append(result)

        return successful

    def get_all_sessions(self) -> list[SessionInfo]:
        """Get all sessions from latest poll results, sorted.

        Sort order: NEEDS_INPUT first, then ACTIVE, then IDLE.
        Within each group, sort by last_activity descending.
        """
        sessions: list[SessionInfo] = []
        for report in self._latest.values():
            sessions.extend(report.sessions)

        status_priority = {
            SessionStatus.NEEDS_INPUT: 0,
            SessionStatus.ACTIVE: 1,
            SessionStatus.IDLE: 2,
        }

        sessions.sort(
            key=lambda s: (
                status_priority.get(s.status, 99),
                # Negate timestamp for descending sort; use epoch 0 for None
                -(s.last_activity.timestamp() if s.last_activity else 0),
            )
        )

        return sessions

    def get_errors(self) -> dict[str, str]:
        """Get workstations that failed to respond."""
        return dict(self._errors)

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self.client.aclose()
