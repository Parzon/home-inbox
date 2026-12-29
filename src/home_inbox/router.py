"""Where a thing belongs: the first rule that fits its kind and its first word."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from home_inbox.config import IDEAS, NOTES, Rule

TYPED_MARKS = ":"
SPOKEN_MARKS = ":,."
"""What may stand after the first word. A transcript has a comma or a full stop where the speaker paused."""

LEAD_INS = frozenset(
    {"a", "an", "another", "got", "had", "have", "i", "i've", "my", "new", "ok", "okay", "one", "so"}
)
"""Words that may come before "idea" when somebody speaks: "Okay, I have an idea"."""


@dataclass(frozen=True)
class Route:
    """Where a thing goes (`to` is one of DESTINATIONS) and the text to file there.

    `folder` is the rule's own folder for notes, None for the usual one.
    """

    to: str
    text: str
    folder: Path | None = None


def split_first_word(text: str, marks: str) -> tuple[str, str] | None:
    """The first word of `text` and what follows its mark, or None when `text` does not begin like "word: more".

    After any white space at the beginning comes the word: one or more characters that are neither white space nor
    one of `marks`. Then any white space, one character of `marks`, and the rest, which is returned without white
    space around it. None when there is no mark right there, or nothing but white space after it.

        split_first_word("Idea : a lamp ", ":")   gives ("Idea", "a lamp")
        split_first_word("two words: x", ":")     gives None
        split_first_word("Idea, a lamp.", ":,.")  gives ("Idea", "a lamp.")
    """
    start = 0
    while start < len(text) and text[start].isspace():
        start += 1
    end = start
    while end < len(text) and not text[end].isspace() and text[end] not in marks:
        end += 1
    if end == start:
        return None
    position = end
    while position < len(text) and text[position].isspace():
        position += 1
    if position >= len(text) or text[position] not in marks:
        return None
    rest = text[position + 1 :].strip()
    if not rest:
        return None
    return text[start:end], rest


def speaks_of(text: str, word: str) -> bool:
    """Whether a transcript begins with `word`, with or without a pause after it, and after nothing but LEAD_INS.

    False when nothing follows the word.
    """
    words = text.split()
    for place, spoken in enumerate(words):
        bare = spoken.strip(".,:;!?-<>\"'").casefold()
        if bare == word.casefold():
            return place + 1 < len(words)
        if bare not in LEAD_INS:
            return False
    return False


def find_route(rules: Sequence[Rule], kind: str, text: str) -> Route:
    """The route of a thing of this `kind` whose text is `text`: what was typed, the address of a link, the transcript
    of a voice note, "" for an image or a file.

    The first rule that fits decides. A rule fits when its `kind` is None or this kind, and its `word` is None or
    equal to the first word of the text, both casefolded. The first word is that of `split_first_word`, with
    SPOKEN_MARKS for the kind "audio" and TYPED_MARKS for all others.

    A voice note that leads to IDEAS needs no mark, see `speaks_of`: half of the transcripts have none, and a note in the
    idea box costs nothing while a lost idea does. Its text is then kept whole.

    When the rule has a word, the Route's text is what follows the mark; otherwise it is `text` unchanged. Without a
    fitting rule the route is NOTES, with `text` unchanged and no folder.
    """
    marks = SPOKEN_MARKS if kind == "audio" else TYPED_MARKS
    parts = split_first_word(text, marks)
    for rule in rules:
        if rule.kind is not None and rule.kind != kind:
            continue
        if rule.word is None:
            return Route(rule.to, text, rule.folder)
        if parts is not None and rule.word.casefold() == parts[0].casefold():
            return Route(rule.to, parts[1], rule.folder)
        if kind == "audio" and rule.to == IDEAS and speaks_of(text, rule.word):
            return Route(rule.to, text.strip(), rule.folder)
    return Route(NOTES, text)
