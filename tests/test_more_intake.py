import json

import pytest

from home_inbox.intake import SubmissionError, clean_name, read_question, read_submission


def body(**fields):
    return json.dumps(fields).encode()


def refused(kind, sent):
    with pytest.raises(SubmissionError) as caught:
        read_submission(kind, sent, "")
    assert str(caught.value)
    return str(caught.value)


@pytest.mark.parametrize("text", ["x", "\u2028x\x0c", "---\n# Title\n", "💡" * 1000, "\ufeffx"])
def test_texts_that_are_easy_to_damage(text):
    assert (
        read_submission("text", json.dumps({"text": text}, ensure_ascii=False).encode(), "").content
        == text.encode()
    )


def test_the_name_of_a_text_comes_from_the_address():
    submission = read_submission("text", body(text="x", name="in the body"), " in\nthe address ")
    assert submission.name == "in the address"


@pytest.mark.parametrize(
    "url",
    [
        "https://a.example:8443/x#y",
        "http://127.0.0.1/",
        "https://दीया.example/घर",
        "https://user@a.example/",
        "HTTPS://A.Example",
        "https://a.example/" + "x" * (4096 - 18),
    ],
)
def test_web_links_are_kept_as_they_are(url):
    assert read_submission("link", body(url=url), "").content == url.encode()


@pytest.mark.parametrize(
    "url",
    [
        "https://a.example/" + "x" * (4096 - 17),
        "https://a.example/\u2028x",
        "https://a.example/\x00",
        "https:/a.example",
        "https:a.example",
        "https:///path",
        "https://[half",
        "ftp://a.example",
        "data:text/html,x",
        " ",
        "https://a.example/\ud800",
        "see https://a.example",
    ],
)
def test_other_links_are_refused(url):
    refused("link", body(url=url))


def test_a_link_whose_name_is_wrong_or_blank():
    refused("link", body(url="https://a.example", name=5))
    assert read_submission("link", body(url="https://a.example", name=" \n"), "a").name == "a"
    assert read_submission("link", body(url="https://a.example", name="\ud800"), "b").name == "b"


def test_errors_do_not_repeat_what_was_sent():
    assert "secret" not in refused("link", body(url="secret"))
    assert "secret" not in refused("text", b'{"text": "secret')


def test_json_that_is_not_an_object_or_too_deep():
    for sent in (
        b"null",
        b'"text"',
        b"[" * 200_000,
        '{"text": "é"}'.encode("latin-1"),
        b'{"text": null}',
        b'{"text": ["x"]}',
    ):
        refused("text", sent)


@pytest.mark.parametrize(
    ("name", "clean"),
    [
        ("a\u00a0b", "a b"),
        ("a\x85b\u2029c", "a b c"),
        ("👩\u200d🚀.png", "👩\u200d🚀.png"),
        ("क्\u200dष", "क्\u200dष"),
        ("x" * 199 + " y", "x" * 199),
        ("x" * 200 + "y", "x" * 200),
        (" " * 500 + "x", "x"),
        ("\x1b[31mred", "[31mred"),
        ("", ""),
    ],
)
def test_names(name, clean):
    assert clean_name(name) == clean
    assert clean_name(clean) == clean


def test_a_file_may_hold_anything_but_nothing():
    assert read_submission("file", b" ", "").content == b" "
    assert read_submission("image", b"{}", "a/b").name == "a/b"
    refused("audio", b"")


def test_questions():
    assert read_question(body(question="  " + "x" * 2000 + "\n")) == "x" * 2000
    assert read_question(body(question="one\ntwo", other=1)) == "one\ntwo"
    for sent in (body(question=None), body(question="\ud800?"), b"[]", b"\xff", body()):
        with pytest.raises(SubmissionError):
            read_question(sent)
