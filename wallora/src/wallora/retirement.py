"""Stop unwanted renderers on a background thread, without holding the daemon lock."""

from __future__ import annotations

import logging
import threading
import time
from .engine import EngineProcess

LOG = logging.getLogger("wallora.daemon")


class RetirementMixin:
    """Mixin: its methods run on the Daemon instance."""

    def _retire(self, process: EngineProcess) -> None:
        """Stop a renderer that is no longer wanted, on a background thread.

        Stopping waits for the renderer to exit (up to several seconds).  Doing it
        inline would hold self.lock for that whole time and block every IPC command.
        """
        self._retire_queue().put(process)
        self._ensure_retire_worker()


    def _retire_queue(self):
        queue_obj = self.__dict__.get("_retired")
        if queue_obj is None:
            import queue
            queue_obj = queue.Queue()
            self._retired = queue_obj
        return queue_obj


    def _ensure_retire_worker(self) -> None:
        worker = self.__dict__.get("_retire_thread")
        if worker is not None and worker.is_alive():
            return
        worker = threading.Thread(target=self._retire_loop, name="wallora-retire", daemon=True)
        self._retire_thread = worker
        worker.start()


    def _retire_loop(self) -> None:
        queue_obj = self._retire_queue()
        while True:
            process = queue_obj.get()
            try:
                process.stop()
            except Exception:
                LOG.exception("Failed to stop a renderer")
            finally:
                queue_obj.task_done()


    def _wait_retired(self, timeout: float) -> None:
        """Wait until every queued renderer stop has finished (used at shutdown)."""
        queue_obj = self._retire_queue()
        deadline = time.monotonic() + timeout
        while queue_obj.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.05)
