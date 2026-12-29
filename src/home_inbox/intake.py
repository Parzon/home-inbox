"""Turn the body of a request into checked content, or say what is wrong with it.

Everything here comes from outside. The errors are read by the person who sent it, on a phone.
"""

from dataclasses import dataclass

MOST_NAME_CHARACTERS = 200
MOST_URL_CHARACTERS = 4096
MOST_QUESTION_CHARACTERS = 2000


class SubmissionError(ValueError):
    """What was sent cannot be used. str() says why, without repeating it."""


@dataclass(frozen=True)
class Submission:
    """Checked content, as it will be stored, and the cleaned name ("" when there is none)."""

    content: bytes
    name: str


def clean_name(name: str) -> str:
    """`name` as one line that is safe to show: file names and page titles come from anywhere.

    Every control character and every half of a surrogate pair (Unicode categories Cc and Cs) becomes a space, each run
    of white space becomes one space, and the result is cut to MOST_NAME_CHARACTERS characters. No white space at
    either end, also after the cut. Everything else stays, slashes and dots too: a name is never used as a path.
    """
    raise NotImplementedError


def read_submission(kind: str, body: bytes, name: str) -> Submission:
    """The checked content of a body of this `kind` (one of KINDS). `name` is the one given in the address, or "".

      text                {"text": "..."}. The content is the text as UTF-8, exactly as it was sent. It must not be
                          empty or only white space
      link                {"url": "...", "name": "..."}. The content is the URL as UTF-8, without white space around
                          it. It must be a web link, see below. `name` in the body may be absent; when it is there and
                          not blank after `clean_name`, it replaces the `name` from the address
      audio, image, file  the bytes themselves, which must not be empty

    A web link starts with "http://" or "https://" in any mix of capitals, has a host, has no white space or control
    character inside, and at most MOST_URL_CHARACTERS characters.

    The name of the Submission is always the `clean_name` of the one that counts.

    Raises SubmissionError when a rule is broken, and for text and link also when the body is not UTF-8 JSON, is not
    an object, or has a field that is absent or not text, or a "text" or "url" that cannot be written as UTF-8 (half
    of a surrogate pair, which JSON allows; in a name it becomes a space, see `clean_name`). Other fields are ignored.
    """
    raise NotImplementedError


def read_question(body: bytes) -> str:
    """The question from {"question": "..."}, without white space around it.

    Raises SubmissionError when it is empty then or longer than MOST_QUESTION_CHARACTERS, and for a body that is
    wrong in one of the ways listed at `read_submission`.
    """
    raise NotImplementedError
