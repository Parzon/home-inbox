"""HTTP: save what is sent, answer questions, tell the day. See docs/api.md for the requests and answers.

`answer` decides everything and knows nothing about sockets. `make_server` puts it behind Python's own HTTP server, on
127.0.0.1 only.
"""

import contextlib
import json
import logging
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast
from urllib.parse import parse_qs, unquote

from home_inbox.desk import THINKING, BusyError, Reply
from home_inbox.guard import MOST_BYTES, MOST_QUESTION_BYTES, RateLimit, check_size, check_source
from home_inbox.intake import SubmissionError, clean_name, read_question, read_submission
from home_inbox.store import Saved
from home_inbox.tokens import is_right_token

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


def _error(status: int, error: str, headers: tuple[tuple[str, str], ...] = ()) -> Answer:
    return _json_answer(status, {"error": error}, headers)


def _json_answer(
    status: int, payload: Mapping[str, Any], headers: tuple[tuple[str, str], ...] = ()
) -> Answer:
    body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    return Answer(status, JSON_TYPE, body, headers)


def _text_answer(status: int, text: str) -> Answer:
    return Answer(status, TEXT_TYPE, text.encode("utf-8", errors="replace"))


def _in_kind(path: str) -> str | None:
    if not path.startswith("/in/"):
        return None
    kind = path[4:]
    if kind in MOST_BYTES:
        return kind
    return None


def _answer_id(path: str) -> str | None:
    if not path.startswith("/answers/"):
        return None
    raw_id = path[len("/answers/") :]
    if not raw_id or "/" in raw_id:
        return None
    decoded = unquote(raw_id)
    if not decoded or "/" in decoded:
        return None
    return decoded


def _allowed_methods(path: str) -> str | None:
    if path in ("/health", "/today"):
        return "GET, HEAD"
    if path == "/ask":
        return "POST"
    if _in_kind(path) is not None:
        return "POST"
    if _answer_id(path) is not None:
        return "GET, HEAD"
    return None


def _method_allowed(method: str, allow: str) -> bool:
    if allow == "POST":
        return method == "POST"
    return method in ("GET", "HEAD")


def _first_query_name(query: str) -> str:
    values = parse_qs(query, keep_blank_values=True, max_num_fields=None).get("name")
    if not values:
        return ""
    return values[0]


def _read_announced_body(
    headers: Mapping[str, str], read_body: Callable[[int], bytes]
) -> tuple[bytes | None, Answer | None]:
    size = int(headers["content-length"])
    try:
        body = read_body(size)
    except TimeoutError:
        return None, _error(408, "the body stopped arriving")
    if len(body) < size:
        return None, _error(400, "the body is shorter than announced")
    return body, None


def _in_answer(
    parts: Parts,
    kind: str,
    query: str,
    headers: Mapping[str, str],
    read_body: Callable[[int], bytes],
) -> Answer:
    refusal = check_size(headers, MOST_BYTES[kind])
    if refusal is not None:
        return _error(refusal.status, refusal.error)
    body, error = _read_announced_body(headers, read_body)
    if error is not None:
        return error
    if body is None:
        return _error(400, "the body is shorter than announced")
    try:
        submission = read_submission(kind, body, _first_query_name(query))
    except SubmissionError as error:
        return _error(400, str(error))
    saved = parts.save(
        kind,
        submission.content,
        submission.name,
        clean_name(headers.get("content-type", "")),
    )
    log.info("kept item %s of kind %s, %d bytes", saved.item.id, kind, saved.item.size)
    return _json_answer(202, {"id": saved.item.id, "state": saved.item.state, "new": saved.is_new})


def _ask_answer(parts: Parts, headers: Mapping[str, str], read_body: Callable[[int], bytes]) -> Answer:
    refusal = check_size(headers, MOST_QUESTION_BYTES)
    if refusal is not None:
        return _error(refusal.status, refusal.error)
    body, error = _read_announced_body(headers, read_body)
    if error is not None:
        return error
    if body is None:
        return _error(400, "the body is shorter than announced")
    try:
        question = read_question(body)
    except SubmissionError as error:
        return _error(400, str(error))
    try:
        reply = parts.ask(question)
    except BusyError as error:
        return _error(503, str(error))
    status = 202 if reply.state == THINKING else 200
    return _json_answer(status, {"id": reply.id, "state": reply.state, "text": reply.text})


def _answers_answer(parts: Parts, path: str) -> Answer:
    reply_id = _answer_id(path)
    if reply_id is None:
        return _error(404, "not found")
    reply = parts.find_reply(reply_id)
    if reply is None:
        return _error(404, "not found")
    return _json_answer(200, {"id": reply.id, "state": reply.state, "text": reply.text})


def _today_answer(parts: Parts) -> Answer:
    return _text_answer(200, parts.today())


