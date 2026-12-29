import hashlib
import os
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from home_inbox.store import Store

NOW = datetime(2026, 12, 29, 0, 30, 0, 250000, tzinfo=UTC)
DIGEST = hashlib.sha256(b"text\nhello").hexdigest()


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "items"


def test_an_item_is_a_body_and_a_record(folder):
    saved = Store(folder).save("text", b"hello", now=NOW, name="../x", content_type="application/json")
    item = saved.item
    assert saved.is_new
    assert item.id == f"20261229-003000-{DIGEST[:12]}"
    assert (item.kind, item.digest, item.size, item.name) == ("text", DIGEST, 5, "../x")
    assert (item.received_at, item.state, item.attempts) == (NOW.replace(microsecond=0), "waiting", 0)
    assert sorted(path.name for path in folder.iterdir()) == [f"{item.id}.body", f"{item.id}.json"]
    assert Store(folder).get(item.id) == item
    assert Store(folder).read_body(item.id) == b"hello"


def test_the_same_thing_within_a_day_is_one_item(folder):
    first = Store(folder).save("text", b"hello", now=NOW).item
    again = Store(folder).save("text", b"hello", now=NOW + timedelta(hours=24), name="other")
    assert (again.item, again.is_new) == (first, False)
    later = Store(folder).save("text", b"hello", now=NOW + timedelta(hours=24, seconds=1))
    assert later.is_new
    assert len(Store(folder).items()) == 2


def test_another_kind_is_another_item(folder):
    store = Store(folder)
    assert store.save("image", b"x", now=NOW).item.id != store.save("file", b"x", now=NOW).item.id


def test_two_threads_with_the_same_thing(folder):
    store = Store(folder)
    barrier = threading.Barrier(8)

    def send():
        barrier.wait()
        store.save("file", b"x" * 100_000, now=NOW)

    threads = [threading.Thread(target=send) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(store.items()) == 1


def test_items_come_oldest_first(folder):
    store = Store(folder)
    assert store.items() == ()
    for minutes in (2, 0, 1):
        store.save("text", str(minutes).encode(), now=NOW + timedelta(minutes=minutes))
    assert [store.read_body(item.id) for item in store.items()] == [b"0", b"1", b"2"]


def test_a_record_can_be_changed(folder):
    store = Store(folder)
    item = store.save("text", b"hello", now=NOW).item
    changed = replace(item, state="parked", attempts=3, reason="too hard")
    store.update(changed)
    assert store.get(item.id) == changed
    with pytest.raises(KeyError):
        store.update(replace(item, id="20261229-003000-000000000000"))


@pytest.mark.parametrize(
    "item_id", ["../x", "", "20261229-003000-000000000000", "20261229-003000-000000000000\n"]
)
def test_an_id_that_leads_nowhere(folder, item_id):
    store = Store(folder)
    store.save("text", b"hello", now=NOW)
    assert store.get(item_id) is None
    with pytest.raises(KeyError):
        store.read_body(item_id)


def test_a_damaged_record_does_not_hide_the_others(folder):
    store = Store(folder)
    good = store.save("text", b"good", now=NOW).item
    bad = store.save("text", b"bad", now=NOW).item
    (folder / f"{bad.id}.json").write_text('{"id": ')
    (folder / "notes.json").write_text("{}")
    assert store.items() == (good,)
    assert store.get(bad.id) is None


def test_a_cut_before_the_record_leaves_nothing_that_is_listed(folder, monkeypatch):
    store = Store(folder)
    real_replace = os.replace

    def fail_for_records(source, target, **options):
        if str(target).endswith(".json"):
            raise OSError(28, "No space left on device")
        real_replace(source, target, **options)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_for_records)
        with pytest.raises(OSError, match="No space left"):
            store.save("text", b"hello", now=NOW)
    assert store.items() == ()
    assert store.save("text", b"hello", now=NOW).is_new
