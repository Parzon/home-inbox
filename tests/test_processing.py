import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from home_inbox.config import Rule
from home_inbox.items import Item, PermanentError, TemporaryError
from home_inbox.processing import Places, Processor

RULES = (
    Rule("ideas", word="idea"),
    Rule("reading-list", kind="link"),
    Rule("notes", word="recipe", folder=Path("r")),
)
AT = datetime(2026, 12, 29, 0, 30, tzinfo=UTC)
ID = "20261229-003000-0123456789ab"


def item(kind, **changes):
    return Item(id=ID, kind=kind, received_at=AT, digest="0" * 64, size=1, **changes)


@pytest.fixture
def make(tmp_path):
    """A Processor whose store holds one content, and whose files are all in tmp_path."""

    def build(content, transcribe=None):
        rules = (*RULES[:2], Rule("notes", word="recipe", folder=tmp_path / "recipes"))
        places = Places(tmp_path / "notes", tmp_path / "ideas", tmp_path / "reading.jsonl")
        return Processor(rules, places, {ID: content}.__getitem__, transcribe)

    return build


def test_a_text_becomes_an_idea(make, tmp_path):
    result = make(b"idea: hello").process(item("text"))
    assert result == str(tmp_path / "ideas" / "20261229-003000-2cf24dba.md")
    assert Path(result).read_text().endswith("---\n\nhello")


def test_a_link_goes_to_the_reading_list(make, tmp_path):
    result = make(b"https://a.example/x").process(item("link", name="A page"))
    assert result == str(tmp_path / "reading.jsonl")
    entry = json.loads(Path(result).read_text())
    assert (entry["url"], entry["text"]) == ("https://a.example/x", "A page")


def test_a_note_goes_to_the_folder_of_its_rule(make, tmp_path):
    assert make(b"hello").process(item("text")) == str(tmp_path / "notes" / "2026-12" / f"{ID}.md")
    result = make(b"Recipe: dal").process(item("text"))
    assert result == str(tmp_path / "recipes" / "2026-12" / f"{ID}.md")
    assert Path(result).read_text().endswith("---\n\ndal\n")


@pytest.mark.parametrize("kind", ["image", "file"])
def test_pictures_and_files_are_only_filed(make, tmp_path, kind):
    result = make(b"\xff\x00").process(item(kind, content_type="image/png"))
    assert result == str(tmp_path / "notes" / "2026-12" / f"{ID}.md")
    assert (tmp_path / "notes" / "2026-12" / f"{ID}.png").read_bytes() == b"\xff\x00"


def test_a_voice_note_is_transcribed_and_sorted(make, tmp_path):
    asked = []

    def transcribe(audio, content_type):
        asked.append((audio, content_type))
        return "Idea, a lamp."

    result = make(b"sound", transcribe).process(item("audio", content_type="audio/mp4"))
    assert asked == [(b"sound", "audio/mp4")]
    assert Path(result).parent == tmp_path / "ideas"
    assert Path(result).read_text().endswith("---\n\na lamp.")


def test_without_an_engine_a_voice_note_cannot_be_worked_on(make):
    assert make(b"sound").missing_engine(item("audio"))
    assert make(b"sound", lambda *_: "x").missing_engine(item("audio")) is None
    assert make(b"hello").missing_engine(item("text")) is None
    with pytest.raises(PermanentError):
        make(b"sound").process(item("audio"))


def test_what_will_never_work(make):
    with pytest.raises(PermanentError):
        make(b"\xff").process(item("text"))
    with pytest.raises(PermanentError):
        make(b"sound", lambda *_: " \n").process(item("audio"))
    processor = Processor((), make(b"").places, {}.__getitem__)
    with pytest.raises(PermanentError):
        processor.process(item("file"))


def test_errors_of_the_engine_are_passed_on(make):
    def busy(audio, content_type):
        raise TemporaryError("the GPU is busy")

    with pytest.raises(TemporaryError, match="GPU"):
        make(b"sound", busy).process(item("audio"))


def test_doing_it_twice_changes_nothing(make, tmp_path):
    for content, sent in (
        (b"idea: hello", item("text")),
        (b"https://a.example", item("link")),
        (b"x", item("file")),
    ):
        first = make(content).process(sent)
        before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
        assert make(content).process(sent) == first
        assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == before


def test_a_recording_is_kept_and_not_transcribed(tmp_path):
    """A meeting is not a voice note: no text is made of it, no note, and no rule sends it elsewhere."""

    def never(*_):
        raise AssertionError("a recording was transcribed")

    from home_inbox.config import Rule
    from home_inbox.items import Item
    from home_inbox.processing import Places, Processor

    places = Places(tmp_path / "notes", tmp_path / "ideas", tmp_path / "list", tmp_path / "recordings")
    processor = Processor(
        [Rule("notes", kind="recording", folder=tmp_path / "other")], places, lambda _: b"sound", never
    )
    when = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)
    item = Item("20261229-100000-0123456789ab", "recording", when, "d", 5, content_type="audio/x-m4a")
    for _ in range(2):
        path = tmp_path / "recordings/2026-12/20261229-100000-0123456789ab.m4a"
        assert processor.process(item) == str(path) and path.read_bytes() == b"sound"
    assert processor.missing_engine(item) is None
    assert not (tmp_path / "notes").exists() and not (tmp_path / "other").exists()
