import hashlib
import os
from datetime import UTC, datetime, timedelta, timezone

import pytest

from home_inbox.ideas import count_open_ideas, is_open_idea, save_idea
from home_inbox.items import SourceError

AT = datetime(2027, 1, 1, 3, 4, 5, 999999, tzinfo=timezone(timedelta(hours=5, minutes=30)))


def idea(header, text="t"):
    return f"---\n{header}\n---\n\n{text}".encode()


@pytest.mark.parametrize(
    "text", ["x\n", "\r\nx\r\n\r\n", "---\nid: b\n---", "../../x; $(rm)", "\u2028💡", "x" * 9000]
)
def test_the_text_is_kept_byte_for_byte(tmp_path, text):
    path = save_idea(tmp_path, text, AT)
    idea_id = f"20261231-213405-{hashlib.sha256(text.encode()).hexdigest()[:8]}"
    header = f"---\nid: {idea_id}\nstatus: open\ncreated: 2026-12-31T21:34:05Z\n---\n\n"
    assert path == tmp_path / f"{idea_id}.md"
    assert path.read_bytes() == header.encode() + text.encode()
    assert is_open_idea(path.read_bytes())


def test_the_same_text_at_another_time_is_another_idea(tmp_path):
    save_idea(tmp_path, "x", AT)
    save_idea(tmp_path, "x", AT + timedelta(seconds=1))
    assert count_open_ideas(tmp_path) == 2


def test_an_existing_file_is_left_alone_even_when_it_is_empty(tmp_path):
    path = save_idea(tmp_path, "x", AT)
    path.write_bytes(b"")
    save_idea(tmp_path, "x", AT)
    assert path.read_bytes() == b""


def test_a_failure_leaves_no_file(tmp_path, monkeypatch):
    def fail(*_, **__):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", fail)
        with pytest.raises(OSError, match="No space left"):
            save_idea(tmp_path, "x", AT)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("content", "is_open"),
    [
        (idea("id: a\ncreated: 2026-12-29T06:00:00+05:30\nstatus: OPEN"), True),
        (idea("id: a: b\ncreated:2026-12-29T00:30:00Z\nstatus:"), True),
        (idea("id: a\ncreated: 2026-12-29T00:30:00Z\nstatus: Rejected "), False),
        (idea("id: a\ncreated: 2026-12-29T00:30:00Z\nstatus: DONE"), False),
        (idea("id: a\ncreated: 2026-12-29T00:30:00"), False),
        (idea("id: a\ncreated: yesterday"), False),
        (idea("id: a"), False),
        (idea("created: 2026-12-29T00:30:00Z"), False),
        (idea("id: a\ncreated: 2026-12-29T00:30:00Z", "status: done"), True),
        (b"\n" + idea("id: a\ncreated: 2026-12-29T00:30:00Z"), False),
        (b"---\nid: a\ncreated: 2026-12-29T00:30:00Z\n---", True),
        (idea("id: a\ncreated: 2026-12-29T00:30:00Z") + b"\xff", False),
        (b"---", False),
    ],
)
def test_reading(content, is_open):
    assert is_open_idea(content) is is_open


def test_folders_and_other_files_do_not_count(tmp_path):
    good = idea("id: a\ncreated: 2026-12-29T00:30:00Z")
    (tmp_path / "folder.md").mkdir()
    (tmp_path / "folder.md" / "inner.md").write_bytes(good)
    (tmp_path / "x.md.bak").write_bytes(good)
    (tmp_path / "by-hand.md").write_bytes(good)
    assert count_open_ideas(tmp_path) == 1


def test_a_folder_that_cannot_be_read(tmp_path):
    (tmp_path / "file").write_text("x")
    with pytest.raises(SourceError):
        count_open_ideas(tmp_path / "file")
    locked = tmp_path / "locked"
    save_idea(locked, "x", datetime(2026, 12, 29, tzinfo=UTC)).chmod(0)
    if os.getuid() != 0:
        with pytest.raises(SourceError):
            count_open_ideas(locked)
