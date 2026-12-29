from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from home_inbox.sources import BriefingNews, QueueNews
from home_inbox.today import DaySources, InboxNews, compose_today, days_ago

KIRITIMATI = ZoneInfo("Pacific/Kiritimati")  # 14 hours ahead of UTC
NOW = datetime(2027, 1, 1, 10, 0, tzinfo=UTC)  # 00:00 on 2 January there
TODAY = date(2027, 1, 2)


def day(now=NOW, **changes):
    sources = {
        "queues": lambda: (),
        "briefing": lambda today: BriefingNews(today, ("x",)),
        "open_ideas": lambda: 0,
        "inbox": lambda: InboxNews(0, 0),
        **changes,
    }
    return compose_today(DaySources(**sources), now=now, time_zone=KIRITIMATI)


def queue(name="q", hours=1.0, done=1, total=2, blocked=0):
    return QueueNews(name, done, total, blocked, NOW - timedelta(hours=hours))


def test_everything_is_empty():
    assert day() == (
        "Good morning. It is Saturday, 2 January.\nNight queues: nothing has run yet.\nBriefing: x.\nIdeas: 0 open."
    )


def test_the_clock_may_be_in_another_zone():
    now = NOW.astimezone(timezone(timedelta(hours=-5)))
    assert day(now) == day()


@pytest.mark.parametrize(
    ("minutes", "greeting"),
    [(719, "morning"), (720, "afternoon"), (1079, "afternoon"), (1080, "evening"), (1439, "evening")],
)
def test_the_hours_of_the_greeting(minutes, greeting):
    assert day(NOW + timedelta(minutes=minutes)).startswith(f"Good {greeting}. It is Saturday, 2 January.")


def test_the_briefing_is_asked_for_the_local_day():
    asked = []

    def briefing(today):
        asked.append(today)
        return BriefingNews(date(2026, 12, 25), ("a?", "b…", "c।"))

    assert "Briefing from 8 days ago: a? b… c।" in day(briefing=briefing).split("\n")
    assert asked == [TODAY]


def test_other_ends_get_a_full_stop():
    lines = day(briefing=lambda today: BriefingNews(today, ("a:", "b)"))).split("\n")
    assert "Briefing: a:. b)." in lines


def test_an_old_briefing_without_titles():
    lines = day(briefing=lambda today: BriefingNews(date(2027, 1, 1), ("*", " "))).split("\n")
    assert "Briefing from yesterday: nothing to report." in lines


def test_the_limit_of_fresh_news():
    fresh = day(queues=lambda: (queue(hours=24),))
    assert "Night queues: q, 1 of 2 tasks done." in fresh.split("\n")
    noon = NOW + timedelta(hours=12)
    old = QueueNews("q", 1, 2, 0, noon - timedelta(hours=24, seconds=1))
    assert "Night queues: nothing new, the last event was yesterday." in day(
        noon, queues=lambda: (old,)
    ).split("\n")


def test_the_age_counts_local_days():
    # 25 hours before local midnight is 23:00 two days ago
    lines = day(queues=lambda: (queue(hours=25),)).split("\n")
    assert "Night queues: nothing new, the last event was 2 days ago." in lines


def test_old_and_new_queues_are_told_apart():
    never = QueueNews("never", 0, 5, 0, None)
    queues = (queue("new_one", hours=2, blocked=1), queue("old", hours=30), never)
    assert "Night queues: new one, 1 of 2 tasks done, 1 blocked." in day(queues=lambda: queues).split("\n")
    lines = day(queues=lambda: (queue("old", hours=100), never)).split("\n")
    assert "Night queues: nothing new, the last event was 5 days ago." in lines


@pytest.mark.parametrize(
    "error", [OSError("disk"), KeyError("x"), RuntimeError("/secret"), ZeroDivisionError()]
)
def test_whatever_goes_wrong_only_one_line_is_lost(error, caplog):
    def fail(*_):
        raise error

    text = day(queues=fail, briefing=fail, open_ideas=fail, inbox=fail)
    assert text.split("\n")[1:] == [
        "Night queues: not available.",
        "Briefing: not available.",
        "Ideas: not available.",
        "Inbox: not available.",
    ]
    assert len([record for record in caplog.records if record.levelname == "WARNING"]) == 4


def test_a_title_of_the_longest_length():
    titles = ("a" * 120, "First sentence. " + "b" * 200, "c" * 121)
    [line] = [
        line
        for line in day(briefing=lambda today: BriefingNews(today, titles)).split("\n")
        if "Brief" in line
    ]
    assert line == f"Briefing: {'a' * 120}. First sentence. {'c' * 119}…"


def test_only_voice_notes_are_waiting():
    assert day(inbox=lambda: InboxNews(0, 3)).endswith("\nInbox: 3 waiting for a transcription engine.")


def test_ages():
    assert [days_ago(date(2027, 1, 2) - timedelta(days=n), TODAY) for n in (-3, 0, 1, 2, 365)] == [
        "today",
        "today",
        "yesterday",
        "2 days ago",
        "365 days ago",
    ]
