"""What other programs on this machine did, read from the files they leave: the night queues and the briefing.

Nothing here writes, and nothing here is about how it sounds: see `today` for that.
"""

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DEFAULT_MOST_ATTEMPTS = 3
TOP_TITLES = 3


@dataclass(frozen=True)
class QueueNews:
    """One night queue: how many tasks it has, how many are done, how many are blocked, and when something last
    happened (UTC, None when nothing ever did)."""

    name: str
    done: int
    total: int
    blocked: int
    last_event_at: datetime | None


@dataclass(frozen=True)
class BriefingNews:
    """The best titles of one day's briefing, best first, at most TOP_TITLES. They are text from the web."""

    day: date
    titles: tuple[str, ...]


def read_queues(folder: Path, time_zone: ZoneInfo) -> tuple[QueueNews, ...]:
    """Every queue in `folder`: newest `last_event_at` first, queues without events last, and then by name.

    A queue is a direct sub-folder, named like the queue, with these files:

      tasks.json     a JSON list of objects that each have a text "id". A sub-folder without this file is no queue; one
                     whose file cannot be used is left out, so that it does not hide the others
      journal.jsonl  one JSON object per line, oldest first. May be absent: then nothing has happened yet
                       {"t": "2026-12-28 19:36:56", "ev": "start", "task": "D1", "n": 1}
                       {"t": "2026-12-28 19:38:15", "ev": "ok", "task": "D1", "n": 1}
                       {"t": "2026-12-28 19:40:00", "ev": "stop", "done": ["D1"]}
                     A line counts when it is an object with a text "ev" and a "t" written exactly like these, which is
                     a real time. Every other line is ignored: a power cut can leave half a line, in the middle too
      config.json    may hold {"max_attempts": 2}. When the file or the number is absent, or not a whole number from
                     1, it is DEFAULT_MOST_ATTEMPTS

    A task is done when it has an "ok" event or is in the "done" list of a "stop" event. It is blocked when it is not
    done and has at least `max_attempts` "fail" events. Ids that are not in tasks.json do not count.
    `last_event_at` is the time of the last line that counts, of any kind. The times are local times in `time_zone`.

    Raises SourceError when `folder` itself cannot be listed.
    """
    raise NotImplementedError


def read_briefing(outbox: Path, today: date) -> BriefingNews:
    """The newest finished briefing that is not from after `today`, however old it is.

    The briefing makes one folder per day in `outbox`, named "2026-12-29". A day is finished when its folder holds
    `meta.json`; names such as "2026-12-29.tmp" are never used.

        {"date": "2026-12-29", "items": [
            {"title": "A small tutor", "url": "https://a.example/1", "source": "arxiv", "summary": "...",
             "reason": "...", "score": 21.5}]}

    `day` comes from the name of the folder. `titles` are the TOP_TITLES titles with the highest `score`, unchanged; equal scores
    keep the order of the file, and items whose score is not a finite number (true and false are none) come after all
    others in the order of the file. Items that are not objects, or without a title that is text and not blank, are
    left out.

    Raises SourceError when there is no finished day, and when the newest one cannot be read or is not an object with a
    list called "items": then an older one is not used in its place.
    """
    raise NotImplementedError
