from datetime import UTC, datetime, timedelta, timezone

import pytest

from home_inbox.ideas import count_open_ideas, is_open_idea, save_idea

AT = datetime(2026, 12, 29, 0, 30, tzinfo=UTC)
OPEN = b"---\nid: a\nstatus: open\ncreated: 2026-12-29T00:30:00Z\n---\n\nhello"


def test_an_idea_is_written_as_flight_deck_writes_it(tmp_path):
    path = save_idea(tmp_path / "ideas", "hello", AT)
    assert path == tmp_path / "ideas" / "20261229-003000-2cf24dba.md"
    assert path.read_bytes() == (
        b"---\nid: 20261229-003000-2cf24dba\nstatus: open\ncreated: 2026-12-29T00:30:00Z\n---\n\nhello"
    )


def test_times_are_utc_and_the_text_is_not_changed(tmp_path):
    india = timezone(timedelta(hours=5, minutes=30))
    path = save_idea(tmp_path, "घर\r\n---\n", datetime(2026, 12, 29, 6, 0, tzinfo=india))
    assert path.name.startswith("20261229-003000-")
    assert path.read_bytes().endswith("\n---\n\nघर\r\n---\n".encode())


def test_saving_again_keeps_what_the_owner_changed(tmp_path):
    path = save_idea(tmp_path, "hello", AT)
    path.write_bytes(OPEN.replace(b"open", b"taken"))
    assert save_idea(tmp_path, "hello", AT) == path
    assert path.read_bytes() == OPEN.replace(b"open", b"taken")
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize(
    "content",
    [
        OPEN,
        OPEN.replace(b"\n", b"\r\n"),
        OPEN.replace(b"status: open\n", b""),
        OPEN.replace(b"open", b"opne"),
        OPEN.replace(b"id: a", b" id :a\nby: x\nno colon"),
    ],
)
def test_what_is_an_open_idea(content):
    assert is_open_idea(content)


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"# Ideas\n",
        b"\xff\xfe",
        OPEN.replace(b"open", b"Taken"),
        OPEN.replace(b"id: a", b"id:"),
        OPEN.replace(b"T00:30:00Z", b""),
        OPEN[: OPEN.rindex(b"---")],
    ],
)
def test_what_is_not(content):
    assert not is_open_idea(content)


def test_counting(tmp_path):
    assert count_open_ideas(tmp_path / "none") == 0
    save_idea(tmp_path, "one", AT)
    save_idea(tmp_path, "two", AT)
    (tmp_path / "README.md").write_text("# Ideas\n")
    (tmp_path / "copy.txt").write_bytes(OPEN)
    (tmp_path / "taken.md").write_bytes(OPEN.replace(b"open", b"taken"))
    assert count_open_ideas(tmp_path) == 2
