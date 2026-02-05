from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def sample_user_message_dict() -> dict:
    """A realistic JSONL user message line as dict."""
    return {
        "parentUuid": "00000000-0000-0000-0000-000000000000",
        "isSidechain": False,
        "cwd": "/home/yuwen/projects/myapp",
        "sessionId": "0695cd86-6f78-4bd1-a079-6d043bbb7f9b",
        "version": "2.1.31",
        "gitBranch": "feature/auth",
        "slug": "humble-giggling-piglet",
        "type": "user",
        "message": {
            "role": "user",
            "content": "implement auth middleware for the FastAPI app",
        },
        "uuid": "msg-user-001",
        "timestamp": "2026-02-05T00:44:24.874Z",
    }


@pytest.fixture
def sample_assistant_text_dict() -> dict:
    """Assistant message with a text content block."""
    return {
        "parentUuid": "msg-user-001",
        "isSidechain": False,
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [
                {
                    "type": "text",
                    "text": "I'll implement the authentication middleware for your FastAPI app. Let me start by creating the middleware file.",
                }
            ],
        },
        "uuid": "msg-asst-001",
        "timestamp": "2026-02-05T00:44:30.274Z",
    }


@pytest.fixture
def sample_assistant_tool_use_dict() -> dict:
    """Assistant message with a tool_use content block."""
    return {
        "parentUuid": "msg-user-001",
        "isSidechain": False,
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": "toolu_01ABC123",
                    "name": "Write",
                    "input": {
                        "file_path": "/home/yuwen/projects/myapp/src/middleware.py",
                        "content": "from fastapi import Request\n\nasync def auth_middleware(request: Request, call_next):\n    pass\n",
                    },
                }
            ],
        },
        "uuid": "msg-asst-002",
        "timestamp": "2026-02-05T00:44:35.500Z",
    }


@pytest.fixture
def sample_progress_dict() -> dict:
    """A progress line from the JSONL."""
    return {
        "type": "progress",
        "content": {
            "agentId": "subagent-abc123",
            "status": "running",
            "message": "Analyzing project structure...",
        },
        "timestamp": "2026-02-05T00:44:32.000Z",
    }


@pytest.fixture
def sample_session_jsonl(tmp_path: Path) -> Path:
    """Creates a complete JSONL file with a realistic conversation.

    Contains: user, assistant text, user, assistant tool_use, assistant text.
    """
    session_id = "0695cd86-6f78-4bd1-a079-6d043bbb7f9b"
    lines = [
        # First user message
        {
            "parentUuid": "00000000-0000-0000-0000-000000000000",
            "isSidechain": False,
            "cwd": "/home/yuwen/projects/myapp",
            "sessionId": session_id,
            "version": "2.1.31",
            "gitBranch": "feature/auth",
            "slug": "humble-giggling-piglet",
            "type": "user",
            "message": {
                "role": "user",
                "content": "implement auth middleware for the FastAPI app",
            },
            "uuid": "msg-user-001",
            "timestamp": "2026-02-05T00:44:24.874Z",
        },
        # Assistant text response
        {
            "parentUuid": "msg-user-001",
            "isSidechain": False,
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "text",
                        "text": "I'll implement the authentication middleware. Let me start by examining the project structure.",
                    }
                ],
            },
            "uuid": "msg-asst-001",
            "timestamp": "2026-02-05T00:44:30.274Z",
        },
        # Second user message
        {
            "parentUuid": "msg-asst-001",
            "isSidechain": False,
            "cwd": "/home/yuwen/projects/myapp",
            "sessionId": session_id,
            "version": "2.1.31",
            "gitBranch": "feature/auth",
            "slug": "humble-giggling-piglet",
            "type": "user",
            "message": {
                "role": "user",
                "content": "yes, please go ahead and create the file",
            },
            "uuid": "msg-user-002",
            "timestamp": "2026-02-05T00:45:10.000Z",
        },
        # Assistant tool_use response
        {
            "parentUuid": "msg-user-002",
            "isSidechain": False,
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_01ABC123",
                        "name": "Write",
                        "input": {
                            "file_path": "/home/yuwen/projects/myapp/src/middleware.py",
                            "content": "from fastapi import Request\n\nasync def auth_middleware(request: Request, call_next):\n    token = request.headers.get('Authorization')\n    if not token:\n        raise HTTPException(status_code=401)\n    response = await call_next(request)\n    return response\n",
                        },
                    }
                ],
            },
            "uuid": "msg-asst-002",
            "timestamp": "2026-02-05T00:45:15.000Z",
        },
        # Assistant text follow-up
        {
            "parentUuid": "msg-user-002",
            "isSidechain": False,
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "text",
                        "text": "I've created the authentication middleware file at `src/middleware.py`. It checks for an Authorization header and returns a 401 if not present.",
                    }
                ],
            },
            "uuid": "msg-asst-003",
            "timestamp": "2026-02-05T00:45:20.000Z",
        },
    ]

    jsonl_file = tmp_path / f"{session_id}.jsonl"
    with open(jsonl_file, "w") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")

    return jsonl_file


