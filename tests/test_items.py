import json
from datetime import UTC, datetime, timedelta, timezone

import pytest

from home_inbox.items import Item, iso_time, item_from_json, item_to_json, parse_time

AT = datetime(2026, 12, 29, 0, 30, tzinfo=UTC)
ITEM = Item("20261229-003000-0123456789ab", "text", AT, "0123456789ab" + "0" * 52, 5, name="कल्पना")


def test_a_record_comes_back_as_the_same_item():
    assert item_from_json(item_to_json(ITEM)) == ITEM
    retried = Item(
        **{**vars(ITEM), "attempts": 2, "next_try_at": AT + timedelta(minutes=2), "reason": "busy"}
    )
    assert item_from_json(item_to_json(retried)) == retried


@pytest.mark.parametrize(
    "change",
    [
        {"kind": "video"},
        {"state": "lost"},
        {"id": "../x"},
        {"size": "5"},
        {"size": True},
        {"attempts": -1},
        {"extra": 1},
    ],
)
def test_a_record_that_is_not_an_item(change):
    with pytest.raises(ValueError):
        item_from_json(json.dumps({**json.loads(item_to_json(ITEM)), **change}).encode())


@pytest.mark.parametrize("content", [b"", b"{", b"[]", b"\xff", b"{}"])
def test_content_that_is_no_record(content):
    with pytest.raises(ValueError):
        item_from_json(content)


def test_times_are_utc_to_the_second():
    india = timezone(timedelta(hours=5, minutes=30))
    assert iso_time(datetime(2026, 12, 29, 6, 0, 0, 999, tzinfo=india)) == "2026-12-29T00:30:00Z"
    assert parse_time("2026-12-29T06:00:00+05:30") == AT
    with pytest.raises(ValueError, match="time zone"):
        iso_time(datetime(2026, 12, 29))  # noqa: DTZ001
    with pytest.raises(ValueError, match="time zone"):
        parse_time("2026-12-29T06:00:00")
