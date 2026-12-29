import json
import os
import threading
import time
from datetime import UTC, datetime

import pytest

from home_inbox.desk import (
    FAILED_TEXT,
    INTERRUPTED_TEXT,
    MOST_AT_ONCE,
    THINKING_TEXT,
    AnswerDesk,
    BusyError,
    Reply,
)
from home_inbox.items import SourceError

NOW = datetime(2026, 12, 29, 0, 30, tzinfo=UTC)
ID = "20261229-003000-a1b2c3d4e5f6"


def desk(folder, answer, ids=("a1b2c3d4e5f6", "000000000002", "000000000003")):
    left = iter(ids)
    return AnswerDesk(folder, answer, now=lambda: NOW, random_hex=lambda size: next(left))


def until(condition):
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, "it never happened"
        time.sleep(0.005)


def test_a_quick_answer_is_returned_and_kept(tmp_path):
    asked = desk(tmp_path / "answers", lambda question: question.upper()).ask("why", 10)
    assert asked == Reply(ID, "ready", "WHY")
    assert desk(tmp_path / "answers", str).find(ID) == asked
    record = json.loads((tmp_path / "answers" / f"{ID}.json").read_text())
    assert record == {"id": ID, "state": "ready", "text": "WHY", "asked_at": "2026-12-29T00:30:00Z"}


def test_a_slow_answer_comes_later(tmp_path):
    go_on = threading.Event()

    def slow(question):
        go_on.wait(10)
        return "At last."

    slow_desk = desk(tmp_path, slow)
    assert slow_desk.ask("why", 0.05) == Reply(ID, "thinking", THINKING_TEXT)
    assert slow_desk.find(ID) == Reply(ID, "thinking", THINKING_TEXT)
    go_on.set()
    until(lambda: slow_desk.find(ID).state != "thinking")
    assert slow_desk.find(ID) == Reply(ID, "ready", "At last.")


@pytest.mark.parametrize("error", [SourceError("127.0.0.1 answered 500"), ZeroDivisionError("oops")])
def test_a_failure_can_be_read_aloud(tmp_path, error):
    def fail(question):
        raise error

    failing = desk(tmp_path, fail)
    assert failing.ask("why", 10) == Reply(ID, "failed", FAILED_TEXT)
    assert failing.find(ID) == Reply(ID, "failed", FAILED_TEXT)


def test_a_restart_in_the_middle(tmp_path):
    go_on = threading.Event()
    desk(tmp_path, lambda question: str(go_on.wait(10))).ask("why", 0.01)
    assert desk(tmp_path, str).find(ID) == Reply(ID, "failed", INTERRUPTED_TEXT)
    go_on.set()


def test_not_too_many_at_once(tmp_path):
    go_on = threading.Event()
    busy = desk(
        tmp_path, lambda question: str(go_on.wait(10)), ids=("a1b2c3d4e5f6", "000000000002", "000000000003")
    )
    for _ in range(MOST_AT_ONCE):
        busy.ask("why", 0.01)
    with pytest.raises(BusyError):
        busy.ask("why", 0.01)
    assert len(list(tmp_path.iterdir())) == MOST_AT_ONCE
    go_on.set()
    until(lambda: busy.find(ID).state == "ready")


def test_the_question_is_not_kept(tmp_path):
    desk(tmp_path, lambda question: "Yes.").ask("a private question", 10)
    [path] = tmp_path.iterdir()
    assert "private" not in path.read_text()


@pytest.mark.parametrize("reply_id", ["", "../x", "20261229-003000-ffffffffffff"])
def test_an_answer_that_does_not_exist(tmp_path, reply_id):
    assert desk(tmp_path, str).find(reply_id) is None


def test_a_full_disk_stops_the_question_before_it_is_asked(tmp_path, monkeypatch):
    asked = []

    def fail(*_, **__):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail)
        full = desk(tmp_path, asked.append)
        with pytest.raises(OSError, match="No space left"):
            full.ask("why", 10)
    assert asked == []
