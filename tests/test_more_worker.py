import logging
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from home_inbox.items import PermanentError, TemporaryError
from home_inbox.store import Store
from home_inbox.worker import AnotherWorkerError, WorkReport, retry_delay, run_worker, work_once

NOW = datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.time = NOW

    def __call__(self):
        return self.time


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "items")


@pytest.fixture
def work(store, tmp_path):
    clock = Clock()

    def run(process, *, missing=lambda item: None, jitter=0.5):
        return work_once(
            store,
            process,
            missing,
            now=clock,
            jitter=lambda: jitter,
            lock_path=tmp_path / "a" / "b" / "worker.lock",
        )

    run.clock = clock
    return run


def add(store, text, seconds=0):
    return store.save("text", text.encode(), now=NOW + timedelta(seconds=seconds)).item


def test_every_delay():
    minutes = [retry_delay(n, 0.0) / timedelta(minutes=1) for n in range(1, 12)]
    assert minutes == [1, 2, 4, 8, 16, 32, 64, 128, 256, 360, 360]
    assert retry_delay(3, 0.5) == timedelta(minutes=4.4)
    assert retry_delay(12, 1.0) == timedelta(hours=7.2)
    assert retry_delay(10**9, 0.0) == timedelta(hours=6)


def test_the_next_attempt_counts_from_the_failure(store, work):
    item = add(store, "a")

    def slow(item):
        work.clock.time += timedelta(minutes=30)
        raise TemporaryError("busy")

    assert work(slow) == WorkReport(retried=1)
    assert store.get(item.id).next_try_at == NOW + timedelta(minutes=30, seconds=66)
    work.clock.time += timedelta(seconds=65)
    assert work(slow) == WorkReport()
    work.clock.time += timedelta(seconds=1)
    assert work(slow) == WorkReport(retried=1)
    assert store.get(item.id).attempts == 2


def test_the_record_while_the_work_goes_on(store, work):
    item = add(store, "a")
    seen = []

    def process(received):
        seen.append(store.get(item.id))
        return "/x"

    work(process, jitter=0.0)
    [during] = seen
    assert (during.state, during.attempts) == ("waiting", 1)
    assert during.next_try_at == NOW + timedelta(minutes=1)
    after = store.get(item.id)
    assert after == replace(item, state="done", attempts=1, result="/x")


def test_the_last_attempt_that_fails_for_now_is_the_end(store, work):
    item = add(store, "a")
    store.update(replace(item, attempts=9, next_try_at=NOW, reason="before"))

    def busy(item):
        raise TemporaryError("still busy")

    assert work(busy) == WorkReport(parked=1)
    parked = store.get(item.id)
    assert (parked.state, parked.attempts, parked.reason, parked.next_try_at) == (
        "parked",
        10,
        "still busy",
        None,
    )
    work.clock.time += timedelta(days=30)
    assert work(busy) == WorkReport()


def test_the_last_attempt_can_still_work(store, work):
    item = add(store, "a")
    store.update(replace(item, attempts=9, reason="before"))
    assert work(lambda item: "/x") == WorkReport(done=1)
    assert store.get(item.id) == replace(item, state="done", attempts=10, result="/x")


def test_items_that_are_finished_are_left_alone(store, work):
    for state in ("done", "parked"):
        store.update(replace(add(store, state), state=state))
    before = store.items()
    assert work(lambda item: pytest.fail("called")) == WorkReport()
    assert store.items() == before


def test_an_owner_can_send_a_parked_item_back(store, work):
    item = add(store, "a")
    store.update(replace(item, state="parked", attempts=10, reason="no"))
    store.update(replace(store.get(item.id), state="waiting", attempts=0))
    assert work(lambda item: "/x") == WorkReport(done=1)


def test_a_record_that_says_not_configured_is_not_written_again(store, work, tmp_path):
    item = add(store, "a")
    missing = lambda item: "no engine"  # noqa: E731
    work(lambda item: "/x", missing=missing)
    path = tmp_path / "items" / f"{item.id}.json"
    before = path.stat()
    assert work(lambda item: "/x", missing=missing) == WorkReport(not_configured=1)
    after = path.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)


