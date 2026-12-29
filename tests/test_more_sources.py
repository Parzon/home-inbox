import json
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from home_inbox.items import SourceError
from home_inbox.sources import BriefingNews, QueueNews, read_briefing, read_queues

NEW_YORK = ZoneInfo("America/New_York")
TODAY = date(2027, 1, 2)


def queue(folder, tasks, journal=None, config=None):
    folder.mkdir(parents=True)
    (folder / "tasks.json").write_bytes(tasks if isinstance(tasks, bytes) else json.dumps(tasks).encode())
    if journal is not None:
        (folder / "journal.jsonl").write_bytes(journal)
    if config is not None:
        (folder / "config.json").write_bytes(config)


def line(time, event, **rest):
    return json.dumps({"t": time, "ev": event, **rest}).encode() + b"\n"


def day(folder, name, meta):
    (folder / name).mkdir(parents=True)
    content = meta if isinstance(meta, bytes) else json.dumps(meta).encode()
    (folder / name / "meta.json").write_bytes(content)


def test_a_queue_that_has_not_started(tmp_path):
    queue(tmp_path / "q", [{"id": "A", "title": "x"}, {"id": "B"}])
    queue(tmp_path / "r", [], b"")
    assert read_queues(tmp_path, NEW_YORK) == (QueueNews("q", 0, 2, 0, None), QueueNews("r", 0, 0, 0, None))


def test_three_failures_block_a_task_and_a_success_frees_it(tmp_path):
    failures = (
        line("2027-01-01 10:00:00", "fail", task="A") * 3 + line("2027-01-01 10:00:00", "fail", task="B") * 2
    )
    queue(tmp_path / "q", [{"id": "A"}, {"id": "B"}], failures)
    assert read_queues(tmp_path, NEW_YORK)[0].blocked == 1
    with (tmp_path / "q" / "journal.jsonl").open("ab") as journal:
        journal.write(line("2027-01-01 11:00:00", "ok", task="A"))
    [news] = read_queues(tmp_path, NEW_YORK)
    assert (news.done, news.blocked) == (1, 0)
    assert news.last_event_at == datetime(2027, 1, 1, 16, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("config", "blocked"),
    [
        (b'{"max_attempts": 1}', 1),
        (b'{"max_attempts": 0}', 0),
        (b'{"max_attempts": true}', 0),
        (b'{"max_attempts": "1"}', 0),
        (b"{", 0),
        (b"[]", 0),
        (b"{}", 0),
    ],
)
def test_the_number_of_attempts(tmp_path, config, blocked):
    queue(tmp_path / "q", [{"id": "A"}], line("2027-01-01 10:00:00", "fail", task="A"), config)
    assert read_queues(tmp_path, NEW_YORK)[0].blocked == blocked


def test_events_that_belong_to_no_task_still_have_a_time(tmp_path):
    journal = line("2027-01-01 10:00:00", "ok", task="OLD") + line("2027-07-01 10:00:00", "note", text="x")
    queue(tmp_path / "q", [{"id": "A"}], journal)
    [news] = read_queues(tmp_path, NEW_YORK)
    assert (news.done, news.last_event_at) == (0, datetime(2027, 7, 1, 14, 0, tzinfo=UTC))


def test_lines_that_do_not_count(tmp_path):
    good = line("2027-01-01 10:00:00", "start", task="A")
    bad = [
        line("2027-01-01T11:00:00", "ok", task="A"),
        line("2027-13-01 11:00:00", "ok", task="A"),
        line("2027-01-01 11:00", "ok", task="A"),
        line("2027-01-01 11:00:00Z", "ok", task="A"),
        b'{"t": "2027-01-01 11:00:00", "task": "A"}\n',
        b'{"t": 5, "ev": "ok", "task": "A"}\n',
        b'["ok"]\n',
        b"\n",
        b'{"t": "2027-01-01 11:00:00", "ev": "o',
    ]
    queue(tmp_path / "q", [{"id": "A"}], good + b"".join(bad))
    assert read_queues(tmp_path, NEW_YORK) == (
        QueueNews("q", 0, 1, 0, datetime(2027, 1, 1, 15, 0, tzinfo=UTC)),
    )


def test_a_strange_value_in_an_event_does_not_hide_the_queue(tmp_path):
    journal = (
        line("2027-01-01 10:00:00", "stop", done="A")
        + line("2027-01-01 10:00:00", "stop", done=[["A"], 5, "B"])
        + line("2027-01-01 10:00:00", "ok", task=["A"])
        + line("2027-01-01 10:00:00", "fail")
    )
    queue(tmp_path / "q", [{"id": "A"}, {"id": "B"}], journal)
    assert read_queues(tmp_path, NEW_YORK)[0].done == 1


@pytest.mark.parametrize("tasks", [b"", b"{}", b'["A"]', b'[{"title": "x"}]', b'[{"id": 5}]', b"\xff"])
def test_a_queue_that_cannot_be_used_is_left_out(tmp_path, tasks):
    queue(tmp_path / "bad", tasks)
    queue(tmp_path / "good", [{"id": "A"}])
    assert [news.name for news in read_queues(tmp_path, NEW_YORK)] == ["good"]


def test_queues_of_the_same_moment_are_ordered_by_name(tmp_path):
    for name in ("b", "c", "a"):
        queue(tmp_path / name, [{"id": "A"}], line("2027-01-01 10:00:00", "start", task="A"))
    assert [news.name for news in read_queues(tmp_path, NEW_YORK)] == ["a", "b", "c"]


def test_scores_that_are_none(tmp_path):
    items = [
        {"title": "true", "score": True},
        {"title": "text", "score": "99"},
        {"title": "nothing"},
        {"title": "minus", "score": -5},
        {"title": "zero", "score": 0},
    ]
    day(tmp_path, "2027-01-02", {"items": items})
    assert read_briefing(tmp_path, TODAY).titles == ("zero", "minus", "true")


def test_infinite_scores_and_titles_as_they_are(tmp_path):
    raw = b'{"items": [{"title": " <b>a</b> ", "score": 1}, {"title": "inf", "score": Infinity}, {"title": "nan", "score": NaN}]}'
    day(tmp_path, "2027-01-02", raw)
    assert read_briefing(tmp_path, TODAY).titles == (" <b>a</b> ", "inf", "nan")


def test_a_day_without_items_and_a_very_old_one(tmp_path):
    day(tmp_path, "2025-02-28", {"items": []})
    day(tmp_path, "2025-02-30", {"items": [{"title": "no such day"}]})
    day(tmp_path, "20270101", {"items": [{"title": "another form"}]})
    (tmp_path / "2027-01-01").write_text("a file")
    assert read_briefing(tmp_path, TODAY) == BriefingNews(date(2025, 2, 28), ())


@pytest.mark.parametrize("meta", [b"", b"[]", b'{"items": {}}', b"\xff", b"{}"])
def test_the_newest_day_is_broken(tmp_path, meta):
    day(tmp_path, "2027-01-01", {"items": [{"title": "older", "score": 1}]})
    day(tmp_path, "2027-01-02", meta)
    with pytest.raises(SourceError):
        read_briefing(tmp_path, TODAY)


def test_only_days_that_have_not_come_yet(tmp_path):
    day(tmp_path, "2027-01-03", {"items": []})
    with pytest.raises(SourceError):
        read_briefing(tmp_path, TODAY)
