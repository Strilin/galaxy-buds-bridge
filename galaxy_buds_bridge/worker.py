"""One background thread that owns all UI Automation calls."""

import itertools
import logging
import queue
import threading

import uiautomation as auto

from .samsung_app import BridgeError

log = logging.getLogger(__name__)


class Worker:
    def __init__(self, post):
        """post(function, *args) must run the function on the GUI thread."""
        self._post = post
        self._jobs = queue.PriorityQueue()
        self._order = itertools.count()  # first in, first out within one priority
        threading.Thread(target=self._run, name="uia", daemon=True).start()

    def submit(self, job, on_done=None, on_error=None, background: bool = False) -> None:
        """Run job(); then on_done(result), or on_error(error key), on the GUI thread.

        Background jobs wait until no other job is queued, so the user never waits for them.
        """
        self._jobs.put((1 if background else 0, next(self._order), job, on_done, on_error))

    def _run(self) -> None:
        with auto.UIAutomationInitializerInThread():
            while True:
                _, _, job, on_done, on_error = self._jobs.get()
                try:
                    result = job()
                except BridgeError as error:
                    log.warning("bridge error: %s", error.key)
                    self._report(on_error, error.key)
                except Exception:
                    # The Samsung app may redraw its window in the middle of a call.
                    log.exception("job failed")
                    self._report(on_error, "unexpected")
                else:
                    self._report(on_done, result)

    def _report(self, callback, value) -> None:
        if callback:
            self._post(callback, value)
