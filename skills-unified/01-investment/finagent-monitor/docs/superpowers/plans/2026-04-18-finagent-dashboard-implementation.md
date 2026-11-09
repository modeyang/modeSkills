# FinAgent Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local read-only dashboard that shows FinAgent content as a live feed on the left and the full processing trace for a selected item on the right, refreshing every 60 seconds from the existing v3 SQLite fact-store.

**Architecture:** Add a small stdlib-only Python web app under `scripts/dashboard/` that reads directly from `scripts/v3/data/finagent_monitor_v3.db`. Keep all business logic in `queries.py`, keep HTTP routing thin in `app.py`, and keep UI rendering simple with file-based templates plus a small static JS/CSS layer.

**Tech Stack:** Python 3, `sqlite3`, `wsgiref.simple_server`, `string.Template`, server-rendered HTML, vanilla JavaScript, existing `unittest` test style.

---

## File Structure

```text
docs/superpowers/plans/2026-04-18-finagent-dashboard-implementation.md

scripts/dashboard/
├── __init__.py
├── app.py
├── queries.py
├── render.py
├── static/
│   ├── dashboard.css
│   └── dashboard.js
├── templates/
│   ├── index.html
│   └── trace_detail.html
└── tests/
    ├── __init__.py
    ├── test_queries.py
    └── test_app.py

README.md
scripts/v3/README.md
```

### File Responsibilities

- `scripts/dashboard/queries.py`
  Read-only SQL, status derivation, feed row shaping, trace detail shaping.

- `scripts/dashboard/render.py`
  File-based template loading and HTML assembly. No SQL and no HTTP concerns.

- `scripts/dashboard/app.py`
  HTTP routes for `/`, `/api/feed`, `/api/trace/<id>`, and `/static/*`.

- `scripts/dashboard/static/dashboard.js`
  Polling, feed refresh, row selection, detail refresh, non-jumping update behavior.

- `scripts/dashboard/static/dashboard.css`
  Dual-column layout, feed cards, status chips, trace step styling.

- `scripts/dashboard/tests/test_queries.py`
  Query/view contract tests against a temporary SQLite database.

- `scripts/dashboard/tests/test_app.py`
  Route, JSON payload, HTML shell, and polling contract tests.

- `README.md`, `scripts/v3/README.md`
  How to launch and what the dashboard is for.

---

## Task 1: Scaffold Dashboard Package And Fixtures

**Files:**
- Create: `scripts/dashboard/__init__.py`
- Create: `scripts/dashboard/tests/__init__.py`
- Create: `scripts/dashboard/tests/test_queries.py`
- Create: `scripts/dashboard/tests/test_app.py`

- [ ] **Step 1: Write the failing query fixture test scaffold**

```python
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest


class DashboardQueryFixtureTest(unittest.TestCase):
    def test_fixture_db_contains_minimum_dashboard_tables(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE raw_events(id INTEGER PRIMARY KEY, source TEXT)")
            conn.execute("CREATE TABLE normalized_posts(raw_event_id INTEGER UNIQUE)")
            conn.execute("CREATE TABLE content_enrichments(raw_event_id INTEGER PRIMARY KEY)")
            conn.execute("CREATE TABLE fact_signals(id INTEGER PRIMARY KEY, raw_event_id INTEGER)")
            conn.commit()
            tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            self.assertIn("raw_events", tables)
            self.assertIn("fact_signals", tables)
```

- [ ] **Step 2: Run the query scaffold test to verify discovery works**

Run: `python3 -m unittest scripts.dashboard.tests.test_queries -v`
Expected: `FAIL` because the file or test class does not exist yet.

- [ ] **Step 3: Create the minimal package and test files**

```python
# scripts/dashboard/__init__.py
"""FinAgent dashboard package."""
```

```python
# scripts/dashboard/tests/__init__.py
"""Dashboard test package."""
```

Copy the fixture test into `scripts/dashboard/tests/test_queries.py`, and add a matching `test_app.py` with:

```python
import unittest


class DashboardAppSmokeTest(unittest.TestCase):
    def test_app_test_module_is_discoverable(self) -> None:
        self.assertTrue(True)
```

- [ ] **Step 4: Run the scaffold tests again**

