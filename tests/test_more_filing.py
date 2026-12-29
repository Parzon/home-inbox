import json
import os
from datetime import UTC, datetime, timedelta, timezone

import pytest

from home_inbox.filing import add_to_reading_list, ending_for, file_attachment, file_note, first_link
from home_inbox.items import Item

ID = "20261231-213405-abcdefabcdef"
AT = datetime(2026, 12, 31, 21, 34, 5, tzinfo=UTC)


def item(kind="audio", **changes):
    return Item(**{"id": ID, "kind": kind, "received_at": AT, "digest": "a" * 64, "size": 9, **changes})


def test_the_month_is_that_of_utc(tmp_path):
    india = AT.astimezone(timezone(timedelta(hours=5, minutes=30)))
    path = file_note(tmp_path, item(received_at=india), "x")
    assert path == tmp_path / "2026-12" / f"{ID}.md"
    assert "received: 2026-12-31T21:34:05Z\n" in path.read_text()


@pytest.mark.parametrize(
    ("text", "end"),
    [("", "---\n"), (" \n ", "---\n"), ("a\n\nb", "---\n\na\n\nb\n"), ("---", "---\n\n---\n")],
)
def test_the_end_of_a_note(tmp_path, text, end):
    content = file_note(tmp_path, item(), text).read_text()
    assert content == f"---\nid: {ID}\nkind: audio\nreceived: 2026-12-31T21:34:05Z\n{end}"


def test_a_name_cannot_break_the_header(tmp_path):
    path = file_note(tmp_path, item(name='a"\n---\nstatus: x'), "text")
    assert 'name: "a\\"\\n---\\nstatus: x"\n---\n\ntext\n' in path.read_text()


def test_names_never_become_paths(tmp_path):
    sent = item("file", name="../../../tmp/evil.pdf", content_type="../x")
    file_attachment(tmp_path / "notes", sent, b"x")
    found = sorted(str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*") if path.is_file())
    assert found == [f"notes/2026-12/{ID}.md", f"notes/2026-12/{ID}.pdf"]


def test_an_attachment_cut_before_its_note_is_finished_later(tmp_path):
    sent = item("image", content_type="image/png")
    folder = tmp_path / "2026-12"
    folder.mkdir()
    (folder / f"{ID}.png").write_bytes(b"content")
    path = file_attachment(tmp_path, sent, b"content")
    assert path.read_text().endswith(f"file: {ID}.png\n---\n")


def test_the_note_of_an_attachment_comes_last(tmp_path, monkeypatch):
    real = os.fsync
    calls = []

    def fail_later(descriptor):
        calls.append(1)
        if len(calls) > 1:
            raise OSError(28, "No space left on device")
        real(descriptor)

    monkeypatch.setattr(os, "fsync", fail_later)
    with pytest.raises(OSError, match="No space left"):
        file_attachment(tmp_path, item("file", name="a.csv"), b"1,2")
    assert not (tmp_path / "2026-12" / f"{ID}.md").exists()


@pytest.mark.parametrize(
    ("content_type", "name", "ending"),
    [
        ("application/pdf ;charset=x", "a.txt", ".pdf"),
        ("application/x-sh", "a.sh", ".bin"),
        ("text/html", "page.html", ".bin"),
        ("", ".pdf", ".pdf"),
        ("", "pdf", ".bin"),
        ("", "a.pdf ", ".bin"),
        ("", "a.JPEG", ".jpeg"),
        ("video/mp4", "clip.MP4", ".mp4"),
    ],
)
def test_endings(content_type, name, ending):
    assert ending_for(item("file", content_type=content_type, name=name)) == ending


@pytest.mark.parametrize(
    ("text", "link"),
    [
        ("https://", None),
        ("https://...", None),
        ("https://). then https://b.example/?q=1&r=(2)...", "https://b.example/?q=1&r=(2)"),
        ("<https://a.example>", "https://a.example"),
        ("'https://a.example/x)'", "https://a.example/x"),
        ("at http://a.example/\nhttps://b.example", "http://a.example/"),
        ("https://a.example/घर।", "https://a.example/घर।"),
        ("ftp://a.example www.a.example", None),
        ("", None),
    ],
)
def test_links(text, link):
    assert first_link(text) == link


def test_a_reading_list_that_was_cut_or_edited(tmp_path):
    path = tmp_path / "list.jsonl"
    old = b'\r\n[1]\n"' + ID.encode() + b'"\n{"text": "' + ID.encode() + b'"}\n{"id": "half'
    path.write_bytes(old)
    add_to_reading_list(path, item(), "book")
    content = path.read_bytes()
    assert content.startswith(old + b"\n{")
    assert content.endswith(b"}\n")
    add_to_reading_list(path, item(), "book")
    assert path.read_bytes() == content


def test_an_id_that_is_there_in_another_form(tmp_path):
    path = tmp_path / "list.jsonl"
    path.write_text(f'{{"read":true,"id":"{ID}"}}')
    add_to_reading_list(path, item(), "book")
    assert path.read_text() == f'{{"read":true,"id":"{ID}"}}'


def test_line_breaks_stay_inside_one_line(tmp_path):
    path = tmp_path / "list.jsonl"
    add_to_reading_list(path, item(), "one\ntwo\u2028दीया")
    content = path.read_bytes()
    assert content.count(b"\n") == 1
    assert "दीया".encode() in content
    assert json.loads(content) == {
        "id": ID,
        "added": "2026-12-31T21:34:05Z",
        "url": None,
        "text": "one\ntwo\u2028दीया",
    }


def test_the_line_of_a_link(tmp_path):
    path = tmp_path / "list.jsonl"
    add_to_reading_list(path, item("link"), "https://a.example/x).")
    assert json.loads(path.read_bytes())["url"] == "https://a.example/x)."
    assert json.loads(path.read_bytes())["text"] == ""
