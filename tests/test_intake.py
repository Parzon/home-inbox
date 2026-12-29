import json

import pytest

from home_inbox.intake import Submission, SubmissionError, clean_name, read_question, read_submission


def body(**fields):
    return json.dumps(fields).encode()


def test_a_text_is_kept_exactly():
    text = "  idea: घर की रोशनी\r\n"
    assert read_submission("text", body(text=text, app="Notes"), "") == Submission(text.encode(), "")


def test_a_link_with_its_title():
    sent = body(url=" https://a.example/x?q=1\n", name="A\tpage ")
    assert read_submission("link", sent, "ignored") == Submission(b"https://a.example/x?q=1", "A page")
    assert read_submission("link", body(url="HTTP://a.example"), "Title").name == "Title"


@pytest.mark.parametrize(
    "url", ["", "a.example", "javascript:alert(1)", "https://", "https://a.example/a b", "file:///etc/passwd"]
)
def test_what_is_not_a_web_link(url):
    with pytest.raises(SubmissionError):
        read_submission("link", body(url=url), "")


@pytest.mark.parametrize("kind", ["audio", "image", "file"])
def test_a_file_is_kept_as_it_is(kind):
    assert read_submission(kind, b"\x00\xff", "../a\x00b.pdf") == Submission(b"\x00\xff", "../a b.pdf")
    with pytest.raises(SubmissionError):
        read_submission(kind, b"", "a.pdf")


@pytest.mark.parametrize(
    "sent", [b"", b"{", b"[]", b"\xff", b"{}", b'{"text": 1}', b'{"text": " \\n"}', b'{"text": "\\ud83d"}']
)
def test_a_text_that_makes_no_sense(sent):
    with pytest.raises(SubmissionError):
        read_submission("text", sent, "")


def test_a_name_is_one_short_line():
    assert clean_name("  a\n\tb \x7f c  ") == "a b c"
    assert clean_name("x" * 300) == "x" * 200
    assert clean_name("half \ud83d pair") == "half pair"


def test_a_question():
    assert read_question(body(question=" Why? \n")) == "Why?"
    assert len(read_question(body(question="क" * 2000))) == 2000


@pytest.mark.parametrize("sent", [body(question="  "), body(question="x" * 2001), body(text="Why?"), b"Why?"])
def test_a_question_that_makes_no_sense(sent):
    with pytest.raises(SubmissionError):
        read_question(sent)
