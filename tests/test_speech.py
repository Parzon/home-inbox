import pytest

from home_inbox.speech import shorten, speakable


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("It is late.", "It is late."),
        ("## Milk\n- *two* litres\n- see https://a.example/x", "Milk. two litres. see a link"),
        ("Read [the page](https://a.example/x) now", "Read the page now"),
        ("a\n\n\nb:\n1. c\n", "a. b: c"),
        ("**snake_case** and `code`", "snake case and code"),
        ("C# costs -5", "C# costs -5"),
        ("कल\nआज।", "कल. आज।"),
        (" \n* \n", ""),
        ("", ""),
    ],
)
def test_text_for_a_voice(text, spoken):
    assert speakable(text) == spoken


def test_a_short_text_stays():
    assert shorten("One. Two.", 9) == "One. Two."


def test_a_long_text_ends_with_a_sentence():
    assert shorten("One. Two! Three four.", 12) == "One. Two!"
    assert shorten("Version 1.5 is out. Yes.", 20) == "Version 1.5 is out."


def test_a_long_sentence_ends_with_a_word():
    assert shorten("one two three", 9) == "one two…"
    assert shorten("one two three", 8) == "one two…"
    assert shorten("one two three", 7) == "one…"


def test_a_long_word_is_cut():
    assert shorten("x" * 50, 10) == "x" * 9 + "…"