Run: `python3 -m unittest scripts.dashboard.tests.test_queries scripts.dashboard.tests.test_app -v`
Expected: `PASS` for the fixture test and the smoke pass in `test_app.py`.

- [ ] **Step 5: Commit the scaffold**

```bash
git add scripts/dashboard/__init__.py scripts/dashboard/tests/__init__.py scripts/dashboard/tests/test_queries.py scripts/dashboard/tests/test_app.py
git commit -m "test: scaffold finagent dashboard package"
```

---

## Task 2: Build Feed Queries First

**Files:**
- Modify: `scripts/dashboard/tests/test_queries.py`
- Create: `scripts/dashboard/queries.py`

- [ ] **Step 1: Write the failing feed query contract test**

Add this test:

```python
from scripts.dashboard.queries import fetch_feed_rows


def seed_feed_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE raw_events(
            id INTEGER PRIMARY KEY,
            source TEXT,
            source_post_id TEXT,
            author_username TEXT,
            author_name TEXT,
            created_at TEXT,
            fetched_at TEXT,
            raw_json TEXT
        )
        """
    )
    conn.execute("CREATE TABLE normalized_posts(raw_event_id INTEGER UNIQUE, canonical_text TEXT)")
    conn.execute("CREATE TABLE content_enrichments(raw_event_id INTEGER PRIMARY KEY, status TEXT)")
    conn.execute(
        """
        CREATE TABLE fact_signals(
            id INTEGER PRIMARY KEY,
            raw_event_id INTEGER,
            signal_type TEXT,
            score REAL,
            generated_at TEXT
        )
        """
    )
    conn.execute(
        """
        INSERT INTO raw_events(id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json)
        VALUES(1, 'bird', 'abc', 'alpha', 'Alpha', '2026-04-18T09:00:00+00:00', '2026-04-18T09:01:00+00:00', '{"text":"raw"}')
        """
    )
    conn.execute("INSERT INTO normalized_posts(raw_event_id, canonical_text) VALUES(1, 'normalized text')")
    conn.execute("INSERT INTO content_enrichments(raw_event_id, status) VALUES(1, 'success')")
    conn.execute(
        "INSERT INTO fact_signals(id, raw_event_id, signal_type, score, generated_at) VALUES(11, 1, 'alpha_candidate', 82.0, '2026-04-18T09:02:00+00:00')"
    )
    conn.commit()


def create_report_fixture(report_dir: Path) -> None:
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "FinAgent-v3-intraday-20260418-0905.md").write_text(
        "source_post_id=abc\nalpha_candidate",
        encoding="utf-8",
    )


class DashboardFeedQueryTest(unittest.TestCase):
    def test_fetch_feed_rows_returns_status_and_signal_summary(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            report_dir = Path(td) / "reports"
            conn = sqlite3.connect(db_path)
            seed_feed_db(conn)
            conn.close()
            create_report_fixture(report_dir)

            rows = fetch_feed_rows(db_path, report_dir=report_dir, limit=10)

            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["raw_event_id"], 1)
            self.assertEqual(rows[0]["status"], "reported")
            self.assertEqual(rows[0]["latest_signal_type"], "alpha_candidate")
            self.assertEqual(rows[0]["latest_signal_score"], 82.0)
```

- [ ] **Step 2: Run the feed query test and verify it fails correctly**

Run: `python3 -m unittest scripts.dashboard.tests.test_queries.DashboardFeedQueryTest -v`
Expected: `FAIL` with `ModuleNotFoundError` or missing `fetch_feed_rows`.

- [ ] **Step 3: Implement the minimal feed query logic**

Create `scripts/dashboard/queries.py` with:

