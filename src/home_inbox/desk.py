"""Wait for an answer until a deadline, let it finish in the background, and keep it for later.

A phone gives up on a request after a while, and the model may need longer. So the question gets an id at once, and the
answer is kept under it.
"""

import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

THINKING = "thinking"
READY = "ready"
FAILED = "failed"
THINKING_TEXT = "I am still thinking. Ask me again in a moment."
FAILED_TEXT = "I cannot reach the model right now. Please ask again later."
INTERRUPTED_TEXT = "The server restarted before I had an answer. Please ask again."
MOST_AT_ONCE = 2
"""The model server has three places. One stays free for the owner's other work."""

log = logging.getLogger(__name__)


class BusyError(Exception):
    """MOST_AT_ONCE questions are already being answered."""


@dataclass(frozen=True)
class Reply:
    """What the phone gets. `state` is THINKING, READY or FAILED, and `text` can be read aloud in each of them."""

    id: str
    state: str
    text: str


class AnswerDesk:
    """Questions in progress and answers that are kept. May be used by several threads at once.

    Each question has one file, FOLDER/ID.json, written with `write_atomically`:
        {"id": "...", "state": "ready", "text": "...", "asked_at": "2026-12-29T00:30:00Z"}
    The question itself is not in it.
    """

    def __init__(
        self,
        folder: Path,
        answer: Callable[[str], str],
        *,
        now: Callable[[], datetime],
        random_hex: Callable[[int], str] = secrets.token_hex,
    ) -> None:
        """`answer(question)` returns the answer or raises SourceError; it may take minutes. `now` returns the present
        time in UTC. `random_hex(n)` returns 2 * n hexadecimal digits in lower case. Nothing is read or written yet.
        """
        raise NotImplementedError

    def ask(self, question: str, wait_seconds: float) -> Reply:
        """Start answering, wait at most `wait_seconds`, and return the reply in the state it has then.

        The id is the UTC time, "-" and `random_hex(6)`: "20261229-003000-a1b2c3d4e5f6". The file is written with the
        state "thinking" and THINKING_TEXT before `answer` is called, so a restart cannot lose track of a question. If
        that fails, the OSError is passed on and `answer` is not called.

        `answer` runs in a thread of its own that does not keep the program alive and goes on after the wait. When it
        returns, the state is "ready" with its text. When it raises SourceError the state is "failed" with FAILED_TEXT;
        so it is for any other Exception. The error is logged, its text is not in the reply. The result is written to
        the file; when that fails, the error is logged and `ask`, if it is still waiting, returns the result all the
        same.

        Raises BusyError, without writing or calling anything, when MOST_AT_ONCE questions of this desk have not ended
        yet. A question ends when its `answer` has returned or raised and its file is written.
        """
        raise NotImplementedError

    def find(self, reply_id: str) -> Reply | None:
        """The reply with this id in its present state. None when there is none, when its file is damaged, and for
        anything that does not match ITEM_ID, such as "../x".

        A question that is "thinking" in its file and not in progress at this desk was cut off by a restart: it is
        returned as "failed" with INTERRUPTED_TEXT, and its file stays as it is. An OSError other than a missing file
        is passed on.
        """
        raise NotImplementedError
