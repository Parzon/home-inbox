import json
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from home_inbox.items import SourceError
from home_inbox.sources import BriefingNews, QueueNews, read_briefing, read_queues

INDIA = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 12, 29)


def add_queue(folder, name, tasks, *events, config=None):
    place = folder / name
    place.mkdir()
    (place / "tasks.json").write_text(json.dumps([{"id": task} for task in tasks]))
    lines = [json.dumps({"t": f"2026-12-29 {time}", "ev": event, **rest}) for time, event, rest in events]
    (place / "journal.jsonl").write_text("\n".join(lines))
    if config is not None:
        (place / "config.json").write_text(json.dumps(config))
    return place


def add_day(folder, name, items):
    (folder / name).mkdir(parents=True)
    (folder / name / "meta.json").write_text(json.dumps({"date": name, "items": items}))


def entry(title, score):
    return {
        "title": title,
        "url": "https://a.example",
        "source": "a",
        "summary": "",
        "reason": "",
        "score": score,
    }


def test_the_progress_of_a_queue(tmp_path):
    add_queue(
        tmp_path,
        "garden",
        ["A", "B", "C", "D"],
        ("05:00:00", "ok", {"task": "A", "n": 1}),
        ("05:10:00", "stop", {"done": ["A", "B", "Z"]}),
        ("05:20:00", "fail", {"task": "C", "n": 1}),
        ("05:30:00", "fail", {"task": "C", "n": 2}),
        ("06:00:00", "fail", {"task": "D", "n": 1}),
        config={"max_attempts": 2},
    )
    at = datetime(2026, 12, 29, 0, 30, tzinfo=UTC)
    assert read_queues(tmp_path, INDIA) == (
        QueueNews("garden", done=2, total=4, blocked=1, last_event_at=at),
    )


def test_half_a_line_is_ignored(tmp_path):
    place = add_queue(tmp_path, "garden", ["A", "B"], ("05:00:00", "ok", {"task": "A"}))
    with (place / "journal.jsonl").open("ab") as journal:
        journal.write(
            b'\n{"t": "2026-12-2\n\xff\n{"t": "2026-12-29 07:00:00", "ev": "ok", "task": "B"}\n{"t": "yes", "ev": "ok"}'
        )
    [queue] = read_queues(tmp_path, INDIA)
    assert (queue.done, queue.last_event_at) == (2, datetime(2026, 12, 29, 1, 30, tzinfo=UTC))


def test_the_order_of_queues_and_what_is_no_queue(tmp_path):
    add_queue(tmp_path, "new-b", ["A"])
    add_queue(tmp_path, "new-a", ["A"])
    add_queue(tmp_path, "early", ["A"], ("05:00:00", "start", {"task": "A"}))
    add_queue(tmp_path, "late", ["A"], ("06:00:00", "start", {"task": "A"}))
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "tasks.json").write_text("{")
    (tmp_path / "other").mkdir()
    (tmp_path / "file").write_text("x")
    assert [queue.name for queue in read_queues(tmp_path, INDIA)] == ["late", "early", "new-a", "new-b"]


def test_no_folder_of_queues(tmp_path):
    with pytest.raises(SourceError):
        read_queues(tmp_path / "none", INDIA)


def test_the_best_three_titles(tmp_path):
    items = [
        entry("low", 1),
        entry("none", None),
        entry("high", 9.5),
        entry("same", 1),
        "https://a.example",
        entry(" ", 99),
    ]
    add_day(tmp_path, "2026-12-29", items)
    assert read_briefing(tmp_path, TODAY) == BriefingNews(TODAY, ("high", "low", "same"))


def test_the_newest_finished_day_counts(tmp_path):
    add_day(tmp_path, "2026-12-25", [entry("old", 1)])
    add_day(tmp_path, "2026-12-27", [entry("newest", 1)])
    add_day(tmp_path, "2026-12-30", [entry("tomorrow", 1)])
    add_day(tmp_path, "2026-12-28.tmp", [entry("half", 1)])
    (tmp_path / "2026-12-28").mkdir()
    assert read_briefing(tmp_path, TODAY) == BriefingNews(date(2026, 12, 27), ("newest",))


def test_a_briefing_that_cannot_be_used(tmp_path):
    with pytest.raises(SourceError):
        read_briefing(tmp_path, TODAY)
    with pytest.raises(SourceError):
        read_briefing(tmp_path / "none", TODAY)
    add_day(tmp_path, "2026-12-28", [entry("older", 1)])
    add_day(tmp_path, "2026-12-29", {"not": "a list"})
    with pytest.raises(SourceError):
        read_briefing(tmp_path, TODAY)