```python
from __future__ import annotations

import json
import sqlite3
from pathlib import Path


def _connect(db_path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _collect_report_modes(report_dir: Path, source_post_id: str | None) -> list[str]:
    if not source_post_id or not report_dir.exists():
        return []
    matches: list[str] = []
    for path in sorted(report_dir.glob("FinAgent-v3-*.md")):
        content = path.read_text(encoding="utf-8")
        if source_post_id not in content:
            continue
        name = path.name.lower()
        if "intraday" in name:
            matches.append("intraday")
        elif "premarket" in name:
            matches.append("premarket")
        elif "eod" in name:
            matches.append("eod")
    return matches


def _derive_status(row: sqlite3.Row, report_modes: list[str]) -> str:
    if report_modes:
        return "reported"
    if row["has_signal"]:
        return "scored"
    if row["has_enrichment"]:
        return "enriched"
    if row["has_normalized"]:
        return "normalized"
    return "ingested"


def fetch_feed_rows(db_path: Path | str, report_dir: Path, limit: int = 50) -> list[dict[str, object]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
                r.id AS raw_event_id,
                r.source,
                r.source_post_id,
                r.author_username,
                r.author_name,
                r.created_at,
                r.fetched_at,
                r.raw_json,
                np.raw_event_id IS NOT NULL AS has_normalized,
                ce.raw_event_id IS NOT NULL AS has_enrichment,
                fs.raw_event_id IS NOT NULL AS has_signal,
                fs.signal_type AS latest_signal_type,
                fs.score AS latest_signal_score
            FROM raw_events r
            LEFT JOIN normalized_posts np ON np.raw_event_id = r.id
            LEFT JOIN content_enrichments ce ON ce.raw_event_id = r.id
            LEFT JOIN fact_signals fs ON fs.id = (
                SELECT id FROM fact_signals WHERE raw_event_id = r.id ORDER BY generated_at DESC, id DESC LIMIT 1
            )
            ORDER BY COALESCE(r.fetched_at, r.created_at) DESC, r.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        result = []
        for row in rows:
            raw_payload = json.loads(row["raw_json"] or "{}")
            report_modes = _collect_report_modes(report_dir, row["source_post_id"])
            result.append(
                {
                    "raw_event_id": row["raw_event_id"],
                    "source": row["source"],
                    "source_post_id": row["source_post_id"],
                    "author": row["author_name"] or row["author_username"] or "unknown",
                    "author_username": row["author_username"] or "unknown",
                    "created_at": row["created_at"] or "",
                    "fetched_at": row["fetched_at"] or "",
                    "raw_excerpt": str(raw_payload.get("text") or "")[:180],
                    "status": _derive_status(row, report_modes),
                    "report_modes": report_modes,
                    "latest_signal_type": row["latest_signal_type"],
                    "latest_signal_score": row["latest_signal_score"],
                }
            )
        return result
    finally:
        conn.close()
```

- [ ] **Step 4: Run the feed query tests**

Run: `python3 -m unittest scripts.dashboard.tests.test_queries.DashboardFeedQueryTest -v`
Expected: `PASS`

- [ ] **Step 5: Commit the feed query layer**

```bash
git add scripts/dashboard/queries.py scripts/dashboard/tests/test_queries.py
git commit -m "feat: add finagent dashboard feed queries"
```

---

## Task 3: Build Trace Detail Queries

**Files:**
- Modify: `scripts/dashboard/tests/test_queries.py`
- Modify: `scripts/dashboard/queries.py`

- [ ] **Step 1: Write the failing trace detail test**

Add this test:

```python
from scripts.dashboard.queries import fetch_trace_detail


class DashboardTraceQueryTest(unittest.TestCase):
    def test_fetch_trace_detail_returns_four_stages(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            report_dir = Path(td) / "reports"
            conn = sqlite3.connect(db_path)
            seed_feed_db(conn)
            conn.execute(
                """
                CREATE TABLE event_members(event_key TEXT, raw_event_id INTEGER, created_at TEXT)
                """
            )
            conn.execute(
                """
                CREATE TABLE content_enrichments(
                    raw_event_id INTEGER PRIMARY KEY,
                    link_meta_json TEXT,
                    image_ocr_json TEXT,
                    video_meta_json TEXT,
                    status TEXT,
                    error_text TEXT,
                    updated_at TEXT
                )
                """
            )
            conn.execute("DELETE FROM content_enrichments")
            conn.execute(
                """
                INSERT INTO content_enrichments(raw_event_id, link_meta_json, image_ocr_json, video_meta_json, status, error_text, updated_at)
                VALUES(1, '[{\"title\":\"Link title\",\"summary\":\"Summary\"}]', '[]', '[]', 'success', NULL, '2026-04-18T09:02:00+00:00')
                """
            )
            conn.execute("ALTER TABLE fact_signals ADD COLUMN event_key TEXT")
            conn.execute("UPDATE fact_signals SET event_key='evt-1' WHERE id=11")
            conn.execute("INSERT INTO event_members(event_key, raw_event_id, created_at) VALUES('evt-1', 1, '2026-04-18T09:02:00+00:00')")
            conn.commit()
            conn.close()
            create_report_fixture(report_dir)

            detail = fetch_trace_detail(db_path, raw_event_id=1, report_dir=report_dir)

            self.assertEqual(detail["raw_event_id"], 1)
            self.assertIn("input", detail["stages"])
            self.assertIn("normalized", detail["stages"])
            self.assertIn("enrichment", detail["stages"])
            self.assertIn("result", detail["stages"])
            self.assertEqual(detail["stages"]["enrichment"]["status"], "success")
            self.assertEqual(detail["stages"]["result"]["signal_type"], "alpha_candidate")
            self.assertEqual(detail["stages"]["result"]["report_modes"], ["intraday"])
```

