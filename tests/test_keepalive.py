import logging
import threading
import time

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import keepalive


def _keepalive_threads():
    return [t for t in threading.enumerate() if t.name == "keepalive"]


def test_ping_success_returns_true(db_engine, db_session):
    factory = sessionmaker(bind=db_engine)
    assert keepalive.ping(factory) is True


def test_ping_failure_logs_warning_and_returns_false(caplog, monkeypatch):
    # Tests that run migrations call Alembic's fileConfig, which disables existing loggers
    # (the app skips it under uvicorn, so production logging is unaffected).
    monkeypatch.setattr(logging.getLogger("app.keepalive"), "disabled", False)
    engine = create_engine("postgresql://nobody:x@127.0.0.1:1/none")
    try:
        with caplog.at_level(logging.WARNING, logger="app.keepalive"):
            assert keepalive.ping(sessionmaker(bind=engine)) is False
    finally:
        engine.dispose()
    assert [r.levelno for r in caplog.records if r.name == "app.keepalive"] == [logging.WARNING]


def test_keepalive_pings_every_interval_and_stops(monkeypatch):
    calls = []
    twice = threading.Event()

    def fake_ping(factory):
        calls.append(factory)
        if len(calls) >= 2:
            twice.set()
        return False  # a failed ping must not end the loop

    monkeypatch.setattr(keepalive, "ping", fake_ping)
    factory = object()
    keepalive.start_keepalive(factory, interval_seconds=0.01)
    try:
        assert twice.wait(2)
    finally:
        keepalive.stop_keepalive()
    assert calls[0] is factory
    assert _keepalive_threads() == []


def test_keepalive_waits_before_first_ping(monkeypatch):
    calls = []
    monkeypatch.setattr(keepalive, "ping", lambda factory: calls.append(factory))
    keepalive.start_keepalive(object(), interval_seconds=60)
    time.sleep(0.2)

    started = time.monotonic()
    keepalive.stop_keepalive()

    assert time.monotonic() - started < 2  # shutdown does not wait out the interval
    assert calls == []
    assert _keepalive_threads() == []


def test_app_startup_starts_and_shutdown_stops_keepalive(monkeypatch):
    from app import main

    for name in ("run_migrations", "_warn_if_owner_missing", "rebuild_demo_db"):
        monkeypatch.setattr(main, name, lambda: None)

    main.startup_event()
    try:
        assert len(_keepalive_threads()) == 1
    finally:
        main.shutdown_event()
    assert _keepalive_threads() == []
