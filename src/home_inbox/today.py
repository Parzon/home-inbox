"""The day as a few sentences to be read aloud. Whatever is missing, the rest is still said."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from home_inbox.sources import BriefingNews, QueueNews

MOST_QUEUES = 3
MOST_TITLE_CHARACTERS = 120
NEWS_FOR = timedelta(hours=24)
log = logging.getLogger(__name__)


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
    raise NotImplementedError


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
    raise NotImplementedError
