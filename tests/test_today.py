from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from home_inbox.items import SourceError
from home_inbox.sources import BriefingNews, QueueNews
from home_inbox.today import DaySources, InboxNews, compose_today, days_ago

INDIA = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 29, 1, 30, tzinfo=UTC)  # 07:00 in India
TODAY = date(2026, 12, 29)
GARDEN = QueueNews("garden", 12, 12, 0, NOW - timedelta(hours=1))
KITCHEN = QueueNews("kitchen", 5, 9, 2, NOW - timedelta(hours=3))


def fail(*_):
    raise SourceError("/home/owner/secret cannot be read")


def day(now=NOW, **changes):
    sources = {
        "queues": lambda: (GARDEN, KITCHEN),
        "briefing": lambda today: BriefingNews(TODAY, ("A small tutor", "Lamps that listen!")),
        "open_ideas": lambda: 4,
        "inbox": lambda: InboxNews(0, 0),
        **changes,
    }
    return compose_today(DaySources(**sources), now=now, time_zone=INDIA).split("\n")


def test_a_whole_day():
    assert day() == [
        "Good morning. It is Tuesday, 29 December.",
        "Night queues: garden, 12 of 12 tasks done. kitchen, 5 of 9 tasks done, 2 blocked.",
        "Briefing: A small tutor. Lamps that listen!",
        "Ideas: 4 open.",
    ]


@pytest.mark.parametrize(
    ("hours", "greeting"),
    [
        (4.9, "Good morning. It is Tuesday, 29"),
        (5, "Good afternoon"),
        (11, "Good evening"),
        (17, "Good morning. It is Wednesday, 30"),
    ],
)
def test_the_greeting_follows_the_local_time(hours, greeting):
    assert day(NOW + timedelta(hours=hours))[0].startswith(greeting)


def test_old_news_says_its_age():
    old = QueueNews("garden", 1, 2, 0, NOW - timedelta(days=3))
    lines = day(queues=lambda: (old,), briefing=lambda today: BriefingNews(date(2026, 12, 28), ("A lamp",)))
    assert lines[1] == "Night queues: nothing new, the last event was 3 days ago."
    assert lines[2] == "Briefing from yesterday: A lamp."
    assert [days_ago(date(2026, 12, n), TODAY) for n in (30, 29, 28, 9)] == [
        "today",
        "today",
        "yesterday",
        "20 days ago",
    ]


def test_nothing_has_happened():
    lines = day(
        queues=lambda: (QueueNews("new", 0, 3, 0, None),), briefing=lambda today: BriefingNews(today, ())
    )
    assert lines[1:3] == ["Night queues: nothing has run yet.", "Briefing: nothing to report."]


@pytest.mark.parametrize(
    ("source", "line"),
    [
        ("queues", "Night queues: not available."),
        ("briefing", "Briefing: not available."),
        ("open_ideas", "Ideas: not available."),
        ("inbox", "Inbox: not available."),
    ],
)
def test_a_missing_source_does_not_take_the_others_away(source, line):
    lines = day(**{source: fail})
    assert line in lines
    assert len(lines) == (5 if source == "inbox" else 4)
    assert "secret" not in "\n".join(lines)


def test_titles_from_the_web_are_made_speakable():
    titles = ("**Read**\nthis https://a.example/x", "word " * 60, " * ")
    [line] = [line for line in day(briefing=lambda today: BriefingNews(today, titles)) if "Briefing" in line]
    assert line.startswith("Briefing: Read. this a link. word word")
    assert line.endswith("word…")
    assert len(line) < 160


def test_what_is_stuck_in_the_inbox():
    assert day(inbox=lambda: InboxNews(1, 2))[-1] == "Inbox: 1 parked, 2 waiting for a transcription engine."
    assert day(inbox=lambda: InboxNews(1, 0))[-1] == "Inbox: 1 parked."


def test_only_three_fresh_queues():
    queues = tuple(QueueNews(f"q{n}", 1, 1, 0, NOW - timedelta(hours=6 * n)) for n in range(1, 6))
    assert day(queues=lambda: queues)[1] == (
        "Night queues: q1, 1 of 1 tasks done. q2, 1 of 1 tasks done. q3, 1 of 1 tasks done."
    )
