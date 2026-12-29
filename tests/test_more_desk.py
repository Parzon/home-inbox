import json
import os
import threading
import time
from datetime import UTC, datetime, timedelta, timezone

import pytest

from home_inbox.desk import FAILED_TEXT, INTERRUPTED_TEXT, THINKING_TEXT, AnswerDesk, BusyError, Reply
from home_inbox.items import SourceError

AT = datetime(2027, 1, 1, 3, 4, 5, tzinfo=timezone(timedelta(hours=5, minutes=30)))


def until(condition):
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, "it never happened"
        time.sleep(0.005)


def test_the_id_is_utc_time_and_twelve_random_digits(tmp_path):
    asked = []

    def random_hex(size):
        asked.append(size)
        return "ab" * size

    desk = AnswerDesk(tmp_path, lambda question: "Yes.", now=lambda: AT, random_hex=random_hex)
    assert desk.ask("x", 10).id == "20261231-213405-abababababab"
    assert asked == [6]


def test_real_randomness_gives_different_ids(tmp_path):
    desk = AnswerDesk(tmp_path, lambda question: "Yes.", now=lambda: AT)
    ids = set()
    for _ in range(5):
        reply = desk.ask("x", 10)
        ids.add(reply.id)
        until(lambda reply=reply: desk.find(reply.id).state == "ready")
    assert len(ids) == 5


def test_the_question_is_on_disk_before_it_is_asked(tmp_path):
    seen = []

    def answer(question):
        [path] = tmp_path.glob("*.json")
        seen.append((question, json.loads(path.read_text())))
        return "Yes."

    AnswerDesk(tmp_path, answer, now=lambda: AT).ask("why me", 10)
    [(question, record)] = seen
    assert question == "why me"
    assert (record["state"], record["text"], record["asked_at"]) == (
        "thinking",
        THINKING_TEXT,
        "2026-12-31T21:34:05Z",
    )
    assert set(record) == {"id", "state", "text", "asked_at"}


def test_the_wait_ends_when_the_answer_is_there_and_not_later(tmp_path):
    desk = AnswerDesk(tmp_path, lambda question: "Yes.", now=lambda: AT)
    started = time.monotonic()
    assert desk.ask("x", 30).state == "ready"
    assert time.monotonic() - started < 10


def test_the_deadline_holds_when_the_model_hangs(tmp_path):
    go_on = threading.Event()
    desk = AnswerDesk(tmp_path, lambda question: str(go_on.wait(30)), now=lambda: AT)
    started = time.monotonic()
    assert desk.ask("x", 0.1).state == "thinking"
    assert 0.05 < time.monotonic() - started < 5
    go_on.set()


def test_a_late_failure_is_kept_too(tmp_path):
    go_on = threading.Event()

    def answer(question):
        go_on.wait(10)
        raise SourceError("http://127.0.0.1:9931 answered 503")

    desk = AnswerDesk(tmp_path, answer, now=lambda: AT)
    reply = desk.ask("x", 0.01)
    go_on.set()
    until(lambda: desk.find(reply.id).state != "thinking")
    assert desk.find(reply.id) == Reply(reply.id, "failed", FAILED_TEXT)
    assert "503" not in (tmp_path / f"{reply.id}.json").read_text()


def test_a_place_is_free_again_after_an_answer_and_after_a_failure(tmp_path):
    def answer(question):
        if question == "bad":
            raise ValueError("oops")
        return "Yes."

    desk = AnswerDesk(tmp_path, answer, now=lambda: AT)
    states = []
    for question in ("bad", "good") * 4:
        reply = desk.ask(question, 10)
        states.append(reply.state)
        until(lambda reply=reply: desk.find(reply.id).state == reply.state)
        time.sleep(0.01)
    assert states == ["failed", "ready"] * 4


def test_a_desk_that_is_full_asks_nothing(tmp_path):
    go_on = threading.Event()
    asked = []

    def answer(question):
        asked.append(question)
        go_on.wait(10)
        return "Yes."

    desk = AnswerDesk(tmp_path, answer, now=lambda: AT)
    first = desk.ask("one", 0.01)
    second = desk.ask("two", 0.01)
    with pytest.raises(BusyError) as caught:
        desk.ask("three", 0.01)
    assert str(caught.value)
    go_on.set()
    until(lambda: desk.find(first.id).state == desk.find(second.id).state == "ready")
    assert sorted(asked) == ["one", "two"]


def test_a_failed_beginning_takes_no_place(tmp_path, monkeypatch):
    def fail(*_, **__):
        raise OSError(28, "No space left on device")

    desk = AnswerDesk(tmp_path, lambda question: "Yes.", now=lambda: AT)
    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail)
        for _ in range(4):
            with pytest.raises(OSError, match="No space left"):
                desk.ask("x", 10)
    assert desk.ask("x", 10).state == "ready"


def test_an_answer_that_cannot_be_written_is_still_given(tmp_path, monkeypatch, caplog):
    def answer(question):
        def fail(*_, **__):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(os, "replace", fail)
        return "Yes."

    desk = AnswerDesk(tmp_path, answer, now=lambda: AT)
    reply = desk.ask("x", 10)
    assert (reply.state, reply.text) == ("ready", "Yes.")
    monkeypatch.undo()
    until(lambda: desk.find(reply.id).state == "failed")
    assert desk.find(reply.id).text == INTERRUPTED_TEXT
    assert caplog.records


def test_an_interrupted_question_stays_as_it_is_on_disk(tmp_path):
    reply_id = "20261231-213405-abababababab"
    path = tmp_path / f"{reply_id}.json"
    path.write_text(
        json.dumps(
            {"id": reply_id, "state": "thinking", "text": THINKING_TEXT, "asked_at": "2026-12-31T21:34:05Z"}
        )
    )
    before = path.read_bytes()
    desk = AnswerDesk(tmp_path, str, now=lambda: AT)
    assert desk.find(reply_id) == Reply(reply_id, "failed", INTERRUPTED_TEXT)
    assert path.read_bytes() == before


@pytest.mark.parametrize("content", [b"", b"{", b"[]", b"\xff", b"{}", b"null"])
def test_a_damaged_answer(tmp_path, content):
    reply_id = "20261231-213405-abababababab"
    (tmp_path / f"{reply_id}.json").write_bytes(content)
    assert AnswerDesk(tmp_path, str, now=lambda: AT).find(reply_id) is None


def test_ids_that_leave_the_folder(tmp_path):
    record = {"id": "x", "state": "ready", "text": "secret", "asked_at": "2026-12-31T21:34:05Z"}
    (tmp_path / "secret.json").write_text(json.dumps(record))
    (tmp_path / "answers").mkdir()
    desk = AnswerDesk(tmp_path / "answers", str, now=lambda: AT)
    for reply_id in ("../secret", "secret", "20261231-213405-ABABABABABAB", "20261231-213405-abababababab\n"):
        assert desk.find(reply_id) is None


def test_questions_do_not_mix_up_their_answers(tmp_path):
    desk = AnswerDesk(tmp_path, lambda question: f"about {question}", now=lambda: datetime.now(UTC))
    replies = {}
    threads = [
        threading.Thread(target=lambda q=q: replies.__setitem__(q, desk.ask(q, 10)))
        for q in ("lamps", "lakes")
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert {question: reply.text for question, reply in replies.items()} == {
        "lamps": "about lamps",
        "lakes": "about lakes",
    }