- [ ] **Step 2: Run the trace detail test and verify it fails**

Run: `python3 -m unittest scripts.dashboard.tests.test_queries.DashboardTraceQueryTest -v`
Expected: `FAIL` because `fetch_trace_detail` does not exist yet.

- [ ] **Step 3: Implement the minimal trace detail query**

Extend `scripts/dashboard/queries.py` with:

```python
def _safe_json(value: str | None, fallback: object) -> object:
    try:
        return json.loads(value) if value else fallback
    except json.JSONDecodeError:
        return fallback


def fetch_trace_detail(db_path: Path | str, raw_event_id: int, report_dir: Path) -> dict[str, object] | None:
    conn = _connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT
                r.id AS raw_event_id,
                r.source,
                r.source_post_id,
                r.author_username,
                r.author_name,
                r.created_at,
                r.fetched_at,
                r.raw_json,
                np.canonical_text,
                np.normalized_text_hash,
                np.links_json,
                np.image_urls_json,
                np.video_urls_json,
                np.referenced_post_ids_json,
                np.is_reply,
                np.is_repost,
                ce.link_meta_json,
                ce.image_ocr_json,
                ce.video_meta_json,
                ce.status AS enrichment_status,
                ce.error_text AS enrichment_error,
                fs.signal_type,
                fs.score,
                fs.event_key
            FROM raw_events r
            LEFT JOIN normalized_posts np ON np.raw_event_id = r.id
            LEFT JOIN content_enrichments ce ON ce.raw_event_id = r.id
            LEFT JOIN fact_signals fs ON fs.id = (
                SELECT id FROM fact_signals WHERE raw_event_id = r.id ORDER BY generated_at DESC, id DESC LIMIT 1
            )
            WHERE r.id = ?
            """,
            (raw_event_id,),
        ).fetchone()
        if row is None:
            return None

        raw_payload = _safe_json(row["raw_json"], {})
        report_modes = _collect_report_modes(report_dir, row["source_post_id"])
        return {
            "raw_event_id": row["raw_event_id"],
            "stages": {
                "input": {
                    "source": row["source"],
                    "source_post_id": row["source_post_id"],
                    "author": row["author_name"] or row["author_username"] or "unknown",
                    "created_at": row["created_at"],
                    "fetched_at": row["fetched_at"],
                    "raw_text": raw_payload.get("text", ""),
                    "raw_payload": raw_payload,
                },
                "normalized": {
                    "canonical_text": row["canonical_text"] or "",
                    "normalized_text_hash": row["normalized_text_hash"] or "",
                    "links": _safe_json(row["links_json"], []),
                    "image_urls": _safe_json(row["image_urls_json"], []),
                    "video_urls": _safe_json(row["video_urls_json"], []),
                    "referenced_post_ids": _safe_json(row["referenced_post_ids_json"], []),
                    "is_reply": bool(row["is_reply"]),
                    "is_repost": bool(row["is_repost"]),
                },
                "enrichment": {
                    "link_meta": _safe_json(row["link_meta_json"], []),
                    "image_ocr": _safe_json(row["image_ocr_json"], []),
                    "video_meta": _safe_json(row["video_meta_json"], []),
                    "status": row["enrichment_status"] or "missing",
                    "error_text": row["enrichment_error"] or "",
                },
                "result": {
                    "signal_type": row["signal_type"],
                    "score": row["score"],
                    "event_key": row["event_key"],
                    "report_modes": report_modes,
                    "final_status": _derive_status(row, report_modes),
                },
            },
        }
    finally:
        conn.close()
```

