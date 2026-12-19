"""Keep the free-plan Supabase project from being paused for inactivity.

Supabase pauses free projects after a week without database activity, and demo visitors
never touch Postgres, so a background thread runs a small real query every few hours.
"""

import logging
import threading

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

logger = logging.getLogger(__name__)

INTERVAL_SECONDS = 6 * 60 * 60

_stop = threading.Event()
_thread: threading.Thread | None = None


def ping(session_factory: sessionmaker) -> bool:
    """Run one read query against Postgres. Never raises."""
    try:
        with session_factory() as db:
            db.execute(text("SELECT 1 FROM recipes LIMIT 1"))
    except Exception as exc:
        logger.warning("Keepalive query failed: %s", exc)
        return False
    logger.info("Keepalive query succeeded")
    return True


def _run(session_factory: sessionmaker, interval_seconds: float) -> None:
    while not _stop.wait(interval_seconds):
        ping(session_factory)


def start_keepalive(
    session_factory: sessionmaker, interval_seconds: float = INTERVAL_SECONDS
) -> None:
    global _thread
    _stop.clear()
    _thread = threading.Thread(
        target=_run, args=(session_factory, interval_seconds), name="keepalive", daemon=True
    )
    _thread.start()


def stop_keepalive() -> None:
    global _thread
    _stop.set()
    if _thread is not None:
        _thread.join()
        _thread = None
