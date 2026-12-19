# Supabase keepalive heartbeat — design

**Date:** 2026-12-19 · **Size:** small change · **Status:** approved

## Why

On 2026-12-19 the production Supabase project (free plan) was paused, which took the
owner's Postgres path down while the SQLite demo kept answering. Supabase pauses free
projects after a week without enough "user database activity". Demo visitors never touch
Postgres, so site traffic does not count; only owner use does.

## Goal / non-goals

- Goal: the backend itself runs a real query against Postgres a few times a day, so the
  project always shows activity.
- Non-goal: alerting, health reporting, or keeping the project alive while the backend is
  down (a week-long backend outage can still let it pause).
- Anti-goal: anything that can crash the app, block requests, or touch Postgres during tests.

## Approaches

1. **In-app background thread (chosen).** Asked for as "internal"; no new infra or secrets.
2. GitHub Actions cron: survives backend downtime, but needs the DB URL as a GitHub secret
   or a public endpoint that hits Postgres.
3. Dokku cron (`app.json`): independent of the web process, but more deploy config.

## Design

- New `app/keepalive.py`: a daemon thread that waits 6 hours, then runs
  `SELECT 1 FROM recipes LIMIT 1` through the owner session factory, forever.
- Wait-first: startup already queries Postgres (migrations, owner check), and it keeps the
  heartbeat from firing during tests.
- Each query is wrapped: success logs at info level (about 4 lines a day, so the heartbeat
  can be confirmed with `dokku logs`), failure logs a warning (with the error) and the loop
  continues. Never raises.
- Started from `startup_event`, stopped from a shutdown handler via a `threading.Event`.
- One uvicorn worker in production, so one heartbeat.

## Left to the builder

Exact function names and test structure; tests for ping success and ping failure.
