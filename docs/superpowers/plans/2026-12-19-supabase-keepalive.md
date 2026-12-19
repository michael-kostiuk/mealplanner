# Supabase Keepalive Heartbeat Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The backend runs a real read query against Postgres every 6 hours so the free-plan Supabase project is never paused for inactivity.

**Architecture:** A daemon thread in a new `app/keepalive.py` waits on a `threading.Event` for the interval, then runs one query through the owner session factory; started from `startup_event`, stopped by a new shutdown handler.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy 2.0 (sync engine), pytest.

**Spec:** `docs/superpowers/specs/2026-12-19-supabase-keepalive-design.md`

## Global Constraints

- Interval: 6 hours (`6 * 60 * 60` seconds); wait first, never query at start.
- Query: `SELECT 1 FROM recipes LIMIT 1` through a `session_factory` (never `SessionLocal()` directly).
- Success: `logger.info`; failure: `logger.warning` with the error; the heartbeat never raises.
- Logging via the `logging` module only (no `print`).
- Tests run only in Docker: `docker compose run --rm --no-deps be pytest ...` (with `dbmp` up).
- No git commits: the user commits manually.

## Review Focus

- Postgres unreachable or paused (the outage this exists for): ping logs a warning and returns `False`, loop keeps running — `test_ping_failure_logs_warning_and_returns_false`.
- App starts in tests or on deploy: no query before the first interval elapses — `test_keepalive_waits_before_first_ping`.
- App shutdown / redeploy: stop returns promptly even mid-wait (not after 6 hours) — covered by `test_keepalive_waits_before_first_ping` (stop with a 60 s interval must join within 2 s).
- A ping that fails must not end the loop: next interval pings again — `test_keepalive_pings_every_interval_and_stops` (fake ping returns `False`, loop still reaches ≥2 calls).

---

### Task 1: Keepalive heartbeat

**Files:**
- Create: `app/keepalive.py`
- Modify: `app/main.py` (startup handler: start heartbeat; new shutdown handler: stop it)
- Test: `tests/test_keepalive.py`

**Interfaces:**
- Produces:
  - `INTERVAL_SECONDS: int = 6 * 60 * 60`
  - `ping(session_factory: sessionmaker) -> bool`
  - `start_keepalive(session_factory: sessionmaker, interval_seconds: float = INTERVAL_SECONDS) -> None`
  - `stop_keepalive() -> None` (sets the stop event, joins the thread)

- [ ] **Step 1: Write the failing tests** in `tests/test_keepalive.py`
  - `test_ping_success_returns_true(db_engine, db_session)`: factory bound to `db_engine` → `ping(factory) is True`.
  - `test_ping_failure_logs_warning_and_returns_false(caplog)`: factory bound to `create_engine("postgresql://nobody:x@127.0.0.1:1/none")` → returns `False`, a `WARNING` record from `app.keepalive` exists, no exception.
  - `test_keepalive_pings_every_interval_and_stops(monkeypatch)`: monkeypatch `keepalive.ping` with a fake returning `False` that counts calls; `start_keepalive(object(), interval_seconds=0.01)`; wait until count ≥ 2 (timeout 2 s); `stop_keepalive()`; thread is no longer alive.
  - `test_keepalive_waits_before_first_ping(monkeypatch)`: fake ping counts calls; `start_keepalive(object(), interval_seconds=60)`; sleep 0.2 s; `stop_keepalive()` completes within 2 s; count == 0.

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose run --rm --no-deps be pytest tests/test_keepalive.py -v`
Expected: collection error / FAIL with `ModuleNotFoundError: No module named 'app.keepalive'`

- [ ] **Step 3: Implement `app/keepalive.py`** — module-level `_stop = threading.Event()` and `_thread`; loop is `while not _stop.wait(interval_seconds): ping(session_factory)` so stop interrupts the wait; `start_keepalive` clears the event and starts a `daemon=True` thread named `keepalive`.

- [ ] **Step 4: Wire into `app/main.py`** — at the end of `startup_event`, `start_keepalive(get_owner_session_factory())`; add `@app.on_event("shutdown") def shutdown_event(): stop_keepalive()`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `docker compose run --rm --no-deps be pytest tests/test_keepalive.py -v` → 4 passed.
Run: `docker compose run --rm --no-deps be pytest -q` → no new failures versus the baseline.
Run: `docker compose run --rm --no-deps be ruff check app/ tests/test_keepalive.py` → clean.

- [ ] **Step 6: Hand off** — the user commits and pushes; after deploy, confirm the boot log is clean.
