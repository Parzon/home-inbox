from pathlib import Path

import pytest

from home_inbox.config import Rule
from home_inbox.router import Route, find_route, split_first_word


@pytest.mark.parametrize(
    ("text", "marks", "parts"),
    [
        ("a:b:c", ":", ("a", "b:c")),
        ("\t\u00a0Read\n:\n x\n\ny \n", ":", ("Read", "x\n\ny")),
        ("Note... more", ":,.", ("Note", ".. more")),
        ("a,b", ":", None),
        ("a,b: c", ":", ("a,b", "c")),
        ("https://a.example", ":", ("https", "//a.example")),
        ("word", ":", None),
        ("word ", ":,.", None),
        (",x", ":,.", None),
        ("x::", ":", ("x", ":")),
        ("x: \u2003", ":", None),
        ("💡: दीया", ":", ("💡", "दीया")),
    ],
)
def test_first_words(text, marks, parts):
    assert split_first_word(text, marks) == parts


def test_words_are_compared_casefolded():
    rules = (Rule("ideas", word="strasse"), Rule("reading-list", word="कल्पना"))
    assert find_route(rules, "text", "STRAßE: x") == Route("ideas", "x")
    assert find_route(rules, "link", "कल्पना : x") == Route("reading-list", "x")


def test_a_word_must_be_the_whole_word():
    rules = (Rule("ideas", word="idea"),)
    for text in ("ideas: x", "my idea: x", "idea x", "idea; x", "idea"):
        assert find_route(rules, "text", text) == Route("notes", text)


def test_a_word_without_anything_after_it_is_a_note():
    rules = (Rule("ideas", word="idea"),)
    assert find_route(rules, "text", "idea: \n") == Route("notes", "idea: \n")
    assert find_route(rules, "audio", "Idea.") == Route("notes", "Idea.")


def test_marks_depend_on_the_kind():
    rules = (Rule("ideas", word="idea"),)
    assert find_route(rules, "audio", " idea , a lamp") == Route("ideas", "a lamp")
    assert find_route(rules, "audio", "idea: a lamp") == Route("ideas", "a lamp")
    assert find_route(rules, "text", "idea, a lamp") == Route("notes", "idea, a lamp")


def test_a_rule_with_both_needs_both():
    rules = (Rule("ideas", kind="text", word="idea"), Rule("notes", kind="audio", folder=Path("/voice")))
    assert find_route(rules, "audio", "Idea, x") == Route("notes", "Idea, x", Path("/voice"))
    assert find_route(rules, "text", "x") == Route("notes", "x")
    assert find_route(rules, "file", "") == Route("notes", "")


def test_a_kind_rule_keeps_the_first_word_in_the_text():
    rules = (Rule("reading-list", kind="text"), Rule("ideas", word="idea"))
    assert find_route(rules, "text", " idea: x ") == Route("reading-list", " idea: x ")


def test_pictures_can_have_a_folder():
    rules = [Rule("notes", kind="image", folder=Path("/pictures"))]
    assert find_route(rules, "image", "") == Route("notes", "", Path("/pictures"))
