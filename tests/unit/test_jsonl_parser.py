"""Tests for the JSONL parser module."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from agentviewer.daemon.jsonl_parser import (
    determine_needs_input,
    parse_recent_messages,
    parse_session_metadata,
    tail_jsonl,
)
from agentviewer.models import MessageRole


# ---------------------------------------------------------------------------
# Helper to write JSONL files
# ---------------------------------------------------------------------------


def _write_jsonl(filepath: Path, lines: list[dict | str]) -> Path:
    """Write a list of dicts (or raw strings) as JSONL to the given path."""
    with open(filepath, "w", encoding="utf-8") as f:
        for line in lines:
            if isinstance(line, str):
                f.write(line + "\n")
            else:
                f.write(json.dumps(line) + "\n")
    return filepath


# ===========================================================================
# tail_jsonl tests
# ===========================================================================


class TestTailJsonl:
    """Tests for tail_jsonl function."""

    def test_tail_jsonl_basic(self, tmp_path: Path) -> None:
        """Test 1: Normal file, last N lines returned."""
        filepath = tmp_path / "test.jsonl"
        lines = [{"line": i} for i in range(50)]
        _write_jsonl(filepath, lines)

        result = tail_jsonl(filepath, n_lines=10)
        assert len(result) == 10
        # Verify the last line is the last one written
        last = json.loads(result[-1])
        assert last["line"] == 49
        first = json.loads(result[0])
        assert first["line"] == 40

    def test_tail_jsonl_small_file(self, tmp_path: Path) -> None:
        """Test 2: File with fewer than N lines returns all lines."""
        filepath = tmp_path / "small.jsonl"
        lines = [{"line": i} for i in range(5)]
        _write_jsonl(filepath, lines)

        result = tail_jsonl(filepath, n_lines=200)
        assert len(result) == 5
        parsed = [json.loads(r) for r in result]
        assert [p["line"] for p in parsed] == [0, 1, 2, 3, 4]

    def test_tail_jsonl_empty_file(self, tmp_path: Path) -> None:
        """Test 3: Empty file returns empty list."""
        filepath = tmp_path / "empty.jsonl"
        filepath.write_text("")

        result = tail_jsonl(filepath)
        assert result == []

    def test_tail_jsonl_large_file(self, tmp_path: Path) -> None:
        """Test 4: File with 1000+ lines, verify only last N returned."""
        filepath = tmp_path / "large.jsonl"
        lines = [{"line": i} for i in range(1500)]
        _write_jsonl(filepath, lines)

        result = tail_jsonl(filepath, n_lines=50)
        assert len(result) == 50
        # Verify it's the last 50 lines
        first = json.loads(result[0])
        last = json.loads(result[-1])
        assert first["line"] == 1450
        assert last["line"] == 1499


# ===========================================================================
# parse_session_metadata tests
# ===========================================================================


class TestParseSessionMetadata:
    """Tests for parse_session_metadata function."""

    def test_parse_metadata_normal(
        self, tmp_path: Path, sample_user_message_dict: dict
    ) -> None:
        """Test 5: Extract cwd, session_id, branch, slug from normal file."""
        filepath = tmp_path / "session.jsonl"
        _write_jsonl(filepath, [sample_user_message_dict])

        result = parse_session_metadata(filepath)

        assert result["cwd"] == "/home/yuwen/projects/myapp"
        assert result["session_id"] == "0695cd86-6f78-4bd1-a079-6d043bbb7f9b"
        assert result["git_branch"] == "feature/auth"
        assert result["slug"] == "humble-giggling-piglet"

    def test_parse_metadata_no_user_message(
        self, tmp_path: Path, sample_assistant_text_dict: dict
    ) -> None:
        """Test 6: File with only assistant messages returns empty dict."""
        filepath = tmp_path / "no_user.jsonl"
        _write_jsonl(filepath, [sample_assistant_text_dict])

        result = parse_session_metadata(filepath)
        assert result == {}

    def test_parse_metadata_corrupt_lines(
        self, tmp_path: Path, sample_user_message_dict: dict
    ) -> None:
        """Test 7: File with some invalid JSON mixed in still extracts metadata."""
        filepath = tmp_path / "corrupt.jsonl"
        _write_jsonl(
            filepath,
            [
                "this is not valid json {{{",
                "another broken line !!!",
                sample_user_message_dict,
            ],
        )

        result = parse_session_metadata(filepath)

        assert result["cwd"] == "/home/yuwen/projects/myapp"
        assert result["session_id"] == "0695cd86-6f78-4bd1-a079-6d043bbb7f9b"
        assert result["git_branch"] == "feature/auth"
        assert result["slug"] == "humble-giggling-piglet"


# ===========================================================================
# parse_recent_messages tests
# ===========================================================================


class TestParseRecentMessages:
    """Tests for parse_recent_messages function."""

    def test_parse_recent_messages_normal(
        self, sample_session_jsonl: Path
    ) -> None:
        """Test 8: Conversation with user and assistant turns."""
        messages = parse_recent_messages(sample_session_jsonl)

        # The sample has: user, asst-text, user, asst-tool_use, asst-text
        # After dedup by UUID: user(msg-user-001), asst(msg-asst-001),
        #   user(msg-user-002), asst(msg-asst-002), asst(msg-asst-003)
        assert len(messages) == 5

        # First message is user
        assert messages[0].role == MessageRole.USER
        assert messages[0].content_type == "text"
        assert "auth middleware" in messages[0].text

        # Second message is assistant text
        assert messages[1].role == MessageRole.ASSISTANT
        assert messages[1].content_type == "text"

        # Third is user
        assert messages[2].role == MessageRole.USER

        # Fourth is assistant tool_use
        assert messages[3].role == MessageRole.ASSISTANT
        assert messages[3].content_type == "tool_use"

        # Fifth is assistant text
        assert messages[4].role == MessageRole.ASSISTANT
        assert messages[4].content_type == "text"

    def test_parse_recent_messages_dedup_assistant(
        self, tmp_path: Path
    ) -> None:
        """Test 9: Assistant message with multiple content blocks deduplicates by UUID."""
        lines = [
            {
                "type": "user",
                "message": {"role": "user", "content": "hello"},
                "uuid": "msg-u-1",
                "timestamp": "2026-02-05T00:00:00.000Z",
            },
            # Same assistant UUID, first block is text
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Let me think..."}
                    ],
                },
                "uuid": "msg-a-1",
                "timestamp": "2026-02-05T00:00:01.000Z",
            },
            # Same assistant UUID, second block is tool_use
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "name": "Write",
                            "input": {},
                        }
                    ],
                },
                "uuid": "msg-a-1",
                "timestamp": "2026-02-05T00:00:02.000Z",
            },
        ]
        filepath = tmp_path / "dedup.jsonl"
        _write_jsonl(filepath, lines)

        messages = parse_recent_messages(filepath)

        # Should have 2 logical messages: one user, one assistant
        assert len(messages) == 2
        assert messages[0].role == MessageRole.USER
        assert messages[1].role == MessageRole.ASSISTANT
        # The assistant message should use the LAST content block's type
        assert messages[1].content_type == "tool_use"

    def test_parse_recent_messages_empty_file(self, tmp_path: Path) -> None:
        """Test 10: Empty file returns empty list."""
        filepath = tmp_path / "empty.jsonl"
        filepath.write_text("")

        result = parse_recent_messages(filepath)
        assert result == []


# ===========================================================================
# determine_needs_input tests
# ===========================================================================


class TestDetermineNeedsInput:
    """Tests for determine_needs_input function."""

    def test_needs_input_assistant_text_last(self, tmp_path: Path) -> None:
        """Test 11: Last message is assistant text with no progress -> True."""
        lines = [
            {
                "type": "user",
                "message": {"role": "user", "content": "do something"},
                "uuid": "msg-u-1",
                "timestamp": "2026-02-05T00:00:00.000Z",
            },
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Here is the result."}
                    ],
                },
                "uuid": "msg-a-1",
                "timestamp": "2026-02-05T00:00:05.000Z",
            },
        ]
        filepath = tmp_path / "needs_input.jsonl"
        _write_jsonl(filepath, lines)

        assert determine_needs_input(filepath) is True

    def test_needs_input_assistant_tool_use_last(
        self, tmp_path: Path
    ) -> None:
        """Test 12: Last message is assistant tool_use -> False."""
        lines = [
            {
                "type": "user",
                "message": {"role": "user", "content": "create a file"},
                "uuid": "msg-u-1",
                "timestamp": "2026-02-05T00:00:00.000Z",
            },
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "tool_use", "name": "Write", "input": {}}
                    ],
                },
                "uuid": "msg-a-1",
                "timestamp": "2026-02-05T00:00:05.000Z",
            },
        ]
        filepath = tmp_path / "tool_use.jsonl"
        _write_jsonl(filepath, lines)

        assert determine_needs_input(filepath) is False

    def test_needs_input_user_last(self, tmp_path: Path) -> None:
        """Test 13: Last message is user -> False (assistant generating)."""
        lines = [
            {
                "type": "user",
                "message": {"role": "user", "content": "hello"},
                "uuid": "msg-u-1",
                "timestamp": "2026-02-05T00:00:00.000Z",
            },
        ]
        filepath = tmp_path / "user_last.jsonl"
        _write_jsonl(filepath, lines)

        assert determine_needs_input(filepath) is False

    def test_needs_input_with_progress(self, tmp_path: Path) -> None:
        """Test 14: Recent progress line within 60s -> False (subagent running)."""
        lines = [
            {
                "type": "user",
                "message": {"role": "user", "content": "do something complex"},
                "uuid": "msg-u-1",
                "timestamp": "2026-02-05T00:00:00.000Z",
            },
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Working on it..."}
                    ],
                },
                "uuid": "msg-a-1",
                "timestamp": "2026-02-05T00:00:10.000Z",
            },
            {
                "type": "progress",
                "content": {"agentId": "sub-1", "status": "running"},
                "timestamp": "2026-02-05T00:00:40.000Z",  # 30s after last msg, within 60s
            },
        ]
        filepath = tmp_path / "with_progress.jsonl"
        _write_jsonl(filepath, lines)

        assert determine_needs_input(filepath) is False

    def test_needs_input_empty_file(self, tmp_path: Path) -> None:
        """Test 15: Empty file -> False."""
        filepath = tmp_path / "empty.jsonl"
        filepath.write_text("")

        assert determine_needs_input(filepath) is False

    def test_needs_input_only_file_snapshots(self, tmp_path: Path) -> None:
        """Test 16: File with only file-history-snapshot lines -> False."""
        lines = [
            {
                "type": "file-history-snapshot",
                "files": {"some_file.py": "content"},
                "timestamp": "2026-02-05T00:00:00.000Z",
            },
            {
                "type": "file-history-snapshot",
                "files": {"another.py": "more content"},
                "timestamp": "2026-02-05T00:01:00.000Z",
            },
        ]
        filepath = tmp_path / "snapshots_only.jsonl"
        _write_jsonl(filepath, lines)

        assert determine_needs_input(filepath) is False
