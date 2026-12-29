from pathlib import Path

import pytest

from home_inbox.config import Rule
from home_inbox.router import Route, find_route, split_first_word

RULES = (
    Rule("ideas", word="idea"),
    Rule("reading-list", word="read"),
    Rule("notes", kind="audio", word="recipe", folder=Path("/r")),
    Rule("reading-list", kind="link"),
)


@pytest.mark.parametrize(
    ("text", "marks", "parts"),
    [
        ("Idea : a lamp ", ":", ("Idea", "a lamp")),
        ("\n idea:a\nlamp", ":", ("idea", "a\nlamp")),
        ("Idea, a lamp.", ":,.", ("Idea", "a lamp.")),
        ("कल्पना: दीपक", ":", ("कल्पना", "दीपक")),
        ("two words: x", ":", None),
        ("Idea, a lamp.", ":", None),
        ("idea:  ", ":", None),
        (": x", ":", None),
        ("", ":", None),
    ],
)
def test_the_first_word(text, marks, parts):
    assert split_first_word(text, marks) == parts


def test_a_word_decides_and_is_removed():
    assert find_route(RULES, "text", "IDEA: a lamp") == Route("ideas", "a lamp")
    assert find_route(RULES, "text", "read: https://a.example") == Route("reading-list", "https://a.example")


def test_a_kind_decides_and_the_text_stays():
    assert find_route(RULES, "link", "https://a.example") == Route("reading-list", "https://a.example")


def test_a_spoken_word_needs_only_a_pause():
    assert find_route(RULES, "audio", "Idea. A lamp.") == Route("ideas", "A lamp.")
    assert find_route(RULES, "text", "Idea. A lamp.") == Route("notes", "Idea. A lamp.")


def test_kind_and_word_together():
    assert find_route(RULES, "audio", "Recipe: dal") == Route("notes", "dal", Path("/r"))
    assert find_route(RULES, "text", "Recipe: dal") == Route("notes", "Recipe: dal")


def test_everything_else_is_a_note():
    assert find_route(RULES, "text", " Ideas are cheap: yes ") == Route("notes", " Ideas are cheap: yes ")
    assert find_route(RULES, "image", "") == Route("notes", "")
    assert find_route((), "link", "https://a.example") == Route("notes", "https://a.example")


def test_the_first_rule_that_fits_wins():
    rules = (Rule("notes", kind="text", folder=Path("/all")), Rule("ideas", word="idea"))
    assert find_route(rules, "text", "idea: x") == Route("notes", "idea: x", Path("/all"))


@pytest.mark.parametrize(
    "said",
    [
        "IDEA A lamp that shows when the bread is ready.",
        "Idea a kettle that whistles a song.",
        "Idea <unk> Paint the garden shed green.",
        "Okay, I have an idea. A lamp.",
        "New idea a lamp",
    ],
)
def test_a_spoken_idea_is_never_lost(said):
    rules = [Rule("ideas", word="idea"), Rule("reading-list", word="read")]
    assert find_route(rules, "audio", said) == Route("ideas", said)
    assert find_route(rules, "text", said).to == "notes"


def test_other_spoken_words_still_need_a_pause():
    rules = [Rule("ideas", word="idea"), Rule("reading-list", word="read")]
    for said in ("Read the meter tomorrow", "The idea of the film was good", "Ideas are cheap", "", "Okay"):
        assert find_route(rules, "audio", said).to == "notes"
