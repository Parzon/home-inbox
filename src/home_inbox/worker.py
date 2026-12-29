"""Work through the saved items: which is next, one worker at a time, when to try again and when to give up.

An attempt is counted, and the time of the next one set, before the work begins. So an item that kills the process
runs out of attempts like any other, and after a power cut the worker simply starts again.
"""

import fcntl
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from home_inbox.items import DONE, NOT_CONFIGURED, PARKED, WAITING, Item, PermanentError, TemporaryError
from home_inbox.store import Store

MOST_ATTEMPTS = 10
FIRST_DELAY = timedelta(minutes=1)
LONGEST_DELAY = timedelta(hours=6)
MOST_JITTER = 0.2
PAUSE_SECONDS = 30.0
log = logging.getLogger(__name__)


class AnotherWorkerError(Exception):
    """Another worker holds the lock, in this process or in another one."""


@dataclass(frozen=True)
class WorkReport:
    """How many items ended a round in each way. `retried` ones failed for now and wait for their next attempt."""

    done: int = 0
    retried: int = 0
    parked: int = 0
    not_configured: int = 0


def retry_delay(attempts: int, jitter: float) -> timedelta:
    """How long to wait after `attempts` attempts (at least 1): FIRST_DELAY after the first, twice as long after each
    further one, at most LONGEST_DELAY; then lengthened by the share MOST_JITTER * `jitter`. `jitter` is from 0 to 1,
    so that items that failed together do not all come back together.
    """
    doublings = min(max(attempts - 1, 0), 9)
    base = min(FIRST_DELAY * (2**doublings), LONGEST_DELAY)
    return base * (1.0 + MOST_JITTER * jitter)