def _dispatch(
    parts: Parts,
    path: str,
    query: str,
    headers: Mapping[str, str],
    read_body: Callable[[int], bytes],
) -> Answer:
    if path == "/health":
        return _text_answer(200, "ok\n")
    if path == "/today":
        return _today_answer(parts)
    if path == "/ask":
        return _ask_answer(parts, headers, read_body)
    kind = _in_kind(path)
    if kind is not None:
        return _in_answer(parts, kind, query, headers, read_body)
    return _answers_answer(parts, path)


def _answer_authorized(
    parts: Parts,
    method: str,
    path: str,
    query: str,
    headers: Mapping[str, str],
    read_body: Callable[[int], bytes],
) -> Answer:
    allow = _allowed_methods(path)
    if allow is None:
        return _error(404, "not found")
    if not _method_allowed(method, allow):
        return _error(405, "method not allowed", (("Allow", allow),))
    return _dispatch(parts, path, query, headers, read_body)


def _answer_checked(
    parts: Parts, method: str, target: str, headers: Mapping[str, str], read_body: Callable[[int], bytes]
) -> Answer:
    path, _, query = target.partition("?")
    refusal = check_source(headers, parts.hosts)
    if refusal is not None:
        return _error(refusal.status, refusal.error)
    if path == "/health" and method in ("GET", "HEAD"):
        return _text_answer(200, "ok\n")
    if not is_right_token(headers.get("authorization"), parts.token_hash):
        return _error(401, "the token is missing or wrong", (("WWW-Authenticate", "Bearer"),))
    wait_seconds = parts.limit.take(parts.clock())
    if wait_seconds != 0:
        return _error(429, "too many requests", (("Retry-After", str(wait_seconds)),))
    return _answer_authorized(parts, method, path, query, headers, read_body)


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
    try:
        return _answer_checked(parts, method, target, headers, read_body)
    except Exception:
        log.exception("handling a request failed")
        return _error(500, "internal error, see the log of the service")


def _announced_length(headers: Mapping[str, str]) -> int | None:
    value = headers.get("content-length")
    if value is None or not value or not all("0" <= char <= "9" for char in value):
        return None
    stripped = value.lstrip("0") or "0"
    if len(stripped) > 18:
        return 10**18
    return int(stripped)


class _Handler(BaseHTTPRequestHandler):
    timeout = SOCKET_TIMEOUT_SECONDS

    def version_string(self) -> str:
        return "home-inbox"

    def log_message(self, format: str, *args: object) -> None:
        return None

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        if message is None:
            try:
                message = self.responses[code][0]
            except KeyError:
                message = "error"
        body = json.dumps({"error": message}, ensure_ascii=True).encode("utf-8")
        if getattr(self, "request_version", "HTTP/0.9") == "HTTP/0.9":
            self.request_version = (
                "HTTP/1.0"  # for a line it cannot read, Python would send no status and no headers
            )
        self.send_response(code)
        for name, value in COMMON_HEADERS:
            self.send_header(name, value)
        self.send_header("Content-Type", JSON_TYPE)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self) -> None:
        self._handle_request()

    def do_HEAD(self) -> None:
        self._handle_request()

    def do_POST(self) -> None:
        self._handle_request()

    def do_PUT(self) -> None:
        self._handle_request()

    def do_PATCH(self) -> None:
        self._handle_request()

    def do_DELETE(self) -> None:
        self._handle_request()

    def do_OPTIONS(self) -> None:
        self._handle_request()

    def _handle_request(self) -> None:
        parts = cast("_Server", self.server).parts
        headers: dict[str, str] = {}
        for name, value in self.headers.items():
            lowered = name.lower()
            if lowered in headers:
                headers[lowered] = f"{headers[lowered]}, {value}"
            else:
                headers[lowered] = value
        body_read = False

        def read_body(size: int) -> bytes:
            nonlocal body_read
            body_read = True
            return self.rfile.read(size)

        result = answer(parts, self.command, self.path, headers, read_body)
        if not body_read:
            self._discard_body(headers)
        self._send_answer(result)

    def _discard_body(self, headers: Mapping[str, str]) -> None:
        length = _announced_length(headers)
        if length is None or length <= 0:
            return
        deadline = time.monotonic() + DISCARD_SECONDS
        remaining = length
        try:
            while remaining > 0:
                time_left = deadline - time.monotonic()
                if time_left <= 0:
                    break
                self.connection.settimeout(time_left)
                try:
                    chunk = self.rfile.read(min(8192, remaining))
                except OSError:
                    break
                if not chunk:
                    break
                remaining -= len(chunk)
        finally:
            with contextlib.suppress(OSError):
                self.connection.settimeout(SOCKET_TIMEOUT_SECONDS)

    def _send_answer(self, result: Answer) -> None:
        self.send_response(result.status)
        for name, value in COMMON_HEADERS:
            self.send_header(name, value)
        self.send_header("Content-Type", result.content_type)
        self.send_header("Content-Length", str(len(result.body)))
        for name, value in result.headers:
            self.send_header(name, value)
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(result.body)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], parts: Parts) -> None:
        self.parts = parts
        super().__init__(server_address, _Handler)

    def handle_error(self, request: Any, client_address: Any) -> None:
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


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
    return _Server((ADDRESS, port), parts)
