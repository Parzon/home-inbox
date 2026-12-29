import http.client
import json
import threading
from datetime import UTC, datetime

import pytest

from home_inbox.desk import BusyError, Reply
from home_inbox.guard import MOST_BYTES, RateLimit, allowed_hosts
from home_inbox.items import Item
from home_inbox.store import Saved
from home_inbox.tokens import hash_token
from home_inbox.web import COMMON_HEADERS, Parts, answer, make_server

ID = "20261229-003000-0123456789ab"
ITEM = Item(ID, "text", datetime(2026, 12, 29, 0, 30, tzinfo=UTC), "0" * 64, 5)
HEADERS = {"host": "127.0.0.1:9950", "authorization": "Bearer right-token"}


class Rest:
    """Plays the rest of the program and remembers what it was asked for."""

    def __init__(self):
        self.asked = []
        self.error = None
        self.reply = Reply(ID, "ready", "Because.")

    def note(self, *asked):
        self.asked.append(asked)
        if self.error:
            raise self.error

    def save(self, kind, content, name, content_type):
        self.note(kind, content, name, content_type)
        return Saved(ITEM, is_new=True)

    def ask(self, question):
        self.note(question)
        return self.reply

    def find(self, reply_id):
        self.note(reply_id)
        return self.reply if reply_id == ID else None


@pytest.fixture
def rest():
    return Rest()


@pytest.fixture
def parts(rest):
    return Parts(
        save=rest.save,
        ask=rest.ask,
        find_reply=rest.find,
        today=lambda: "Good morning. शुभ",
        hosts=allowed_hosts(9950, []),
        token_hash=hash_token("right-token"),
        limit=RateLimit(100, 60),
        clock=lambda: 0.0,
    )


def get(parts, target, method="GET", **changes):
    return answer(parts, method, target, {**HEADERS, **changes}, lambda size: b"")


def post(parts, target, body, **changes):
    body = body if isinstance(body, bytes) else json.dumps(body).encode()
    headers = {**HEADERS, "content-length": str(len(body)), "content-type": "application/json", **changes}
    return answer(parts, "POST", target, headers, lambda size: body[:size])


def test_health_needs_no_token_and_says_nothing(parts):
    reply = answer(parts, "GET", "/health", {"host": "localhost:9950"}, lambda size: b"")
    assert (reply.status, reply.content_type, reply.body) == (200, "text/plain; charset=utf-8", b"ok\n")


@pytest.mark.parametrize("target", ["/today", "/in/text", "/ask", "/nothing", f"/answers/{ID}"])
def test_everything_else_needs_the_token(parts, rest, target):
    for value in ("", "Bearer wrong"):
        for reply in (
            get(parts, target, authorization=value),
            post(parts, target, {"text": "x"}, authorization=value),
        ):
            assert reply.status == 401
            assert ("WWW-Authenticate", "Bearer") in reply.headers
    assert rest.asked == []


def test_another_name_is_refused_first(parts):
    assert get(parts, "/health", host="evil.example").status == 403


def test_sending_a_text(parts, rest):
    reply = post(parts, "/in/text", {"text": "घर"})
    assert (reply.status, json.loads(reply.body)) == (202, {"id": ID, "state": "waiting", "new": True})
    assert rest.asked == [("text", "घर".encode(), "", "application/json")]


def test_sending_a_file_with_a_name(parts, rest):
    post(parts, "/in/file?name=..%2Fmy%20report.pdf&name=x", b"%PDF", **{"content-type": "application/pdf"})
    assert rest.asked == [("file", b"%PDF", "../my report.pdf", "application/pdf")]


def test_what_cannot_be_kept(parts, rest):
    assert post(parts, "/in/text", b"{").status == 400
    assert post(parts, "/in/file", b"abc", **{"content-length": "4"}).status == 400
    assert post(parts, "/in/link", b"", **{"content-length": str(MOST_BYTES["link"] + 1)}).status == 413
    assert post(parts, "/in/video", b"x").status == 404
    assert rest.asked == []


def test_asking(parts, rest):
    reply = post(parts, "/ask", {"question": " Why? "})
    assert (reply.status, json.loads(reply.body)) == (200, {"id": ID, "state": "ready", "text": "Because."})
    assert rest.asked == [("Why?",)]
    rest.reply = Reply(ID, "thinking", "Still.")
    assert post(parts, "/ask", {"question": "Why?"}).status == 202
    rest.error = BusyError("two already")
    assert post(parts, "/ask", {"question": "Why?"}).status == 503


def test_late_answers_and_the_day(parts):
    assert json.loads(get(parts, f"/answers/{ID}").body)["text"] == "Because."
    assert get(parts, "/answers/none").status == 404
    today = get(parts, "/today")
    assert (today.status, today.body.decode()) == (200, "Good morning. शुभ")


def test_paths_and_methods(parts):
    assert get(parts, "/").status == 404
    for reply, allow in (
        (get(parts, "/in/text"), "POST"),
        (get(parts, "/ask", method="DELETE"), "POST"),
        (get(parts, "/today", method="PUT"), "GET, HEAD"),
    ):
        assert reply.status == 405
        assert ("Allow", allow) in reply.headers


def test_a_shortcut_in_a_loop(parts):
    replies = [get(parts, "/today") for _ in range(101)]
    assert [reply.status for reply in replies] == [200] * 100 + [429]
    assert ("Retry-After", "60") in replies[-1].headers


def test_a_mistake_in_the_program_is_logged_and_not_shown(parts, rest, caplog):
    rest.error = RuntimeError("password=hunter2")
    reply = post(parts, "/in/text", {"text": "x"})
    assert reply.status == 500
    assert b"hunter2" not in reply.body
    assert "Traceback" in caplog.text


@pytest.fixture
def port(parts):
    server = make_server(parts, 0)
    assert server.server_address[0] == "127.0.0.1"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()
    server.server_close()


def send(port, method, target, body=None, **headers):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    named = {"Host": "127.0.0.1:9950", "Authorization": "Bearer right-token", **headers}
    connection.request(method, target, body=body, headers=named)
    reply = connection.getresponse()
    try:
        return reply, reply.read()
    finally:
        connection.close()


def test_the_real_server(port, rest):
    reply, body = send(port, "POST", "/in/image", b"\x00\xff" * 500_000)
    assert (reply.status, json.loads(body)["id"]) == (202, ID)
    assert rest.asked[0][1] == b"\x00\xff" * 500_000
    assert {name: reply.getheader(name) for name, _ in COMMON_HEADERS} == dict(COMMON_HEADERS)
    assert "Python" not in reply.getheader("Server")
    reply, body = send(port, "HEAD", "/health")
    assert (reply.status, reply.getheader("Content-Length"), body) == (200, "3", b"")


def test_a_refusal_arrives_although_the_body_was_not_read(port):
    reply, body = send(port, "POST", "/in/link", b"x" * 5_000_000)
    assert reply.status == 413
    assert json.loads(body)["error"]
