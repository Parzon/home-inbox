"""One question to the local language model, one short answer that can be read aloud.

The model gets no tools. The question is the owner's, but it may hold text from anywhere, so the worst it can do is
give a wrong answer.
"""

from typing import Any

from home_inbox.items import SourceError
from home_inbox.outside import Post
from home_inbox.speech import shorten, speakable

MODEL_NAME = "local"
"""Any name will do: the server answers with the model it has loaded."""
MOST_TOKENS = 1500
"""Thinking counts too. At low effort a short answer takes 70 to 150 tokens, 3 to 5 seconds."""

MOST_ANSWER_CHARACTERS = 600
"""About 40 seconds of speech."""

SYSTEM_PROMPT = (
    "You answer questions that were spoken to a phone, and your answer is read aloud. "
    "Answer in one to three short sentences of plain speech, in the language of the question. "
    "No lists, no headings, no links, no code. "
    "You cannot look anything up, see a calendar or control the house. When the question needs that, or you do not "
    "know, say so in one sentence."
)
"""Always the same, because the server keeps the beginning of a prompt that does not change."""


def build_request(question: str) -> dict[str, Any]:
    """The JSON for POST /v1/chat/completions, with exactly these keys:

    "model": MODEL_NAME, "messages": the system message with SYSTEM_PROMPT and then the user message with the question
    unchanged, each {"role": ..., "content": ...}, "max_tokens": MOST_TOKENS, "reasoning_effort": "low",
    "temperature": 0.4 and "stream": False. No tools.
    """
    return {
        "model": MODEL_NAME,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ],
        "max_tokens": MOST_TOKENS,
        "reasoning_effort": "low",
        "temperature": 0.4,
        "stream": False,
    }


def read_answer(reply: object) -> str:
    """The answer in the model server's reply: the text at choices[0].message.content, made `speakable` and then
    shortened to MOST_ANSWER_CHARACTERS with `shorten`.

    The reply also holds "reasoning_content", the model's thinking, which is never returned. Raises SourceError when
    the reply is not built like that or nothing is left to say, for instance because all tokens went into thinking.
    """
    answer = speakable(_content_of(reply))
    if not answer:
        raise SourceError("the model reply has no answer")
    return shorten(answer, MOST_ANSWER_CHARACTERS)


def ask_model(question: str, *, post: Post, url: str, timeout_seconds: float) -> str:
    """Ask once and return `read_answer` of the reply. `url` is the server's address, without a slash at its end; the
    request goes to its "/v1/chat/completions".

    One call of `post` and never a second one: the server makes a request wait when it is busy, and a repeat would
    only wait behind the first. SourceError from `post` is passed on.
    """
    return read_answer(post(f"{url}/v1/chat/completions", build_request(question), timeout_seconds))


def _content_of(reply: object) -> str:
    if not isinstance(reply, dict):
        raise SourceError("the model reply is not an object")
    choices = reply.get("choices")
    if not isinstance(choices, list) or not choices:
        raise SourceError("the model reply has no choices")
    first = choices[0]
    if not isinstance(first, dict):
        raise SourceError("the model reply has no first choice")
    message = first.get("message")
    if not isinstance(message, dict):
        raise SourceError("the model reply has no message")
    content = message.get("content")
    if not isinstance(content, str):
        raise SourceError("the model reply has no answer")
    return content