def test_a_missing_engine_costs_no_attempt_that_was_made(store, work):
    item = add(store, "a")
    store.update(replace(item, attempts=3, next_try_at=NOW, reason="busy"))
    work(lambda item: "/x", missing=lambda item: "no engine")
    held = store.get(item.id)
    assert held == replace(item, state="not-configured", attempts=3, reason="no engine")
    assert work(lambda item: "/x") == WorkReport(done=1)
    assert store.get(item.id).attempts == 4


def test_an_item_that_was_deleted_meanwhile(store, work, tmp_path):
    first = add(store, "a")
    add(store, "b", seconds=1)

    def process(item):
        (tmp_path / "items" / f"{first.id}.json").unlink(missing_ok=True)
        return "/x"

    assert work(process) == WorkReport(done=1)
    assert store.get(first.id) is None


def test_a_key_error_inside_the_work_is_a_mistake_and_not_a_deletion(store, work, caplog):
    item = add(store, "a")

    def process(item):
        return {}["private words"]

    assert work(process) == WorkReport(parked=1)
    assert "KeyError" in store.get(item.id).reason
    assert "private words" not in store.get(item.id).reason
    assert "Traceback" in caplog.text


def test_the_lock_is_given_back_however_a_round_ends(store, work):
    add(store, "a")
    inside = []

    def nested(item):
        with pytest.raises(AnotherWorkerError):
            work(lambda item: "/y")
        inside.append(1)
        raise SystemExit

    with pytest.raises(SystemExit):
        work(nested)
    assert inside == [1]
    work.clock.time += timedelta(hours=1)
    assert work(lambda item: "/x") == WorkReport(done=1)


def test_a_store_that_cannot_write_ends_the_round(store, work, monkeypatch):
    add(store, "a")

    def fail(item):
        raise OSError(28, "No space left on device")

    called = []
    with monkeypatch.context() as patch:
        patch.setattr(store, "update", fail)
        with pytest.raises(OSError, match="No space left"):
            work(called.append)
    assert called == []


def test_mixed_failures_in_one_round(store, work):
    for number, text in enumerate("abcd"):
        add(store, text, seconds=number - 10)
    outcomes = iter([PermanentError("no"), OSError(5, "I/O error"), TemporaryError("busy")])

    def process(item):
        error = next(outcomes, None)
        if error:
            raise error
        return "/x"

    assert work(process) == WorkReport(done=1, retried=2, parked=1)
    assert [item.state for item in store.items()] == ["parked", "waiting", "waiting", "done"]


def test_a_loop_that_is_stopped_before_it_begins():
    stop, wake = threading.Event(), threading.Event()
    stop.set()
    run_worker(lambda: pytest.fail("called"), stop, wake, 60.0)


def test_the_pause_and_the_wake_up(caplog):
    stop, wake = threading.Event(), threading.Event()
    calls = []

    def work():
        calls.append(time.monotonic())
        if len(calls) == 2:
            raise AnotherWorkerError("held")

    with caplog.at_level(logging.INFO):
        thread = threading.Thread(target=run_worker, args=(work, stop, wake, 60.0), daemon=True)
        thread.start()
        for number in (1, 2, 3):
            deadline = time.monotonic() + 10
            while len(calls) < number and time.monotonic() < deadline:
                time.sleep(0.005)
            time.sleep(0.05)
            assert len(calls) == number, "it neither waits nor wakes up"
            if number < 3:
                wake.set()
        stop.set()
        wake.set()
        thread.join(10)
    assert not thread.is_alive()
    assert len(calls) == 3
    assert "Traceback" not in caplog.text


def test_the_pause_ends_by_itself():
    stop, wake = threading.Event(), threading.Event()
    calls = []

    def work():
        calls.append(1)
        if len(calls) == 3:
            stop.set()

    thread = threading.Thread(target=run_worker, args=(work, stop, wake, 0.01), daemon=True)
    thread.start()
    thread.join(10)
    assert len(calls) == 3