- [ ] **Step 4: Run the full query test file**

Run: `python3 -m unittest scripts.dashboard.tests.test_queries -v`
Expected: `PASS`

- [ ] **Step 5: Commit the trace detail layer**

```bash
git add scripts/dashboard/queries.py scripts/dashboard/tests/test_queries.py
git commit -m "feat: add finagent dashboard trace queries"
```

---

## Task 4: Add HTTP Routes And JSON Endpoints

**Files:**
- Modify: `scripts/dashboard/tests/test_app.py`
- Create: `scripts/dashboard/app.py`

- [ ] **Step 1: Write the failing app route tests**

Add this test:

```python
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.dashboard.app import DashboardApp


class DashboardAppRouteTest(unittest.TestCase):
    def test_api_feed_returns_json_payload(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            # reuse seed helper from test_queries.py
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)

            status, headers, body = app.handle_json("/api/feed")

            self.assertEqual(status, "200 OK")
            self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
            payload = json.loads(body.decode("utf-8"))
            self.assertIn("items", payload)
            self.assertEqual(payload["items"][0]["raw_event_id"], 1)

    def test_api_trace_returns_404_for_missing_item(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)

            status, headers, body = app.handle_json("/api/trace/999")

            self.assertEqual(status, "404 Not Found")
```

- [ ] **Step 2: Run the app tests and verify they fail**

Run: `python3 -m unittest scripts.dashboard.tests.test_app -v`
Expected: `FAIL` because `DashboardApp` does not exist yet.

- [ ] **Step 3: Implement the minimal HTTP app**

Create `scripts/dashboard/app.py` with:

```python
from __future__ import annotations

import json
from pathlib import Path
from wsgiref.simple_server import make_server

from .queries import fetch_feed_rows, fetch_trace_detail
from .render import render_index


class DashboardApp:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.report_dir = self.db_path.parent.parent / "reports"

    def handle_json(self, path: str) -> tuple[str, dict[str, str], bytes]:
        if path == "/api/feed":
            payload = {"items": fetch_feed_rows(self.db_path, report_dir=self.report_dir, limit=100)}
            return "200 OK", {"Content-Type": "application/json; charset=utf-8"}, json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if path.startswith("/api/trace/"):
            raw_event_id = int(path.rsplit("/", 1)[1])
            detail = fetch_trace_detail(self.db_path, raw_event_id, report_dir=self.report_dir)
            if detail is None:
                return "404 Not Found", {"Content-Type": "application/json; charset=utf-8"}, b'{"error":"not_found"}'
            return "200 OK", {"Content-Type": "application/json; charset=utf-8"}, json.dumps(detail, ensure_ascii=False).encode("utf-8")
        return "404 Not Found", {"Content-Type": "application/json; charset=utf-8"}, b'{"error":"not_found"}'

    def wsgi_app(self, environ, start_response):
        path = environ.get("PATH_INFO", "/")
        if path == "/":
            html = render_index()
            start_response("200 OK", [("Content-Type", "text/html; charset=utf-8")])
            return [html.encode("utf-8")]

        status, headers, body = self.handle_json(path)
        start_response(status, list(headers.items()))
        return [body]


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    db_path = root / "v3" / "data" / "finagent_monitor_v3.db"
    app = DashboardApp(db_path)
    with make_server("127.0.0.1", 8765, app.wsgi_app) as server:
        print("FinAgent dashboard running at http://127.0.0.1:8765")
        server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run the app tests**

Run: `python3 -m unittest scripts.dashboard.tests.test_app -v`
Expected: `PASS`

- [ ] **Step 5: Commit the route layer**

```bash
git add scripts/dashboard/app.py scripts/dashboard/tests/test_app.py
git commit -m "feat: add finagent dashboard json routes"
```

---

## Task 5: Build HTML Shell, Templates, And 60s Polling

**Files:**
- Create: `scripts/dashboard/render.py`
- Create: `scripts/dashboard/templates/index.html`
- Create: `scripts/dashboard/templates/trace_detail.html`
- Create: `scripts/dashboard/static/dashboard.css`
- Create: `scripts/dashboard/static/dashboard.js`
- Modify: `scripts/dashboard/tests/test_app.py`
- Modify: `scripts/dashboard/app.py`

- [ ] **Step 1: Write the failing HTML shell and polling tests**

Extend `test_app.py` with:

```python
class DashboardShellTest(unittest.TestCase):
    def test_root_page_contains_feed_and_trace_shell(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)

            chunks = app.wsgi_app({"PATH_INFO": "/"}, lambda status, headers: None)
            html = b"".join(chunks).decode("utf-8")

            self.assertIn("Live Feed", html)
            self.assertIn("Trace Detail", html)
            self.assertIn("/static/dashboard.js", html)
            self.assertIn("/static/dashboard.css", html)

    def test_dashboard_js_uses_60_second_polling(self) -> None:
        js_path = Path("scripts/dashboard/static/dashboard.js")
        self.assertTrue(js_path.exists())
        content = js_path.read_text(encoding="utf-8")
        self.assertIn("60000", content)
