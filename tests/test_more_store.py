import hashlib
import json
import logging
import os
import subprocess
import sys
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

import home_inbox
from home_inbox.items import item_to_json
from home_inbox.store import Store

AT = datetime(2027, 1, 1, 3, 4, 5, 999999, tzinfo=timezone(timedelta(hours=5, minutes=30)))
UTC_AT = datetime(2026, 12, 31, 21, 34, 5, tzinfo=UTC)


def files(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def test_the_id_uses_utc_and_the_hash_of_kind_and_content(tmp_path):
    content = b"\x00\xff\n"
    item = Store(tmp_path).save("audio", content, now=AT, name="घर", content_type="audio/mp4").item
    digest = hashlib.sha256(b"audio\n" + content).hexdigest()
    assert (item.id, item.digest, item.received_at) == (f"20261231-213405-{digest[:12]}", digest, UTC_AT)
    assert files(tmp_path) == {f"{item.id}.body": content, f"{item.id}.json": item_to_json(item)}


@pytest.mark.parametrize(
    ("seconds", "items"), [(0, 1), (86_400, 1), (86_401, 2), (-86_400, 1), (-86_401, 2), (3 * 86_400, 2)]
)
def test_the_limits_of_a_day(tmp_path, seconds, items):
    at = AT.replace(microsecond=0)
    Store(tmp_path).save("text", b"x", now=at)
    Store(tmp_path).save("text", b"x", now=at + timedelta(seconds=seconds))
    assert len(Store(tmp_path).items()) == items


def test_the_day_counts_from_the_first_time_and_not_from_the_last(tmp_path):
    store = Store(tmp_path)
    first = store.save("text", b"x", now=AT)
    assert store.save("text", b"x", now=AT + timedelta(hours=20)).item == first.item
    assert store.save("text", b"x", now=AT + timedelta(hours=40)).is_new


def test_sending_again_changes_nothing_of_a_finished_item(tmp_path):
    store = Store(tmp_path)
    item = store.save("link", b"https://a.example", now=AT, name="first").item
    done = replace(item, state="done", attempts=1, result="/notes/x")
    store.update(done)
    before = files(tmp_path)
    again = Store(tmp_path).save("link", b"https://a.example", now=AT + timedelta(hours=1), name="second")
    assert (again.item, again.is_new) == (done, False)
    assert files(tmp_path) == before


def test_an_empty_folder_is_not_made_for_nothing(tmp_path):
    store = Store(tmp_path / "a" / "items")
    assert store.items() == ()
    assert store.get("20261231-213405-0123456789ab") is None
    assert not (tmp_path / "a").exists()


def test_items_of_the_same_second_are_ordered_by_id(tmp_path):
    store = Store(tmp_path)
    for number in range(8):
        store.save("file", bytes([number]), now=AT)
    ids = [item.id for item in store.items()]
    assert ids == sorted(ids)
    assert len(ids) == 8


def test_ids_that_leave_the_folder(tmp_path):
    store = Store(tmp_path / "items")
    item = store.save("text", b"x", now=AT).item
    (tmp_path / "secret.json").write_bytes(item_to_json(item))
    (tmp_path / "secret.body").write_bytes(b"secret")
    for item_id in ("../secret", f"../items/{item.id}", item.id.upper() + ".", f"{item.id}.json", "*"):
        assert store.get(item_id) is None
        with pytest.raises(KeyError):
            store.read_body(item_id)


def test_a_body_that_is_gone(tmp_path):
    store = Store(tmp_path)
    item = store.save("text", b"x", now=AT).item
    (tmp_path / f"{item.id}.body").unlink()
    with pytest.raises(KeyError):
        store.read_body(item.id)
    assert store.items() == (item,)


def test_damaged_and_foreign_records_are_left_out_with_a_warning(tmp_path, caplog):
    store = Store(tmp_path)
    good = store.save("text", b"good", now=AT).item
    copied = "20261231-213405-aaaaaaaaaaaa"
    (tmp_path / f"{copied}.json").write_bytes(item_to_json(good))
    half = "20261231-213405-bbbbbbbbbbbb"
    (tmp_path / f"{half}.json").write_bytes(item_to_json(good)[:40])
    with caplog.at_level(logging.WARNING):
        assert store.items() == (good,)
    assert copied in caplog.text
    assert half in caplog.text
    assert store.get(copied) is None


def test_a_change_leaves_the_body_and_no_other_file(tmp_path):
    store = Store(tmp_path)
    item = store.save("text", b"x", now=AT).item
    later = replace(item, attempts=1, next_try_at=UTC_AT + timedelta(minutes=5), reason="busy")
    store.update(later)
    assert Store(tmp_path).items() == (later,)
    assert store.read_body(item.id) == b"x"
    assert len(files(tmp_path)) == 2
    (tmp_path / f"{item.id}.json").unlink()
    with pytest.raises(KeyError):
        store.update(later)
    assert len(files(tmp_path)) == 1


def test_a_change_that_cannot_be_written_keeps_the_old_record(tmp_path, monkeypatch):
    store = Store(tmp_path)
    item = store.save("text", b"x", now=AT).item

    def fail(*_, **__):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail)
        with pytest.raises(OSError, match="No space left"):
            store.update(replace(item, state="done"))
    assert store.get(item.id) == item


KILLED = """
import os, sys
from datetime import datetime, UTC
from pathlib import Path
from home_inbox.store import Store
real, calls = os.fsync, []
def fsync(descriptor):
    calls.append(1)
    if len(calls) == int(sys.argv[2]):
        os._exit(9)
    real(descriptor)
os.fsync = fsync
Store(Path(sys.argv[1])).save("file", b"x" * 100, now=datetime(2026, 12, 31, tzinfo=UTC))
print(len(calls))
"""


def test_a_power_cut_at_any_flush_leaves_all_or_nothing(tmp_path):
    ended = False
    for number in range(1, 20):
        folder = tmp_path / str(number)
        source = {**os.environ, "PYTHONPATH": str(Path(home_inbox.__file__).parent.parent)}
        command = [sys.executable, "-c", KILLED, str(folder), str(number)]
        done = subprocess.run(command, capture_output=True, text=True, env=source)
        for item in Store(folder).items():
            assert Store(folder).read_body(item.id) == b"x" * 100
        if done.returncode == 0:
            ended = True
            assert len(Store(folder).items()) == 1
            break
        assert done.returncode == 9, done.stderr
    assert ended
    assert number > 2, "body and record must both be flushed"


def test_many_threads_with_different_things(tmp_path):
    store = Store(tmp_path)
    threads = [
        threading.Thread(target=lambda n=n: store.save("text", str(n % 5).encode(), now=AT))
        for n in range(40)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(store.read_body(item.id) for item in store.items()) == [b"0", b"1", b"2", b"3", b"4"]


def test_the_record_is_readable_json(tmp_path):
    item = Store(tmp_path).save("text", b"x", now=AT, name="../../etc").item
    record = json.loads((tmp_path / f"{item.id}.json").read_text())
    assert (record["name"], record["received_at"]) == ("../../etc", "2026-12-31T21:34:05Z")
