# T02: JSONL Parser Module

## Summary
Implement the JSONL parser that tail-reads session files, extracts metadata, parses recent messages, and determines if a session needs user input.

## Scope
**Files to create**:
- `src/agentviewer/daemon/jsonl_parser.py`
- `tests/unit/test_jsonl_parser.py`

## Dependencies
- T01 (models, conftest fixtures)

## Detailed Requirements

### Functions to implement

**`tail_jsonl(filepath: Path, n_lines: int = 200) -> list[str]`**
- Efficiently read the last N lines by seeking from end of file
- Read in chunks (8KB) backwards from EOF
- Return list of raw line strings
- Handle: empty file (return []), file smaller than n_lines (return all lines)

**`parse_session_metadata(filepath: Path) -> dict`**
- Read from beginning of file until first `type: "user"` line
- Extract and return: `{"cwd": str, "session_id": str, "git_branch": str, "slug": str}`
- Handle: no user message found (return empty dict), corrupt JSON (skip line)

**`parse_recent_messages(filepath: Path, count: int = 20) -> list[SessionMessage]`**
- Use `tail_jsonl()` to get last lines
- Filter to type "user" and "assistant" lines
- For assistant messages, group by UUID (multiple content blocks)
- Return last `count` logical messages as `SessionMessage` objects
- For assistant messages with multiple blocks, use the last content block's type

**`determine_needs_input(filepath: Path) -> bool`**
- Use `tail_jsonl()` to get last lines
- Apply the algorithm:
  - Last message role == "user" -> False (assistant is generating)
  - Last message role == "assistant" AND last content type == "tool_use" -> False (tool executing)
  - Last message role == "assistant" AND last content type == "text" AND no recent progress lines -> True
  - Recent progress lines (within 60s of last message) -> False (subagent running)

### JSONL line format reference
```json
{"type":"user","message":{"role":"user","content":"..."},"cwd":"/path","sessionId":"uuid","gitBranch":"main","slug":"name","uuid":"msg-id","timestamp":"2026-02-05T00:44:24.874Z"}
{"type":"assistant","message":{"role":"assistant","content":[{"type":"text","text":"..."}]},"uuid":"msg-id","timestamp":"..."}
{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","name":"Write","input":{}}]},"uuid":"msg-id","timestamp":"..."}
{"type":"progress","content":{"agentId":"abc"},"timestamp":"..."}
{"type":"file-history-snapshot",...}
```

### Tests (15+ required)
1. test_tail_jsonl_basic — normal file, last N lines
2. test_tail_jsonl_small_file — file with fewer than N lines
3. test_tail_jsonl_empty_file — empty file returns []
4. test_tail_jsonl_large_file — file with 1000+ lines, verify only last N returned
5. test_parse_metadata_normal — extract cwd, session_id, branch, slug
6. test_parse_metadata_no_user_message — file with only assistant messages
7. test_parse_metadata_corrupt_lines — file with some invalid JSON mixed in
8. test_parse_recent_messages_normal — conversation with user and assistant turns
9. test_parse_recent_messages_dedup_assistant — assistant message with multiple content blocks
10. test_parse_recent_messages_empty_file — returns empty list
11. test_needs_input_assistant_text_last — returns True
12. test_needs_input_assistant_tool_use_last — returns False
13. test_needs_input_user_last — returns False
14. test_needs_input_with_progress — recent progress means False
15. test_needs_input_empty_file — returns False
16. test_needs_input_only_file_snapshots — returns False (no user/assistant messages)

## Acceptance Criteria
- All functions handle edge cases without raising exceptions
- `tail_jsonl` never reads more than necessary from large files
- `uv run pytest tests/unit/test_jsonl_parser.py` passes all 15+ tests
