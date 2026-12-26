"""Quit button support: stop the app (and so the launcher window) once the page has had its last update."""
from __future__ import annotations

import os
import threading

_started = False
_lock = threading.Lock()


def _exit() -> None:  # replaced in tests so the test runner keeps going
    os._exit(0)  # exit code 0, so the launcher's "if errorlevel 1 pause" doesn't keep its window open


def stop_soon(delay: float = 1.5) -> bool:
    """Stop the app after `delay` seconds, once. Returns False if a stop is already on its way."""
    global _started
    with _lock:
        if _started:
            return False
        _started = True
    t = threading.Timer(delay, lambda: _exit())
    t.daemon = True
    t.start()
    return True