```

- [ ] **Step 2: Run the shell tests and verify they fail**

Run: `python3 -m unittest scripts.dashboard.tests.test_app.DashboardShellTest -v`
Expected: `FAIL` because render/static files do not exist yet.

- [ ] **Step 3: Implement the minimal renderer and assets**

Create `scripts/dashboard/render.py`:

```python
from __future__ import annotations

from pathlib import Path
from string import Template


ROOT = Path(__file__).resolve().parent


def _read_template(name: str) -> str:
    return (ROOT / "templates" / name).read_text(encoding="utf-8")


def render_index() -> str:
    template = Template(_read_template("index.html"))
    return template.substitute(title="FinAgent Dashboard")
```

Create `scripts/dashboard/templates/index.html`:

```html
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>${title}</title>
    <link rel="stylesheet" href="/static/dashboard.css" />
  </head>
  <body>
    <main class="layout">
      <section class="feed-panel">
        <header><h1>Live Feed</h1></header>
        <div id="feed-list"></div>
      </section>
      <section class="detail-panel">
        <header><h1>Trace Detail</h1></header>
        <div id="trace-detail">请选择一条内容</div>
      </section>
    </main>
    <script src="/static/dashboard.js"></script>
  </body>
</html>
```

Create `scripts/dashboard/static/dashboard.js`:

```javascript
const POLL_INTERVAL_MS = 60000;
window.setInterval(() => {
  void fetch("/api/feed");
}, POLL_INTERVAL_MS);
```

Create `scripts/dashboard/static/dashboard.css` with:

- fixed two-column layout
- feed card styles
- status chip styles
- trace stage card styles
- mobile fallback below `960px`

Update `scripts/dashboard/app.py` so `/static/dashboard.css` and `/static/dashboard.js` are served from disk.

- [ ] **Step 4: Run the full app test file**

Run: `python3 -m unittest scripts.dashboard.tests.test_app -v`
Expected: `PASS`

- [ ] **Step 5: Commit the dashboard shell**

```bash
git add scripts/dashboard/render.py scripts/dashboard/templates/index.html scripts/dashboard/templates/trace_detail.html scripts/dashboard/static/dashboard.css scripts/dashboard/static/dashboard.js scripts/dashboard/app.py scripts/dashboard/tests/test_app.py
git commit -m "feat: add finagent dashboard shell and polling"
```

---

## Task 6: Connect Real Feed Refresh And Trace Detail Selection

**Files:**
- Modify: `scripts/dashboard/static/dashboard.js`
- Modify: `scripts/dashboard/static/dashboard.css`
- Modify: `scripts/dashboard/tests/test_app.py`
- Modify: `scripts/dashboard/templates/index.html`
- Modify: `scripts/dashboard/render.py`

- [ ] **Step 1: Write the failing interaction contract test**

Add a string-level UI contract test:

```python
class DashboardInteractionContractTest(unittest.TestCase):
    def test_root_page_contains_stable_selection_hooks(self) -> None:
        html = render_index()
        self.assertIn('id="feed-list"', html)
        self.assertIn('id="trace-detail"', html)
        self.assertIn('data-selected-id', html)