def work_once(
    store: Store,
    process: Callable[[Item], str],
    missing_engine: Callable[[Item], str | None],
    *,
    now: Callable[[], datetime],
    jitter: Callable[[], float],
    lock_path: Path,
) -> WorkReport:
    """Try every item that is due once, one after the other in the order of `Store.items`, and say how it went.

    `process` and `missing_engine` are those of a Processor. `now` returns the present time in UTC and `jitter` a new
    number from 0 to 1.

    The whole round holds an exclusive `flock` on `lock_path`, which is created if needed with its folders and is not
    removed. Raises AnotherWorkerError at once, without touching an item, when it is held already. The lock is
    given back however the round ends.

    An item is due when its state is "waiting" or "not-configured" and its `next_try_at` is None or not after
    `now()`. For each one:
      1. When `missing_engine` returns a text, the state becomes "not-configured" and the reason that text. That is no
         attempt, and a record that says so already is not written again.
      2. When it has had MOST_ATTEMPTS attempts already, all of them were cut off: it is parked, and the reason says so
         in your own words.
      3. Otherwise the record is written before the work begins: state "waiting", one more attempt, and `next_try_at`
         `retry_delay` after `now()`. Then `process` is called, and the record is written again:
           it returns a text                   "done", with that text as `result` and an empty reason
           TemporaryError or OSError           "waiting" with the reason, and `next_try_at` counted from the failure;
                                               but parked with the reason when this was attempt number MOST_ATTEMPTS
           PermanentError                      parked with the reason
           any other Exception                 a mistake in the program: parked, logged with its traceback. The reason
                                               has the name of its type and not its text, which may hold content
    The reason is str() of the error. An item that is done, parked or not-configured has `next_try_at` None.

    A failure of one item never keeps the others from their turn. An item whose record is gone when it should be
    written (KeyError from `Store.update`) was deleted by the owner: it is skipped and not counted. An OSError from the
    store itself ends the round and is passed on. A KeyboardInterrupt or SystemExit passes through and leaves the
    item as it was written before the work began.
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("ab") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise AnotherWorkerError("another worker holds the lock") from error
        done = 0
        retried = 0
        parked = 0
        not_configured = 0
        for item in store.items():
            if not _is_due(item, now):
                continue
            outcome = _process_one(store, item, process, missing_engine, now=now, jitter=jitter)
            done += outcome.done
            retried += outcome.retried
            parked += outcome.parked
            not_configured += outcome.not_configured
        return WorkReport(done=done, retried=retried, parked=parked, not_configured=not_configured)


def _is_due(item: Item, now: Callable[[], datetime]) -> bool:
    if item.state not in (WAITING, NOT_CONFIGURED):
        return False
    if item.next_try_at is None:
        return True
    return item.next_try_at <= now()


def _update_or_skip(store: Store, item: Item) -> bool:
    try:
        store.update(item)
    except KeyError:
        return False
    return True


def _outcome_if_written(store: Store, item: Item, report: WorkReport) -> WorkReport:
    if not _update_or_skip(store, item):
        return WorkReport()
    return report


def _process_one(
    store: Store,
    item: Item,
    process: Callable[[Item], str],
    missing_engine: Callable[[Item], str | None],
    *,
    now: Callable[[], datetime],
    jitter: Callable[[], float],
) -> WorkReport:
    missing = missing_engine(item)
    if missing is not None:
        if item.state == NOT_CONFIGURED and item.reason == missing:
            return WorkReport(not_configured=1)
        changed = replace(item, state=NOT_CONFIGURED, reason=missing, next_try_at=None)
        return _outcome_if_written(store, changed, WorkReport(not_configured=1))
    if item.attempts >= MOST_ATTEMPTS:
        changed = replace(
            item, state=PARKED, reason=f"cut off after {MOST_ATTEMPTS} attempts", next_try_at=None
        )
        return _outcome_if_written(store, changed, WorkReport(parked=1))
    attempted = replace(
        item,
        state=WAITING,
        attempts=item.attempts + 1,
        next_try_at=now() + retry_delay(item.attempts + 1, jitter()),
    )
    if not _update_or_skip(store, attempted):
        return WorkReport()
    return _process_attempted(store, attempted, process, now=now, jitter=jitter)


def _process_attempted(
    store: Store,
    attempted: Item,
    process: Callable[[Item], str],
    *,
    now: Callable[[], datetime],
    jitter: Callable[[], float],
) -> WorkReport:
    try:
        result = process(attempted)
    except (TemporaryError, OSError) as error:
        return _temporary_outcome(store, attempted, error, now=now, jitter=jitter)
    except PermanentError as error:
        changed = replace(attempted, state=PARKED, reason=str(error), next_try_at=None)
        return _outcome_if_written(store, changed, WorkReport(parked=1))
    except Exception as error:
        log.exception("process failed for an item")
        changed = replace(attempted, state=PARKED, reason=type(error).__name__, next_try_at=None)
        return _outcome_if_written(store, changed, WorkReport(parked=1))
    changed = replace(attempted, state=DONE, result=result, reason="", next_try_at=None)
    return _outcome_if_written(store, changed, WorkReport(done=1))


def _temporary_outcome(
    store: Store,
    attempted: Item,
    error: Exception,
    *,
    now: Callable[[], datetime],
    jitter: Callable[[], float],
) -> WorkReport:
    if attempted.attempts >= MOST_ATTEMPTS:
        changed = replace(attempted, state=PARKED, reason=str(error), next_try_at=None)
        return _outcome_if_written(store, changed, WorkReport(parked=1))
    changed = replace(
        attempted,
        state=WAITING,
        reason=str(error),
        next_try_at=now() + retry_delay(attempted.attempts, jitter()),
    )
    return _outcome_if_written(store, changed, WorkReport(retried=1))


def run_worker(
    work: Callable[[], object],
    stop: threading.Event,
    wake: threading.Event,
    pause_seconds: float = PAUSE_SECONDS,
) -> None:
    """Call `work` again and again until `stop` is set. When `stop` is set at the beginning, it is never called.

    After each call, wait until `wake` is set, at most `pause_seconds`. A `wake` that was set while `work` was running
    leads to another call at once, because something may have arrived that this call did not see. Whoever sets `stop`
    also sets `wake`, so the end does not wait for the pause.

    An Exception from `work` does not end the loop: it is logged, AnotherWorkerError as one line at the level INFO and
    everything else with its traceback, and the loop goes on as after any other call.
    """
    while not stop.is_set():
        wake.clear()
        try:
            work()
        except AnotherWorkerError:
            log.info("another worker holds the lock")
        except Exception:
            log.exception("work failed")
        wake.wait(pause_seconds)
