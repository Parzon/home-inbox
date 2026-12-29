import pytest

from home_inbox.speech import shorten, speakable


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("[a](http://x.example) and [b c](/local) and [d]", "a and b c and [d]"),
        ("see http://a.example, now", "see a link now"),
        ("HTTPS://A.EXAMPLE/x_y*z", "a link"),
        ("[site](https://a.example/x_(y))", "[site](a link"),
        ("> quoted\n>not quoted", "quoted. >not quoted"),
        ("12. twelve\n3) three\n4.5 litres", "twelve. three. 4.5 litres"),
        ("- - x", "- x"),
        ("### \n#tag", "#tag"),
        ("• milk,\r\n• eggs;\r\n• tea?", "milk, eggs; tea?"),
        ("**Bold**\n_soft_", "Bold. soft"),
        ("a b\x0cc", "a. b. c"),
        ("one  \t two\n   \n*\n`", "one two"),
        ("ठीक है\nहाँ!", "ठीक है. हाँ!"),
        ("done…\nnext", "done…. next"),
    ],
)
def test_text_for_a_voice(text, spoken):
    assert speakable(text) == spoken


@pytest.mark.parametrize(
    ("text", "most", "short"),
    [
        ("Yes. No.", 8, "Yes. No."),
        ("Yes. No!", 7, "Yes."),
        ("Yes. No!", 4, "Yes."),
        ("Yes. No!", 3, "Ye…"),
        ("यह है। वह भी है।", 8, "यह है।"),
        ("One? Two. Three. Four", 16, "One? Two. Three."),
        ("One? Two. Three. Four", 15, "One? Two."),
        ("v1.2.3 is out now", 9, "v1.2.3…"),
        ("ab cd", 2, "a…"),
        ("ab cd", 3, "ab…"),
        ("", 5, ""),
        ("Wait...what is it", 12, "Wait...what…"),
    ],
)
def test_shortening(text, most, short):
    assert shorten(text, most) == short
    assert len(short) <= most
