"""Stop unwanted renderers on a background thread, without holding the daemon lock."""

from __future__ import annotations

import logging
import queue
import threading
import time

from .engine import EngineProcess

LOG = logging.getLogger("wallora.daemon")


class RetirementService:
    """Owns the stop queue and its worker thread; it needs nothing from the daemon core."""

    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue()
        self._worker: threading.Thread | None = None

    def _retire(self, process: EngineProcess) -> None:
        """Stop a renderer that is no longer wanted, on a background thread.

        Stopping waits for the renderer to exit (up to several seconds).  Doing it
        inline would hold the daemon lock for that whole time and block every IPC command.
        """
        self._queue.put(process)
        self._ensure_retire_worker()

    def _ensure_retire_worker(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._worker = threading.Thread(target=self._retire_loop, name="wallora-retire", daemon=True)
        self._worker.start()

    def _retire_loop(self) -> None:
        while True:
            process = self._queue.get()
            try:
                process.stop()
            except Exception:  # deliberate: the worker thread must survive any stop failure
                LOG.exception("Failed to stop a renderer")
            finally:
                self._queue.task_done()

    def _wait_retired(self, timeout: float) -> None:
        """Wait until every queued renderer stop has finished (used at shutdown)."""
        deadline = time.monotonic() + timeout
        while self._queue.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.05)
