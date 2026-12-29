"""Turn the body of a request into checked content, or say what is wrong with it.

Everything here comes from outside. The errors are read by the person who sent it, on a phone.
"""

import json
import unicodedata
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from home_inbox.items import KINDS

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
    replaced = "".join(
        " " if unicodedata.category(character) in ("Cc", "Cs") else character for character in name
    )
    cleaned = " ".join(replaced.split())
    return cleaned[:MOST_NAME_CHARACTERS].strip()


def read_submission(kind: str, body: bytes, name: str) -> Submission:
    """The checked content of a body of this `kind` (one of KINDS). `name` is the one given in the address, or "".

      text                {"text": "..."}. The content is the text as UTF-8, exactly as it was sent. It must not be
                          empty or only white space
      link                {"url": "...", "name": "..."}. The content is the URL as UTF-8, without white space around
                          it. It must be a web link, see below. `name` in the body may be absent; when it is there and
                          not blank after `clean_name`, it replaces the `name` from the address
      audio, recording, image, file
                          the bytes themselves, which must not be empty

    A web link starts with "http://" or "https://" in any mix of capitals, has a host, has no white space or control
    character inside, and at most MOST_URL_CHARACTERS characters.

    The name of the Submission is always the `clean_name` of the one that counts.

    Raises SubmissionError when a rule is broken, and for text and link also when the body is not UTF-8 JSON, is not
    an object, or has a field that is absent or not text, or a "text" or "url" that cannot be written as UTF-8 (half
    of a surrogate pair, which JSON allows; in a name it becomes a space, see `clean_name`). Other fields are ignored.
    """
    if kind not in KINDS:
        raise SubmissionError("the kind is unknown")
    if kind == "text":
        text = _required_text(_parse_json_object(body), "text")
        if not text.strip():
            raise SubmissionError("the text is empty")
        return Submission(_as_utf8(text, "text"), _name(None, name))
    if kind == "link":
        record = _parse_json_object(body)
        url = _required_text(record, "url")
        body_name = _required_text(record, "name") if "name" in record else None
        return Submission(_url_bytes(url), _name(body_name, name))
    if not body:
        raise SubmissionError("the body is empty")
    return Submission(body, _name(None, name))


def read_question(body: bytes) -> str:
    """The question from {"question": "..."}, without white space around it.

    Raises SubmissionError when it is empty then or longer than MOST_QUESTION_CHARACTERS, and for a body that is
    wrong in one of the ways listed at `read_submission`.
    """
    question = _required_text(_parse_json_object(body), "question").strip()
    if not question:
        raise SubmissionError("the question is empty")
    if len(question) > MOST_QUESTION_CHARACTERS:
        raise SubmissionError("the question is too long")
    _as_utf8(question, "question")
    return question


def _parse_json_object(body: bytes) -> dict[str, Any]:
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as error:
        raise SubmissionError("the body is not UTF-8 JSON") from error
    try:
        parsed = json.loads(text)
    except RecursionError as error:
        raise SubmissionError("the body is nested too deeply") from error
    except ValueError as error:
        raise SubmissionError("the body is not JSON") from error
    if not isinstance(parsed, dict):
        raise SubmissionError("the body is not a JSON object")
    return parsed


def _required_text(record: dict[str, Any], field: str) -> str:
    value = record.get(field)
    if not isinstance(value, str):
        raise SubmissionError(f"the {field} field is missing or is not text")
    return value


def _as_utf8(text: str, field: str) -> bytes:
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError as error:
        raise SubmissionError(f"the {field} cannot be written as UTF-8") from error


def _url_bytes(url: str) -> bytes:
    stripped = url.strip()
    if not stripped:
        raise SubmissionError("the url is empty")
    if len(stripped) > MOST_URL_CHARACTERS:
        raise SubmissionError("the url is too long")
    if any(character.isspace() or unicodedata.category(character) in ("Cc", "Cs") for character in stripped):
        raise SubmissionError("the url has white space or a control character inside")
    if not stripped.lower().startswith(("http://", "https://")):
        raise SubmissionError("the url is not a web link")
    try:
        host = urlsplit(stripped).hostname
    except ValueError as error:
        raise SubmissionError("the url is not a web link") from error
    if not host:
        raise SubmissionError("the url has no host")
    return _as_utf8(stripped, "url")


def _name(body_name: str | None, address_name: str) -> str:
    if body_name is not None:
        cleaned = clean_name(body_name)
        if cleaned:
            return cleaned
    return clean_name(address_name)