@pytest.fixture
def sample_claude_dir(tmp_path: Path) -> Path:
    """Creates a ~/.claude-like directory with 2 project dirs, each with 1-2 session JSONL files."""
    claude_dir = tmp_path / ".claude"
    projects_dir = claude_dir / "projects"

    # Project 1: myapp with 2 sessions
    project1_dir = projects_dir / "-home-yuwen-projects-myapp"
    project1_dir.mkdir(parents=True)

    session1_lines = [
        {
            "parentUuid": "00000000-0000-0000-0000-000000000000",
            "isSidechain": False,
            "cwd": "/home/yuwen/projects/myapp",
            "sessionId": "session-aaa-111",
            "version": "2.1.31",
            "gitBranch": "main",
            "slug": "happy-dancing-otter",
            "type": "user",
            "message": {"role": "user", "content": "add user model"},
            "uuid": "msg-u-1",
            "timestamp": "2026-02-05T00:30:00.000Z",
        },
        {
            "parentUuid": "msg-u-1",
            "isSidechain": False,
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "I'll create the user model."}],
            },
            "uuid": "msg-a-1",
            "timestamp": "2026-02-05T00:30:05.000Z",
        },
    ]

    session2_lines = [
        {
            "parentUuid": "00000000-0000-0000-0000-000000000000",
            "isSidechain": False,
            "cwd": "/home/yuwen/projects/myapp",
            "sessionId": "session-aaa-222",
            "version": "2.1.31",
            "gitBranch": "feature/auth",
            "slug": "clever-jumping-fox",
            "type": "user",
            "message": {"role": "user", "content": "implement auth"},
            "uuid": "msg-u-2",
            "timestamp": "2026-02-05T01:00:00.000Z",
        },
    ]

    with open(project1_dir / "session-aaa-111.jsonl", "w") as f:
        for line in session1_lines:
            f.write(json.dumps(line) + "\n")

    with open(project1_dir / "session-aaa-222.jsonl", "w") as f:
        for line in session2_lines:
            f.write(json.dumps(line) + "\n")

    # Also create a memory subdirectory that should be ignored
    (project1_dir / "memory").mkdir()
    (project1_dir / "memory" / "notes.md").write_text("project memory")

    # Project 2: webapp with 1 session
    project2_dir = projects_dir / "-home-yuwen-projects-webapp"
    project2_dir.mkdir(parents=True)

    session3_lines = [
        {
            "parentUuid": "00000000-0000-0000-0000-000000000000",
            "isSidechain": False,
            "cwd": "/home/yuwen/projects/webapp",
            "sessionId": "session-bbb-111",
            "version": "2.1.31",
            "gitBranch": "develop",
            "slug": "quiet-sleeping-cat",
            "type": "user",
            "message": {"role": "user", "content": "fix the login page"},
            "uuid": "msg-u-3",
            "timestamp": "2026-02-05T02:00:00.000Z",
        },
        {
            "parentUuid": "msg-u-3",
            "isSidechain": False,
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_02XYZ",
                        "name": "Read",
                        "input": {"file_path": "/home/yuwen/projects/webapp/src/login.py"},
                    }
                ],
            },
            "uuid": "msg-a-3",
            "timestamp": "2026-02-05T02:00:05.000Z",
        },
    ]

    with open(project2_dir / "session-bbb-111.jsonl", "w") as f:
        for line in session3_lines:
            f.write(json.dumps(line) + "\n")

    return claude_dir


@pytest.fixture
def sample_git_repo(tmp_path: Path) -> Path:
    """Creates a git repo with a committed file and an uncommitted modification."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()

    # Initialize git repo
    subprocess.run(
        ["git", "init"],
        cwd=repo_dir,
        capture_output=True,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo_dir,
        capture_output=True,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=repo_dir,
        capture_output=True,
        check=True,
    )

    # Create and commit a file
    hello_file = repo_dir / "hello.py"
    hello_file.write_text('def greet():\n    return "Hello, World!"\n')
    subprocess.run(
        ["git", "add", "hello.py"],
        cwd=repo_dir,
        capture_output=True,
        check=True,
    )
    subprocess.run(
        ["git", "commit", "-m", "Initial commit"],
        cwd=repo_dir,
        capture_output=True,
        check=True,
    )

    # Make an uncommitted modification
    hello_file.write_text(
        'def greet(name: str = "World"):\n    return f"Hello, {name}!"\n\n\ndef farewell():\n    return "Goodbye!"\n'
    )

    return repo_dir
