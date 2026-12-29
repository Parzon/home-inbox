"""HTTP: save what is sent, answer questions, tell the day. See docs/api.md for the requests and answers.

`answer` decides everything and knows nothing about sockets. `make_server` puts it behind Python's own HTTP server, on
127.0.0.1 only.
"""

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.server import ThreadingHTTPServer

from home_inbox.desk import Reply
from home_inbox.guard import RateLimit
from home_inbox.store import Saved

ADDRESS = "127.0.0.1"
SOCKET_TIMEOUT_SECONDS = 20
DISCARD_SECONDS = 2.0
JSON_TYPE = "application/json; charset=utf-8"
TEXT_TYPE = "text/plain; charset=utf-8"
COMMON_HEADERS = (
    ("Cache-Control", "no-store"),
    ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
)
"""Sent with every answer."""

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Parts:
    """What the web part needs from the rest.

    save(kind, content, name, content_type)  as Store.save for the present time
    ask(question)      the Reply within the time a phone waits; BusyError when there is no place
    find_reply(id)     as AnswerDesk.find
    today()            the text of the day
    hosts              from guard.allowed_hosts
    token_hash         from tokens.load_token_hash
    limit              counts the requests that carry the right token
    clock              seconds from a clock that never goes back
    """

    save: Callable[[str, bytes, str, str], Saved]
    ask: Callable[[str], Reply]
    find_reply: Callable[[str], Reply | None]
    today: Callable[[], str]
    hosts: frozenset[str]
    token_hash: str
    limit: RateLimit
    clock: Callable[[], float] = time.monotonic


@dataclass(frozen=True)
class Answer:
    """An HTTP answer. `headers` come in addition to COMMON_HEADERS, Content-Type and Content-Length."""

    status: int
    content_type: str
    body: bytes
    headers: tuple[tuple[str, str], ...] = ()


def answer(
    parts: Parts, method: str, target: str, headers: Mapping[str, str], read_body: Callable[[int], bytes]
) -> Answer:
    """Answer one request. Never raises: whatever goes wrong becomes a JSON answer {"error": "..."}.

    `target` is the request's path with its query, still percent-encoded; `headers` have lower-case names, see
    `check_source`. `read_body(size)` returns the next `size` bytes of the body, or fewer when the client stopped
    sending. It is called at most once, with Content-Length, and only when nothing below has refused the request before.

    The first of these that applies decides:
      1. `check_source` refuses: its status and error
      2. GET /health: 200, TEXT_TYPE, "ok" and a newline
      3. "authorization" does not carry the right token: 401 with the header "WWW-Authenticate: Bearer", for every other
         path and method, known or not
      4. `parts.limit.take(parts.clock())` is not 0: 429 with the header "Retry-After" and that number
      5. no path below: 404
      6. a path below with another method: 405 with the header "Allow", "POST" or "GET, HEAD"
      7. for a POST, `check_size` refuses, with MOST_BYTES of the kind or MOST_QUESTION_BYTES: its status and error
      8. the body is shorter than announced: 400. `read_body` raises TimeoutError: 408

      POST /in/KIND      KIND is a key of MOST_BYTES. `read_submission` checks the body, with the first "name" of the
                         query, percent-decoded, as its name; then `parts.save` keeps it. The content type for `save` is
                         the `clean_name` of the header "content-type", "" when absent. 202 with
                         {"id": ..., "state": ..., "new": true or false}. SubmissionError is 400 with its text
      POST /ask          `read_question`, then `parts.ask`. 200 with {"id": ..., "state": ..., "text": ...}, but 202 when
                         the state is "thinking". SubmissionError is 400 and BusyError 503, each with its text
      GET /answers/ID    200 with the same object from `parts.find_reply`, whatever its state, or 404. ID is
                         percent-decoded, not empty and has no "/"
      GET /today         200, TEXT_TYPE, `parts.today()`

    HEAD is answered exactly as GET, with the body in the Answer; the server leaves it out when sending. Any exception
    that is not named here is a mistake in the program or a full disk: it is logged with its traceback, and the answer
    is 500 with "internal error, see the log of the service" and nothing more.

    JSON answers have JSON_TYPE and only ASCII characters, others written as \\u escapes. A half surrogate pair in a text
    answer is sent as "?". Every item that is kept is logged with id, kind and size, never with its name or content.
    """
    raise NotImplementedError


def make_server(parts: Parts, port: int) -> ThreadingHTTPServer:
    """A server on ADDRESS and `port` (0 for any free one) that sends what `answer` returns. The caller runs
    `serve_forever` and closes it.

    Every request has its own thread, which does not keep the program alive. Every answer has COMMON_HEADERS,
    Content-Type, Content-Length and the Answer's own headers. The answer to a HEAD has the same headers as the GET,
    with its Content-Length, and no body. The connection is closed after each answer.

    Header names are lower-cased and repeated headers joined with ", " before `answer` sees them. The methods GET,
    HEAD, POST, PUT, PATCH, DELETE and OPTIONS reach `answer`. What Python's server refuses by itself, such as a request
    line it cannot read, is also answered in JSON with COMMON_HEADERS.

    A request can be refused before its body is read. Closing the connection then would cut off a client that is still
    sending, and a phone would show "connection lost" instead of the reason. So after such an answer the rest of the
    announced body is read and thrown away, a piece at a time, for at most DISCARD_SECONDS.

    A client that sends nothing for SOCKET_TIMEOUT_SECONDS is dropped, and one that goes away early leaves no
    traceback. Nothing about a request is logged here, not its address either: names can be in it. The "Server" header
    names no version of Python.
    """
    raise NotImplementedError
