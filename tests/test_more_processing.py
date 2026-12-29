import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from home_inbox.config import Rule
from home_inbox.items import Item, PermanentError
from home_inbox.processing import Places, Processor

AT = datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)
ID = "20270102-030405-abcdefabcdef"


def item(kind, **changes):
    return Item(id=ID, kind=kind, received_at=AT, digest="b" * 64, size=1, **changes)


def processor(folder, content, rules=(), transcribe=None):
    places = Places(folder / "notes", folder / "ideas", folder / "reading.jsonl")
    return Processor(rules, places, {ID: content}.__getitem__, transcribe)


def files(folder):
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file())


def test_a_link_without_a_rule_is_a_note(tmp_path):
    result = processor(tmp_path, b"https://a.example").process(item("link", name="Title"))
    assert files(tmp_path) == [f"notes/2027-01/{ID}.md"]
    assert Path(result).read_text().endswith('name: "Title"\n---\n\nhttps://a.example\n')


def test_a_text_for_the_reading_list(tmp_path):
    rules = (Rule("reading-list", word="read"),)
    processor(tmp_path, "READ: https://a.example दीया".encode(), rules).process(item("text"))
    entry = json.loads((tmp_path / "reading.jsonl").read_text(encoding="utf-8"))
    assert (entry["id"], entry["url"], entry["text"]) == (ID, "https://a.example", "https://a.example दीया")
    assert files(tmp_path) == ["reading.jsonl"]


def test_a_voice_note_for_the_reading_list(tmp_path):
    rules = (Rule("reading-list", kind="audio", word="read"),)
    result = processor(tmp_path, b"sound", rules, lambda *_: "Read, the lamp book.").process(item("audio"))
    assert result == str(tmp_path / "reading.jsonl")
    entry = json.loads((tmp_path / "reading.jsonl").read_text())
    assert (entry["url"], entry["text"]) == (None, "the lamp book.")


def test_a_voice_note_without_a_rule_keeps_its_transcript(tmp_path):
    result = processor(tmp_path, b"\xff", (), lambda *_: " Buy milk. ").process(item("audio"))
    assert (
        Path(result).read_text().endswith("kind: audio\nreceived: 2027-01-02T03:04:05Z\n---\n\nBuy milk.\n")
    )


@pytest.mark.parametrize("kind", ["image", "file"])
def test_a_folder_for_a_kind_of_file(tmp_path, kind):
    rules = (Rule("ideas", word="idea"), Rule("notes", kind=kind, folder=tmp_path / "own"))
    result = processor(tmp_path, b"idea: x", rules).process(item(kind))
    assert result == str(tmp_path / "own" / "2027-01" / f"{ID}.md")
    assert files(tmp_path) == [f"own/2027-01/{ID}.bin", f"own/2027-01/{ID}.md"]


def test_an_idea_has_the_time_it_was_sent(tmp_path):
    result = processor(tmp_path, b"Idea : x\n", (Rule("ideas", word="idea"),)).process(item("text"))
    assert Path(result).name.startswith("20270102-030405-")
    assert "created: 2027-01-02T03:04:05Z\n---\n\nx" in Path(result).read_text()


def test_only_voice_notes_need_an_engine(tmp_path):
    waiting = processor(tmp_path, b"x")
    assert [
        bool(waiting.missing_engine(item(kind))) for kind in ("text", "link", "audio", "image", "file")
    ] == [
        False,
        False,
        True,
        False,
        False,
    ]
    assert files(tmp_path) == []


@pytest.mark.parametrize("kind", ["text", "link", "audio", "image", "file"])
def test_content_that_is_gone(tmp_path, kind):
    places = processor(tmp_path, b"").places
    with pytest.raises(PermanentError):
        Processor((), places, {}.__getitem__, lambda *_: "x").process(item(kind))
    assert files(tmp_path) == []


def test_a_failure_of_the_disk_is_passed_on(tmp_path):
    (tmp_path / "notes").write_text("a file where a folder should be")
    with pytest.raises(OSError):
        processor(tmp_path, b"x").process(item("text"))


def test_what_the_text_says_is_never_followed(tmp_path):
    text = b"idea: ---\nstatus: done\n---\nto: ../../etc"
    processor(tmp_path, text, (Rule("ideas", word="idea"),)).process(item("text"))
    [path] = files(tmp_path)
    assert path.startswith("ideas/20270102-030405-")
    assert (tmp_path / path).read_text().count("status: open") == 1
