# T09: Dashboard App + Templates

## Summary
Implement the dashboard web application with HTMX-powered live polling, session cards, expandable diffs, and Windsurf links.

## Scope
**Files to create**:
- `src/agentviewer/dashboard/app.py`
- `scripts/run_dashboard.py`
- `src/agentviewer/dashboard/templates/base.html`
- `src/agentviewer/dashboard/templates/index.html`
- `src/agentviewer/dashboard/templates/partials/session_list.html`
- `src/agentviewer/dashboard/templates/partials/session_card.html`
- `src/agentviewer/dashboard/templates/partials/diff_full.html`
- `src/agentviewer/dashboard/static/style.css`
- `tests/unit/test_dashboard_api.py`

## Dependencies
- T07 (dashboard config)
- T08 (dashboard poller)

## Detailed Requirements

### app.py

FastAPI app with:
- Jinja2 template rendering
- Static files serving
- Background task for polling (started on app startup)

**`GET /`**
- Render `index.html` (main page)
- Page includes HTMX `<script>` from CDN
- Contains `div#session-list` that auto-polls

**`GET /api/sessions`**
- Get all sessions from poller's latest data
- Render `partials/session_list.html`
- Return HTML (not JSON) — this is an HTMX partial

**`GET /api/sessions/{hostname}/{session_id}/diff`**
- Fetch full diff from the appropriate daemon: `http://{address}:{port}/sessions/{session_id}/diff`
- Syntax-highlight the raw_diff using Pygments (DiffLexer + HtmlFormatter)
- Render `partials/diff_full.html`
- Return HTML partial

### Templates

**base.html**:
```html
<!DOCTYPE html>
<html>
<head>
    <title>AgentViewer</title>
    <script src="https://unpkg.com/htmx.org@2.0.4"></script>
    <link rel="stylesheet" href="/static/style.css">
</head>
<body>
    {% block content %}{% endblock %}
</body>
</html>
```

**index.html**:
```html
{% extends "base.html" %}
{% block content %}
<header>
    <h1>AgentViewer</h1>
</header>
<main>
    <div id="session-list"
         hx-get="/api/sessions"
         hx-trigger="load, every 30s"
         hx-swap="innerHTML">
        <p>Loading sessions...</p>
    </div>
</main>
{% endblock %}
```

**partials/session_list.html**:
- If no sessions: show "No active sessions found"
- If errors: show workstation connection errors
- For each session: include session_card.html

**partials/session_card.html**:
- Status badge: "NEEDS INPUT" (class `badge-needs-input`), "ACTIVE" (class `badge-active`), "IDLE" (class `badge-idle`)
- Hostname, worktree path, git branch
- Windsurf link: `<a href="{{ session.windsurf_link }}">Open in Windsurf</a>`
- Diff summary line: "N files, +N -N" — clickable to expand
- `hx-get="/api/sessions/{{ session.hostname }}/{{ session.session_id }}/diff"` on click
- Target: `div#diff-{{ session.session_id }}`

**partials/diff_full.html**:
- `<pre>` with Pygments-highlighted diff HTML

### style.css
- Card layout with border, padding, margin
- `.badge-needs-input`: red/orange background, white text, CSS pulse animation
- `.badge-active`: green background
- `.badge-idle`: gray background
- `.session-card.needs-input`: subtle left border highlight
- Monospace for `.worktree-path`, `.git-branch`, `.diff-content`
- Responsive layout
- Pygments CSS classes for diff highlighting

### scripts/run_dashboard.py
```python
import uvicorn
from agentviewer.dashboard.config import load_config

config = load_config()
uvicorn.run("agentviewer.dashboard.app:app", host="0.0.0.0", port=config.dashboard_port)
```

### Tests (8+ required)
1. test_index_page — GET / returns 200, contains "AgentViewer", includes HTMX script
2. test_sessions_partial_with_data — GET /api/sessions returns HTML with session cards
3. test_sessions_partial_empty — GET /api/sessions returns "No active sessions"
4. test_sessions_partial_needs_input — session card has badge-needs-input class
5. test_session_diff_expand — GET /api/sessions/{host}/{id}/diff returns highlighted HTML
6. test_static_css_served — GET /static/style.css returns 200
7. test_sessions_sorted_correctly — NEEDS_INPUT sessions appear first
8. test_windsurf_link_present — session card contains correct windsurf:// link

Mock the DaemonPoller in all tests.

## Acceptance Criteria
- Dashboard renders in a browser with no JavaScript errors
- HTMX polling works (session list refreshes every 30s)
- Click-to-expand diff works
- "NEEDS INPUT" badge is visually prominent
- Windsurf links are clickable
- `uv run pytest tests/unit/test_dashboard_api.py` passes all 8+ tests
