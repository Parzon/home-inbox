"""What the other modules share: an item, its kinds and states, the errors a step can end with, times as text."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

KINDS = ("text", "link", "audio", "image", "file", "recording")
"""audio is a voice note and becomes text; a recording is a meeting or a call and is only kept, for `meeting-notes`."""

WAITING = "waiting"
DONE = "done"
PARKED = "parked"
NOT_CONFIGURED = "not-configured"
STATES = (WAITING, DONE, PARKED, NOT_CONFIGURED)
"""waiting: to be worked on, now or at `next_try_at`. done: `result` says where it went. parked: given up, `reason`
says why, and only the owner can send it back. not-configured: its kind needs an engine that is not set up."""

ITEM_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{12}")
"""What an id must match in full before it is used in a file name."""


class TemporaryError(Exception):
    """A step failed for a reason that can pass by itself. str() is the reason, for the owner."""


class PermanentError(Exception):
    """A step failed and will fail again. str() is the reason, for the owner."""


class SourceError(Exception):
    """Something outside has no answer right now. str() is the reason, for the log."""


@dataclass(frozen=True)
class Item:
    """One thing that was sent. `content` is not here: see Store.read_body.

    `received_at` and `next_try_at` are timezone-aware UTC, to the second. `digest` is the SHA-256 of kind and content
    in hexadecimal, `size` the length of the content in bytes. `name` is what the client called it and `content_type`
    what the client said it is: both are untrusted, for showing and never a path, and "" when absent.
    """

    id: str
    kind: str
    received_at: datetime
    digest: str
    size: int
    name: str = ""
    content_type: str = ""
    state: str = WAITING
    attempts: int = 0
    next_try_at: datetime | None = None
    reason: str = ""
    result: str = ""


def iso_time(moment: datetime) -> str:
    """`moment` in UTC to the second: "2026-12-29T00:30:00Z".

    Raises ValueError for a datetime without a time zone, because it could mean any of 24 moments.
    """
    if moment.tzinfo is None:
        raise ValueError(f"a time without a time zone: {moment.isoformat()}")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(text: str) -> datetime:
    """The reverse of `iso_time`. Raises ValueError for text that is not a time or has no time zone."""
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError(f"a time without a time zone: {text}")
    return moment.astimezone(UTC).replace(microsecond=0)


def item_to_json(item: Item) -> bytes:
    """The record of an item: an indented JSON object with the field names of Item, times as `iso_time`."""
    record: dict[str, Any] = {
        **vars(item),
        "received_at": iso_time(item.received_at),
        "next_try_at": iso_time(item.next_try_at) if item.next_try_at else None,
    }
    return (json.dumps(record, indent=2) + "\n").encode("utf-8")


def item_from_json(content: bytes) -> Item:
    """The item of a record. Raises ValueError when it is not one: not JSON, a field that is absent, unknown or of
    another type, an unknown kind or state, an id that does not match ITEM_ID."""
    try:
        record = json.loads(content)
    except RecursionError as error:
        raise ValueError("the record is nested too deeply") from error
    if not isinstance(record, dict):
        raise ValueError("the record is not an object")
    texts = ("id", "kind", "received_at", "digest", "name", "content_type", "state", "reason", "result")
    numbers = ("size", "attempts")
    if set(record) != {*texts, *numbers, "next_try_at"}:
        raise ValueError("the record does not have exactly the fields of an item")
    if any(not isinstance(record[name], str) for name in texts):
        raise ValueError("a text field of the record is not text")
    if any(type(record[name]) is not int or record[name] < 0 for name in numbers):
        raise ValueError("a number of the record is not a whole number from 0")
    if record["next_try_at"] is not None and not isinstance(record["next_try_at"], str):
        raise ValueError("next_try_at is neither a time nor null")
    if record["kind"] not in KINDS or record["state"] not in STATES or not ITEM_ID.fullmatch(record["id"]):
        raise ValueError("the kind, the state or the id of the record is unknown")
    next_try_at = parse_time(record["next_try_at"]) if record["next_try_at"] is not None else None
    return Item(**{**record, "received_at": parse_time(record["received_at"]), "next_try_at": next_try_at})
