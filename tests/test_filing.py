import json
import os
from datetime import UTC, datetime

import pytest

from home_inbox.filing import add_to_reading_list, ending_for, file_attachment, file_note, first_link
from home_inbox.items import Item

ID = "20261229-003000-0123456789ab"
AT = datetime(2026, 12, 29, 0, 30, tzinfo=UTC)


def item(kind="text", **changes):
    return Item(**{"id": ID, "kind": kind, "received_at": AT, "digest": "0" * 64, "size": 1, **changes})


def test_a_note(tmp_path):
    path = file_note(tmp_path / "notes", item(name='दिन "1"'), " two\nlines \n")
    assert path == tmp_path / "notes" / "2026-12" / f"{ID}.md"
    assert path.read_text(encoding="utf-8") == (
        f'---\nid: {ID}\nkind: text\nreceived: 2026-12-29T00:30:00Z\nname: "दिन \\"1\\""\n---\n\ntwo\nlines\n'
    )


def test_a_note_that_the_owner_changed_stays(tmp_path):
    path = file_note(tmp_path, item(), "hello")
    path.write_text("mine")
    assert file_note(tmp_path, item(), "hello") == path
    assert path.read_text() == "mine"


def test_an_attachment_and_its_note(tmp_path):
    sent = item("file", name="../../report.PDF")
    for _ in range(2):
        path = file_attachment(tmp_path, sent, b"%PDF")
    assert path == tmp_path / "2026-12" / f"{ID}.md"
    assert path.read_text().endswith(f'name: "../../report.PDF"\nfile: {ID}.pdf\n---\n')
    assert (tmp_path / "2026-12" / f"{ID}.pdf").read_bytes() == b"%PDF"
    assert len(list((tmp_path / "2026-12").iterdir())) == 2


@pytest.mark.parametrize(
    ("content_type", "name", "ending"),
    [
        ("image/jpeg", "", ".jpg"),
        ("IMAGE/HEIC; x=1", "a.png", ".heic"),
        ("application/octet-stream", "a.b.PDF", ".pdf"),
        ("", "run.sh", ".bin"),
        ("", "a./../x", ".bin"),
        ("", "", ".bin"),
    ],
)
def test_the_ending_of_a_file(content_type, name, ending):
    assert ending_for(item("file", content_type=content_type, name=name)) == ending


@pytest.mark.parametrize(
    ("text", "link"),
    [
        ("see https://a.example/x, then rest", "https://a.example/x"),
        ("(HTTPS://a.example/x).", "HTTPS://a.example/x"),
        ("https://a.example/Lamp_(light)!", "https://a.example/Lamp_(light)"),
        ("no http:// here, but http://b.example", "http://b.example"),
        ("nothing", None),
    ],
)
def test_the_first_link(text, link):
    assert first_link(text) == link


def test_the_reading_list_has_one_line_per_item(tmp_path):
    path = tmp_path / "lists" / "reading.jsonl"
    other = item("link", id="20261229-003001-0123456789ab", name="दिया")
    add_to_reading_list(path, item(), "the lamp book https://a.example/x")
    add_to_reading_list(path, other, "https://b.example")
    add_to_reading_list(path, item(), "the lamp book https://a.example/x")
    first, second = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert first == {
        "id": ID,
        "added": "2026-12-29T00:30:00Z",
        "url": "https://a.example/x",
        "text": "the lamp book https://a.example/x",
    }
    assert (second["url"], second["text"]) == ("https://b.example", "दिया")


def test_what_is_in_the_reading_list_stays(tmp_path):
    path = tmp_path / "reading.jsonl"
    path.write_bytes(b'by hand\n\xff\n{"id": 5}')
    add_to_reading_list(path, item(), "a book")
    old, new = path.read_bytes().split(b'{"id": 5}\n')
    assert old == b"by hand\n\xff\n"
    assert json.loads(new)["url"] is None


def test_a_cut_leaves_the_old_reading_list(tmp_path, monkeypatch):
    path = tmp_path / "reading.jsonl"
    path.write_bytes(b"old\n")

    def fail(*_, **__):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="No space left"):
        add_to_reading_list(path, item(), "a book")
    assert path.read_bytes() == b"old\n"
