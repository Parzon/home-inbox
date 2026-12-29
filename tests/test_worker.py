import fcntl
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from home_inbox.items import PermanentError, TemporaryError
from home_inbox.store import Store
from home_inbox.worker import (
    MOST_ATTEMPTS,
    AnotherWorkerError,
    WorkReport,
    retry_delay,
    run_worker,
    work_once,
)

NOW = datetime(2026, 12, 29, 0, 30, tzinfo=UTC)


class Bench:
    """A store in a temporary folder, a clock that is set by hand, and a process that does what `outcomes` say."""

    def __init__(self, folder):
        self.store = Store(folder / "items")
        self.lock_path = folder / "locks" / "worker.lock"
        self.time = NOW
        self.outcomes = {}
        self.tried = []
        self.missing = None

    def add(self, text, minutes=0):
        return self.store.save("text", text.encode(), now=NOW + timedelta(minutes=minutes)).item

    def process(self, item):
        text = self.store.read_body(item.id).decode()
        self.tried.append(text)
        outcome = self.outcomes.get(text, f"/notes/{text}")
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def work(self):
        return work_once(
            self.store,
            self.process,
            lambda item: self.missing,
            now=lambda: self.time,
            jitter=lambda: 0.0,
            lock_path=self.lock_path,
        )


@pytest.fixture
def bench(tmp_path):
    return Bench(tmp_path)


def test_the_delay_grows_up_to_a_limit():
    assert [retry_delay(n, 0.0) for n in (1, 2, 4)] == [timedelta(minutes=m) for m in (1, 2, 8)]
    assert retry_delay(10, 0.0) == retry_delay(1000, 0.0) == timedelta(hours=6)
    assert retry_delay(1, 1.0) == timedelta(seconds=72)


def test_items_are_done_oldest_first_and_only_once(bench):
    bench.add("second", minutes=-1)
    first = bench.add("first", minutes=-2)
    assert bench.work() == WorkReport(done=2)
    assert bench.tried == ["first", "second"]
    done = bench.store.get(first.id)
    assert (done.state, done.result, done.attempts, done.next_try_at) == ("done", "/notes/first", 1, None)
    assert bench.work() == WorkReport()
    assert len(bench.tried) == 2


def test_a_temporary_failure_is_tried_again_later(bench):
    item = bench.add("a")
    bench.outcomes["a"] = TemporaryError("the GPU is busy")
    assert bench.work() == WorkReport(retried=1)
    failed = bench.store.get(item.id)
    assert (failed.state, failed.reason, failed.attempts) == ("waiting", "the GPU is busy", 1)
    assert failed.next_try_at == NOW + timedelta(minutes=1)
    bench.time += timedelta(seconds=59)
    assert bench.work() == WorkReport()
    bench.time += timedelta(seconds=1)
    bench.outcomes.clear()
    assert bench.work() == WorkReport(done=1)
    assert bench.store.get(item.id).reason == ""


def test_giving_up_after_the_last_attempt(bench):
    item = bench.add("a")
    bench.outcomes["a"] = OSError(28, "No space left on device")
    for _ in range(MOST_ATTEMPTS + 2):
        bench.work()
        bench.time += timedelta(hours=8)
    parked = bench.store.get(item.id)
    assert (parked.state, parked.attempts, len(bench.tried)) == ("parked", MOST_ATTEMPTS, MOST_ATTEMPTS)
    assert "No space left" in parked.reason


def test_one_bad_item_does_not_stop_the_others(bench, caplog):
    ids = [bench.add(text, minutes=n - 9).id for n, text in enumerate(("bad", "bug", "good"))]
    bench.outcomes = {"bad": PermanentError("not text"), "bug": ZeroDivisionError("secret text")}
    assert bench.work() == WorkReport(done=1, parked=2)
    bad, bug, _ = [bench.store.get(item_id) for item_id in ids]
    assert (bad.state, bad.reason) == ("parked", "not text")
    assert "ZeroDivisionError" in bug.reason
    assert "secret" not in bug.reason
    assert "Traceback" in caplog.text


def test_an_attempt_is_counted_before_the_work_begins(bench):
    item = bench.add("a")
    bench.outcomes["a"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        bench.work()
    cut = bench.store.get(item.id)
    assert (cut.state, cut.attempts, cut.next_try_at) == ("waiting", 1, NOW + timedelta(minutes=1))
    bench.outcomes.clear()
    bench.time += timedelta(minutes=1)
    assert bench.work() == WorkReport(done=1)


def test_an_item_that_was_cut_off_every_time_is_parked(bench):
    item = bench.add("a")
    bench.store.update(replace(item, attempts=MOST_ATTEMPTS))
    assert bench.work() == WorkReport(parked=1)
    assert bench.tried == []
    assert bench.store.get(item.id).reason


def test_without_an_engine_an_item_waits_and_loses_no_attempt(bench):
    item = bench.add("a")
    bench.missing = "no engine"
    assert bench.work() == bench.work() == WorkReport(not_configured=1)
    held = bench.store.get(item.id)
    assert (held.state, held.reason, held.attempts) == ("not-configured", "no engine", 0)
    bench.missing = None
    assert bench.work() == WorkReport(done=1)


def test_one_worker_at_a_time(bench):
    bench.add("a")
    bench.lock_path.parent.mkdir()
    with bench.lock_path.open("ab") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(AnotherWorkerError):
            bench.work()
    assert bench.tried == []
    assert bench.work() == WorkReport(done=1)


def test_the_loop_goes_on_after_an_error_and_wakes_up_for_news():
    stop, wake = threading.Event(), threading.Event()
    calls = []

    def work():
        calls.append(1)
        if len(calls) == 1:
            wake.set()
            raise OSError("disk")
        stop.set()
        wake.set()

    thread = threading.Thread(target=run_worker, args=(work, stop, wake, 60.0), daemon=True)
    thread.start()
    thread.join(10)
    assert not thread.is_alive()
    assert len(calls) == 2
    run_worker(work, stop, wake, 60.0)
    assert len(calls) == 2
