"""What other programs on this machine did, read from the files they leave: the night queues and the briefing.

Nothing here writes, and nothing here is about how it sounds: see `today` for that.
"""

import json
import math
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from home_inbox.items import SourceError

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
    try:
        entries = list(folder.iterdir())
    except OSError as error:
        raise SourceError("cannot list the queue folder") from error
    queues: list[QueueNews] = []
    for entry in entries:
        if not entry.is_dir():
            continue
        task_ids = _read_task_ids(entry / "tasks.json")
        if task_ids is None:
            continue
        max_attempts = _max_attempts(entry / "config.json")
        done_ids, fail_counts, last_event_at = _read_journal(entry / "journal.jsonl", task_ids, time_zone)
        blocked = sum(
            1
            for task_id in task_ids
            if task_id not in done_ids and fail_counts.get(task_id, 0) >= max_attempts
        )
        queues.append(
            QueueNews(
                name=entry.name,
                done=len(done_ids),
                total=len(task_ids),
                blocked=blocked,
                last_event_at=last_event_at,
            )
        )
    queues.sort(key=lambda queue: queue.name)
    queues.sort(key=lambda queue: (queue.last_event_at is not None, queue.last_event_at), reverse=True)
    return tuple(queues)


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
    try:
        entries = list(outbox.iterdir())
    except OSError as error:
        raise SourceError("cannot list the briefing outbox") from error
    newest: tuple[date, Path] | None = None
    for entry in entries:
        if not entry.is_dir():
            continue
        day = _parse_day_name(entry.name)
        if day is None or day > today or not (entry / "meta.json").exists():
            continue
        if newest is None or day > newest[0]:
            newest = (day, entry)
    if newest is None:
        raise SourceError("no finished briefing")
    day, folder = newest
    try:
        parsed = json.loads((folder / "meta.json").read_bytes().decode("utf-8"))
    except (OSError, ValueError, RecursionError) as error:
        raise SourceError("the newest briefing cannot be read") from error
    if not isinstance(parsed, dict) or not isinstance(parsed.get("items"), list):
        raise SourceError("the newest briefing has no items list")
    return BriefingNews(day, _briefing_titles(parsed["items"]))


_DAY_NAME = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_JOURNAL_TIME = re.compile(r"(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})")


def _parse_day_name(name: str) -> date | None:
    match = _DAY_NAME.fullmatch(name)
    if match is None:
        return None
    parts = match.groups()
    try:
        return date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None


def _parse_journal_time(text: str, time_zone: ZoneInfo) -> datetime | None:
    match = _JOURNAL_TIME.fullmatch(text)
    if match is None:
        return None
    parts = match.groups()
    try:
        moment = datetime(
            int(parts[0]),
            int(parts[1]),
            int(parts[2]),
            int(parts[3]),
            int(parts[4]),
            int(parts[5]),
            tzinfo=time_zone,
        )
    except ValueError:
        return None
    return moment.astimezone(UTC)


def _read_task_ids(path: Path) -> set[str] | None:
    try:
        parsed = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(parsed, list):
        return None
    task_ids: set[str] = set()
    for entry in parsed:
        if not isinstance(entry, dict):
            return None
        task_id = entry.get("id")
        if not isinstance(task_id, str):
            return None
        task_ids.add(task_id)
    return task_ids


def _max_attempts(path: Path) -> int:
    try:
        parsed = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return DEFAULT_MOST_ATTEMPTS
    if not isinstance(parsed, dict):
        return DEFAULT_MOST_ATTEMPTS
    value = parsed.get("max_attempts")
    if type(value) is not int or value < 1:
        return DEFAULT_MOST_ATTEMPTS
    return value


def _journal_event(raw_line: bytes, time_zone: ZoneInfo) -> tuple[dict[str, Any], datetime] | None:
    try:
        parsed = json.loads(raw_line.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    if not isinstance(parsed, dict):
        return None
    if not isinstance(parsed.get("ev"), str) or not isinstance(parsed.get("t"), str):
        return None
    moment = _parse_journal_time(parsed["t"], time_zone)
    if moment is None:
        return None
    return parsed, moment


def _read_journal(
    path: Path, task_ids: set[str], time_zone: ZoneInfo
) -> tuple[set[str], dict[str, int], datetime | None]:
    done_ids: set[str] = set()
    fail_counts: dict[str, int] = {}
    last_event_at: datetime | None = None
    try:
        content = path.read_bytes()
    except OSError:
        return done_ids, fail_counts, last_event_at
    for raw_line in content.split(b"\n"):
        event = _journal_event(raw_line, time_zone)
        if event is None:
            continue
        parsed, moment = event
        last_event_at = moment
        event_kind = parsed["ev"]
        if event_kind == "ok":
            task_id = parsed.get("task")
            if isinstance(task_id, str) and task_id in task_ids:
                done_ids.add(task_id)
        elif event_kind == "stop":
            done_list = parsed.get("done")
            if isinstance(done_list, list):
                for entry in done_list:
                    if isinstance(entry, str) and entry in task_ids:
                        done_ids.add(entry)
        elif event_kind == "fail":
            task_id = parsed.get("task")
            if isinstance(task_id, str) and task_id in task_ids:
                fail_counts[task_id] = fail_counts.get(task_id, 0) + 1
    return done_ids, fail_counts, last_event_at


def _briefing_titles(items: list[Any]) -> tuple[str, ...]:
    scored: list[tuple[str, int | float]] = []
    unscored: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        score = item.get("score")
        if (type(score) is int or type(score) is float) and math.isfinite(score):
            scored.append((title, score))
        else:
            unscored.append(title)
    scored.sort(key=lambda entry: entry[1], reverse=True)
    return tuple([title for title, _score in scored] + unscored)[:TOP_TITLES]
