"""The day as a few sentences to be read aloud. Whatever is missing, the rest is still said."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from home_inbox.sources import BriefingNews, QueueNews
from home_inbox.speech import SENTENCE_ENDS, shorten, speakable

MOST_QUEUES = 3
MOST_TITLE_CHARACTERS = 120
NEWS_FOR = timedelta(hours=24)
log = logging.getLogger(__name__)

_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


@dataclass(frozen=True)
class InboxNews:
    """How many items wait for the owner, and how many for an engine that is not set up."""

    parked: int
    not_configured: int


@dataclass(frozen=True)
class DaySources:
    """Where the day comes from, as functions. Each may raise any Exception; that part is then "not available".

    queues()         as read_queues: the newest event first
    briefing(today)  as read_briefing, for the owner's local day
    open_ideas()     how many ideas are open
    inbox()          what is stuck in the inbox
    """

    queues: Callable[[], tuple[QueueNews, ...]]
    briefing: Callable[[date], BriefingNews]
    open_ideas: Callable[[], int]
    inbox: Callable[[], InboxNews]


def days_ago(day: date, today: date) -> str:
    """ "today", "yesterday" or "3 days ago". A day after `today` counts as today."""
    difference = (today - day).days
    if difference <= 0:
        return "today"
    if difference == 1:
        return "yesterday"
    return f"{difference} days ago"


def compose_today(sources: DaySources, *, now: datetime, time_zone: ZoneInfo) -> str:
    """The day in these lines, joined with "\\n", without one at the end. "Local" means in `time_zone`.

    1. "Good morning. It is Tuesday, 29 December." in English, by the local time: "Good morning" before 12:00, "Good
       afternoon" before 18:00, then "Good evening".

    2. "Night queues: garden, 12 of 12 tasks done. kitchen, 5 of 9 tasks done, 2 blocked."
       The first MOST_QUEUES queues, in the order given, whose last event is not older than NEWS_FOR (exactly that old
       still counts). ", 2 blocked" is there only when it is not 0. When no queue is that fresh:
       "Night queues: nothing new, the last event was 3 days ago." with `days_ago` for the local day of the newest
       event, and "Night queues: nothing has run yet." when no queue has ever had an event or there are no queues.

    3. "Briefing: A small tutor. Lamps that listen!" with the titles in the order given.
       When its day is before the local day: "Briefing from yesterday: ..." or "Briefing from 3 days ago: ...".
       Each title is made `speakable` and shortened to MOST_TITLE_CHARACTERS with `shorten`, and gets a "." unless it
       ends in one of SENTENCE_ENDS or "…". Titles with nothing to say are left out, and when none is left it is
       "Briefing: nothing to report." (or "Briefing from yesterday: nothing to report.").

    4. "Ideas: 4 open."

    5. "Inbox: 1 parked, 2 waiting for a transcription engine." with only the parts that are not 0, and no line at all
       when both are.

    When a source raises an Exception, its line is "Night queues: not available.", "Briefing: not available.",
    "Ideas: not available." or "Inbox: not available.", and the error is logged as a warning. The text of the error is
    never in the result: it may hold paths, and nobody wants to hear them.

    Names of queues are made `speakable` too. Each source is asked once. `now` is timezone-aware.
    """
    local_now = now.astimezone(time_zone)
    local_day = local_now.date()
    lines = [
        _greeting_line(local_now),
        _queues_line(sources, now=now, time_zone=time_zone, local_day=local_day),
        _briefing_line(sources, local_day=local_day),
        _ideas_line(sources),
    ]
    inbox_line = _inbox_line(sources)
    if inbox_line is not None:
        lines.append(inbox_line)
    return "\n".join(lines)


def _greeting_line(local_now: datetime) -> str:
    if local_now.hour < 12:
        greeting = "Good morning"
    elif local_now.hour < 18:
        greeting = "Good afternoon"
    else:
        greeting = "Good evening"
    weekday = _WEEKDAYS[local_now.weekday()]
    month = _MONTHS[local_now.month - 1]
    return f"{greeting}. It is {weekday}, {local_now.day} {month}."


def _queues_line(sources: DaySources, *, now: datetime, time_zone: ZoneInfo, local_day: date) -> str:
    try:
        queues = tuple(sources.queues())
        fresh = [
            queue
            for queue in queues
            if queue.last_event_at is not None and now - queue.last_event_at <= NEWS_FOR
        ]
        if fresh:
            return "Night queues: " + " ".join(_queue_sentence(queue) for queue in fresh[:MOST_QUEUES])
        events = [queue.last_event_at for queue in queues if queue.last_event_at is not None]
        if not events:
            return "Night queues: nothing has run yet."
        newest_day = max(events).astimezone(time_zone).date()
        return f"Night queues: nothing new, the last event was {days_ago(newest_day, local_day)}."
    except Exception as error:  # noqa: BLE001 -- one failing source must not take the other lines away
        log.warning("queues source failed: %s", error, exc_info=True)
        return "Night queues: not available."


def _queue_sentence(queue: QueueNews) -> str:
    sentence = f"{speakable(queue.name)}, {queue.done} of {queue.total} tasks done"
    if queue.blocked:
        sentence += f", {queue.blocked} blocked"
    return sentence + "."


def _briefing_line(sources: DaySources, *, local_day: date) -> str:
    try:
        briefing = sources.briefing(local_day)
        prefix = _briefing_prefix(briefing, local_day)
        titles = [
            title for title in (_title_sentence(title) for title in briefing.titles) if title is not None
        ]
        if not titles:
            return f"{prefix}nothing to report."
        return prefix + " ".join(titles)
    except Exception as error:  # noqa: BLE001 -- one failing source must not take the other lines away
        log.warning("briefing source failed: %s", error, exc_info=True)
        return "Briefing: not available."


def _briefing_prefix(briefing: BriefingNews, local_day: date) -> str:
    if briefing.day < local_day:
        return f"Briefing from {days_ago(briefing.day, local_day)}: "
    return "Briefing: "


def _title_sentence(title: str) -> str | None:
    spoken = speakable(title)
    if not spoken:
        return None
    shortened = shorten(spoken, MOST_TITLE_CHARACTERS)
    if not shortened:
        return None
    if shortened[-1] not in SENTENCE_ENDS and shortened[-1] != "…":
        shortened += "."
    return shortened


def _ideas_line(sources: DaySources) -> str:
    try:
        return f"Ideas: {sources.open_ideas()} open."
    except Exception as error:  # noqa: BLE001 -- one failing source must not take the other lines away
        log.warning("ideas source failed: %s", error, exc_info=True)
        return "Ideas: not available."


def _inbox_line(sources: DaySources) -> str | None:
    try:
        news = sources.inbox()
        parts: list[str] = []
        if news.parked:
            parts.append(f"{news.parked} parked")
        if news.not_configured:
            parts.append(f"{news.not_configured} waiting for a transcription engine")
        if not parts:
            return None
        return f"Inbox: {', '.join(parts)}."
    except Exception as error:  # noqa: BLE001 -- one failing source must not take the other lines away
        log.warning("inbox source failed: %s", error, exc_info=True)
        return "Inbox: not available."