```

Also add a JS contract assertion:

```python
def test_dashboard_js_refreshes_feed_without_forcing_scroll_jump(self) -> None:
    content = Path("scripts/dashboard/static/dashboard.js").read_text(encoding="utf-8")
    self.assertIn("selectedRawEventId", content)
    self.assertIn("refreshFeed", content)
    self.assertIn("refreshTraceDetail", content)
```

- [ ] **Step 2: Run the interaction tests and verify they fail**

Run: `python3 -m unittest scripts.dashboard.tests.test_app.DashboardInteractionContractTest -v`
Expected: `FAIL` because the hooks are not present yet.

- [ ] **Step 3: Implement the minimal interaction logic**

Update `index.html` so the detail panel stores selection state:

```html
<section class="detail-panel" data-selected-id="">
  <header><h1>Trace Detail</h1></header>
  <div id="trace-detail">请选择一条内容</div>
</section>
```

Update `dashboard.js` to:

- fetch `/api/feed`
- render feed cards into `#feed-list`
- store `selectedRawEventId`
- fetch `/api/trace/<id>` on row click
- on each 60s refresh, keep the currently selected item open if still present
- show a non-blocking “有新内容进入” hint if new rows arrive

Keep the code simple. No framework and no virtual DOM.

- [ ] **Step 4: Run the complete dashboard test suite**

Run: `python3 -m unittest scripts.dashboard.tests.test_queries scripts.dashboard.tests.test_app -v`
Expected: `PASS`

- [ ] **Step 5: Commit the live interaction layer**

```bash
git add scripts/dashboard/templates/index.html scripts/dashboard/static/dashboard.js scripts/dashboard/static/dashboard.css scripts/dashboard/tests/test_app.py scripts/dashboard/render.py
git commit -m "feat: add finagent dashboard live feed interactions"
```

---

## Task 7: Document Launch And Manual Verification

**Files:**
- Modify: `README.md`
- Modify: `scripts/v3/README.md`

- [ ] **Step 1: Write the failing documentation checklist as comments in the plan task**

Checklist to satisfy:

- root README mentions dashboard purpose and launch command
- v3 README mentions dashboard is read-only and separate from pipeline
- manual verification steps are explicit

- [ ] **Step 2: Add the minimal docs**

Add to `README.md`:

```markdown
## Dashboard

Run the local read-only dashboard:

```bash
python3 scripts/dashboard/app.py
```

Open `http://127.0.0.1:8765`.
```

Add to `scripts/v3/README.md`:

```markdown
Dashboard:

```bash
python3 scripts/dashboard/app.py
```

The dashboard is read-only. It observes the existing SQLite fact-store and does not modify ingestion, scoring, or reports.
```

- [ ] **Step 3: Run the automated regression tests**

Run:

```bash
python3 -m unittest scripts.dashboard.tests.test_queries scripts.dashboard.tests.test_app -v
python3 -m unittest discover -s scripts/v3/tests -p "test_*.py"
```

Expected:
- dashboard tests: `OK`
- existing v3 tests: still `OK`

- [ ] **Step 4: Run the manual smoke test**

Run:

```bash
python3 scripts/dashboard/app.py
```

Manual checks:
- root page loads
- left feed shows recent rows from `scripts/v3/data/finagent_monitor_v3.db`
- selecting a row loads 4-stage detail
- page refresh after 60 seconds updates feed without clearing current selection

- [ ] **Step 5: Commit the docs and verification updates**

```bash
git add README.md scripts/v3/README.md
git commit -m "docs: add finagent dashboard usage"
```

---

## Review Notes

- Keep SQL assembly in `queries.py`. Do not leak SQL into `app.py`.
- Keep template rendering in `render.py`. Do not build HTML strings inside route handlers.
- Do not add write paths, rerun controls, or threshold editors in this implementation.
- If report membership cannot be derived cleanly from current data model in the first pass, ship `scored` and `event-linked` accurately first, then add explicit report mapping in a follow-up patch within the same task sequence.
