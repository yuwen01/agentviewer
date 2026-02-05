"""JSONL parser for Claude Code session files.

Provides efficient tail-reading, metadata extraction, message parsing,
and needs-input detection for JSONL session logs.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from agentviewer.models import MessageRole, SessionMessage


def tail_jsonl(filepath: Path, n_lines: int = 200) -> list[str]:
    """Read the last n_lines from a JSONL file by seeking from the end.

    Efficiently reads in 8KB chunks backwards from EOF to avoid
    loading the entire file into memory.

    Args:
        filepath: Path to the JSONL file.
        n_lines: Number of lines to return from the end.

    Returns:
        List of raw line strings (non-empty). Empty list if file is empty
        or does not exist.
    """
    try:
        with open(filepath, "rb") as f:
            f.seek(0, 2)  # Seek to end
            file_size = f.tell()

            if file_size == 0:
                return []

            chunk_size = 8192
            lines: list[str] = []
            position = file_size

            while len(lines) <= n_lines and position > 0:
                read_size = min(chunk_size, position)
                position = position - read_size
                f.seek(position)
                chunk = f.read(read_size)
                chunk_text = chunk.decode("utf-8", errors="replace")
                chunk_lines = chunk_text.split("\n")
                # Merge the first element of existing lines with last of new chunk
                if lines:
                    chunk_lines[-1] = chunk_lines[-1] + lines[0]
                    lines = chunk_lines + lines[1:]
                else:
                    lines = chunk_lines

            # Filter out empty strings and return the last n_lines
            lines = [line for line in lines if line.strip()]
            return lines[-n_lines:]
    except (OSError, IOError):
        return []


def parse_session_metadata(filepath: Path) -> dict:
    """Extract session metadata from the first user message in the file.

    Reads from the beginning of the file until the first ``type: "user"``
    line and extracts cwd, sessionId, gitBranch, and slug.

    Args:
        filepath: Path to the JSONL session file.

    Returns:
        Dict with keys ``cwd``, ``session_id``, ``git_branch``, ``slug``.
        Returns empty dict if no user message is found.
    """
    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            for raw_line in f:
                raw_line = raw_line.strip()
                if not raw_line:
                    continue
                try:
                    data = json.loads(raw_line)
                except (json.JSONDecodeError, ValueError):
                    # Skip corrupt lines
                    continue

                if data.get("type") == "user":
                    return {
                        "cwd": data.get("cwd", ""),
                        "session_id": data.get("sessionId", ""),
                        "git_branch": data.get("gitBranch", ""),
                        "slug": data.get("slug", ""),
                    }
    except (OSError, IOError):
        return {}

    return {}


def parse_recent_messages(
    filepath: Path, count: int = 20
) -> list[SessionMessage]:
    """Parse the most recent logical messages from a session file.

    Uses :func:`tail_jsonl` to efficiently read from the end of file.
    Filters to user and assistant message types. Groups assistant messages
    by UUID (multiple content blocks share the same UUID) and uses the
    last content block's type for the resulting ``SessionMessage``.

    Args:
        filepath: Path to the JSONL session file.
        count: Maximum number of logical messages to return.

    Returns:
        List of :class:`SessionMessage` objects, ordered chronologically.
    """
    raw_lines = tail_jsonl(filepath)
    if not raw_lines:
        return []

    # Parse all valid user/assistant lines
    parsed: list[dict] = []
    for raw_line in raw_lines:
        try:
            data = json.loads(raw_line)
        except (json.JSONDecodeError, ValueError):
            continue

        msg_type = data.get("type")
        if msg_type not in ("user", "assistant"):
            continue

        parsed.append(data)

    if not parsed:
        return []

    # Build logical messages, grouping assistant messages by UUID
    # We maintain insertion order via a dict keyed by uuid
    logical_messages: dict[str, SessionMessage] = {}

    for data in parsed:
        msg_type = data.get("type")
        uuid = data.get("uuid", "")
        timestamp_str = data.get("timestamp", "")

        try:
            timestamp = datetime.fromisoformat(
                timestamp_str.replace("Z", "+00:00")
            )
        except (ValueError, AttributeError):
            timestamp = datetime.now(tz=timezone.utc)

        if msg_type == "user":
            message = data.get("message", {})
            content = message.get("content", "")
            text = content if isinstance(content, str) else str(content)

            logical_messages[uuid] = SessionMessage(
                role=MessageRole.USER,
                content_type="text",
                text=text[:500],  # Truncate large content
                timestamp=timestamp,
                uuid=uuid,
            )

        elif msg_type == "assistant":
            message = data.get("message", {})
            content_blocks = message.get("content", [])

            if not content_blocks:
                continue

            # Use the last content block
            last_block = content_blocks[-1] if content_blocks else {}
            content_type = last_block.get("type", "text")
            text = last_block.get("text", "")

            if uuid in logical_messages:
                # Update existing entry (later content block for same UUID)
                existing = logical_messages[uuid]
                logical_messages[uuid] = SessionMessage(
                    role=MessageRole.ASSISTANT,
                    content_type=content_type,
                    text=text[:500] if text else "",
                    timestamp=timestamp,
                    uuid=uuid,
                )
            else:
                logical_messages[uuid] = SessionMessage(
                    role=MessageRole.ASSISTANT,
                    content_type=content_type,
                    text=text[:500] if text else "",
                    timestamp=timestamp,
                    uuid=uuid,
                )

    # Sort by timestamp and return last `count`
    messages = sorted(logical_messages.values(), key=lambda m: m.timestamp)
    return messages[-count:]


def determine_needs_input(filepath: Path) -> bool:
    """Determine if a session is waiting for user input.

    Algorithm:
    - Last message role == "user" -> False (assistant is generating)
    - Last message role == "assistant" AND last content type == "tool_use" -> False
    - Last message role == "assistant" AND last content type == "text"
      AND no recent progress lines (within 60s) -> True
    - Recent progress lines -> False (subagent running)

    Args:
        filepath: Path to the JSONL session file.

    Returns:
        True if the session needs user input, False otherwise.
    """
    raw_lines = tail_jsonl(filepath)
    if not raw_lines:
        return False

    # Parse all lines, keeping user/assistant messages and progress lines
    user_assistant_lines: list[dict] = []
    progress_lines: list[dict] = []

    for raw_line in raw_lines:
        try:
            data = json.loads(raw_line)
        except (json.JSONDecodeError, ValueError):
            continue

        msg_type = data.get("type")
        if msg_type in ("user", "assistant"):
            user_assistant_lines.append(data)
        elif msg_type == "progress":
            progress_lines.append(data)

    if not user_assistant_lines:
        return False

    # Find the last message (by timestamp, or last in file order)
    # Group assistant messages by UUID to find the logical last message
    # We process in order and track the last logical message
    last_uuid = None
    last_type = None
    last_content_type = None
    last_timestamp_str = None

    for data in user_assistant_lines:
        msg_type = data.get("type")
        uuid = data.get("uuid", "")
        timestamp_str = data.get("timestamp", "")

        if msg_type == "user":
            last_uuid = uuid
            last_type = "user"
            last_content_type = "text"
            last_timestamp_str = timestamp_str
        elif msg_type == "assistant":
            message = data.get("message", {})
            content_blocks = message.get("content", [])
            if content_blocks:
                block_type = content_blocks[-1].get("type", "text")
            else:
                block_type = "text"

            if uuid == last_uuid and last_type == "assistant":
                # Same assistant message, update content type
                last_content_type = block_type
                last_timestamp_str = timestamp_str
            else:
                last_uuid = uuid
                last_type = "assistant"
                last_content_type = block_type
                last_timestamp_str = timestamp_str

    if last_type is None:
        return False

    if last_type == "user":
        return False

    # last_type == "assistant"
    if last_content_type == "tool_use":
        return False

    # last content type is "text" — check for recent progress lines
    if last_timestamp_str:
        try:
            last_ts = datetime.fromisoformat(
                last_timestamp_str.replace("Z", "+00:00")
            )
        except (ValueError, AttributeError):
            last_ts = None
    else:
        last_ts = None

    if last_ts and progress_lines:
        for prog in progress_lines:
            prog_ts_str = prog.get("timestamp", "")
            try:
                prog_ts = datetime.fromisoformat(
                    prog_ts_str.replace("Z", "+00:00")
                )
                delta = abs((prog_ts - last_ts).total_seconds())
                if delta <= 60:
                    return False  # Subagent running
            except (ValueError, AttributeError):
                continue

    return True
