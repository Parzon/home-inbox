"""Wait for an answer until a deadline, let it finish in the background, and keep it for later.

A phone gives up on a request after a while, and the model may need longer. So the question gets an id at once, and the
answer is kept under it.
"""

import json
import logging
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from home_inbox.files import write_atomically
from home_inbox.items import ITEM_ID, iso_time, parse_time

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
        self._folder = folder
        self._answer = answer
        self._now = now
        self._random_hex = random_hex
        self._lock = threading.Lock()
        self._active: set[str] = set()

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
        reply_id, asked_at = self._reserve()
        try:
            self._write_record(reply_id, THINKING, THINKING_TEXT, asked_at)
        except OSError:
            with self._lock:
                self._active.discard(reply_id)
            raise
        done = threading.Event()
        holder: list[Reply] = [Reply(reply_id, THINKING, THINKING_TEXT)]
        thread = threading.Thread(
            target=self._answer_in_background,
            args=(reply_id, question, asked_at, done, holder),
            daemon=True,
        )
        thread.start()
        if done.wait(wait_seconds):
            return holder[0]
        return Reply(reply_id, THINKING, THINKING_TEXT)

    def find(self, reply_id: str) -> Reply | None:
        """The reply with this id in its present state. None when there is none, when its file is damaged, and for
        anything that does not match ITEM_ID, such as "../x".

        A question that is "thinking" in its file and not in progress at this desk was cut off by a restart: it is
        returned as "failed" with INTERRUPTED_TEXT, and its file stays as it is. An OSError other than a missing file
        is passed on.
        """
        if not ITEM_ID.fullmatch(reply_id):
            return None
        with self._lock:
            in_progress = reply_id in self._active
        record = self._read_record(reply_id)
        if record is None:
            return None
        if record.state == THINKING and not in_progress:
            return Reply(record.id, FAILED, INTERRUPTED_TEXT)
        return record

    def _reserve(self) -> tuple[str, str]:
        with self._lock:
            if len(self._active) >= MOST_AT_ONCE:
                raise BusyError(f"{MOST_AT_ONCE} questions are already being answered")
            reply_id, asked_at = self._new_id()
            self._active.add(reply_id)
            return reply_id, asked_at

    def _new_id(self) -> tuple[str, str]:
        moment = self._now()
        asked_at = iso_time(moment)
        utc_moment = moment.astimezone(UTC).replace(microsecond=0)
        return f"{utc_moment.strftime('%Y%m%d-%H%M%S')}-{self._random_hex(6)}", asked_at

    def _answer_in_background(
        self,
        reply_id: str,
        question: str,
        asked_at: str,
        done: threading.Event,
        holder: list[Reply],
    ) -> None:
        try:
            text = self._answer(question)
        except Exception:
            log.exception("answer failed")
            reply = Reply(reply_id, FAILED, FAILED_TEXT)
        else:
            reply = Reply(reply_id, READY, text)
        holder[0] = reply
        try:
            self._write_record(reply_id, reply.state, reply.text, asked_at)
        except OSError:
            log.exception("writing the answer failed")
        finally:
            with self._lock:
                self._active.discard(reply_id)
            done.set()

    def _path(self, reply_id: str) -> Path:
        return self._folder / f"{reply_id}.json"

    def _write_record(self, reply_id: str, state: str, text: str, asked_at: str) -> None:
        record = {"id": reply_id, "state": state, "text": text, "asked_at": asked_at}
        write_atomically(self._path(reply_id), (json.dumps(record, indent=2) + "\n").encode("utf-8"))

    def _read_record(self, reply_id: str) -> Reply | None:
        try:
            content = self._path(reply_id).read_bytes()
        except FileNotFoundError:
            return None
        return self._parse_record(content, reply_id)

    def _parse_record(self, content: bytes, reply_id: str) -> Reply | None:
        try:
            record = json.loads(content)
        except (ValueError, RecursionError):
            return None
        if not isinstance(record, dict) or set(record) != {"id", "state", "text", "asked_at"}:
            return None
        id_value = record["id"]
        state_value = record["state"]
        text_value = record["text"]
        asked_at_value = record["asked_at"]
        if (
            not isinstance(id_value, str)
            or not isinstance(state_value, str)
            or not isinstance(text_value, str)
            or not isinstance(asked_at_value, str)
        ):
            return None
        if id_value != reply_id or state_value not in (THINKING, READY, FAILED):
            return None
        try:
            parse_time(asked_at_value)
        except ValueError:
            return None
        return Reply(id_value, state_value, text_value)
