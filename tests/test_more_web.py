import http.client
import json
import logging
import socket
import threading
import time
from datetime import UTC, datetime

import pytest

from home_inbox.desk import Reply
from home_inbox.guard import FUNNEL_HEADER, MOST_BYTES, MOST_QUESTION_BYTES, RateLimit, allowed_hosts
from home_inbox.intake import SubmissionError, read_submission
from home_inbox.items import Item
from home_inbox.store import Saved
from home_inbox.tokens import hash_token
from home_inbox.web import COMMON_HEADERS, Parts, answer, make_server

ID = "20270102-030405-abcdefabcdef"
AT = datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)
HOST = {"host": "home.example"}
HEADERS = {**HOST, "authorization": "Bearer s3cret"}


class Rest:
    def __init__(self):
        self.saved = []
        self.questions = []
        self.found = []
        self.reply = Reply(ID, "ready", "Yes.")
        self.today = "Good evening."
        self.is_new = True

    def save(self, kind, content, name, content_type):
        self.saved.append((kind, content, name, content_type))
        state = "waiting" if self.is_new else "done"
        return Saved(Item(ID, kind, AT, "0" * 64, len(content), name=name, state=state), is_new=self.is_new)

    def ask(self, question):
        self.questions.append(question)
        return self.reply

    def find(self, reply_id):
        self.found.append(reply_id)
        return self.reply if reply_id == ID else None


@pytest.fixture
def rest():
    return Rest()


def make_parts(rest, limit=None, clock=lambda: 0.0):
    return Parts(
        save=rest.save,
        ask=rest.ask,
        find_reply=rest.find,
        today=lambda: rest.today,
        hosts=allowed_hosts(9950, ["home.example"]),
        token_hash=hash_token("s3cret"),
        limit=limit or RateLimit(1000, 60),
        clock=clock,
    )


@pytest.fixture
def parts(rest):
    return make_parts(rest)


def no_body(size):
    raise AssertionError("the body was read")


def request(parts, method, target, headers=HEADERS, read_body=no_body):
    reply = answer(parts, method, target, headers, read_body)
    if reply.status >= 400:
        assert reply.content_type == "application/json; charset=utf-8"
        assert set(json.loads(reply.body)) == {"error"}
        assert json.loads(reply.body)["error"]
    return reply


def post(parts, target, body, **changes):
    headers = {**HEADERS, "content-length": str(len(body)), **changes}
    return request(parts, "POST", target, headers, lambda size: body[:size])


def test_the_order_of_refusals(rest):
    parts = make_parts(rest, RateLimit(1, 60))
    large = {"content-length": "999999999999"}
    assert request(parts, "POST", "/in/text", {**large, "host": "other"}).status == 403
    assert request(parts, "GET", "/health", {**HOST, FUNNEL_HEADER: "?1"}).status == 403
    assert request(parts, "POST", "/in/text", {**large, **HOST}).status == 401
    assert request(parts, "POST", "/health", HOST).status == 401
    assert request(parts, "POST", "/in/text", {**large, **HEADERS}).status == 413
    assert request(parts, "POST", "/nothing", {**large, **HEADERS}).status == 429
    assert request(parts, "GET", "/health", HOST).status == 200


def test_wrong_tokens_do_not_use_up_the_limit(rest):
    parts = make_parts(rest, RateLimit(1, 60))
    for _ in range(5):
        assert request(parts, "GET", "/today", {**HOST, "authorization": "Bearer x"}).status == 401
        assert request(parts, "GET", "/health", HOST).status == 200
    assert request(parts, "GET", "/today").status == 200
    assert request(parts, "GET", "/today").status == 429


def test_the_time_to_wait(rest):
    times = iter([100.0, 110.5])
    parts = make_parts(rest, RateLimit(1, 60), lambda: next(times))
    request(parts, "GET", "/today")
    assert ("Retry-After", "50") in request(parts, "GET", "/today").headers


@pytest.mark.parametrize("kind", sorted(MOST_BYTES))
def test_each_kind_has_its_own_size(parts, kind):
    headers = {**HEADERS, "content-length": str(MOST_BYTES[kind] + 1)}
    assert request(parts, "POST", f"/in/{kind}", headers).status == 413
    allowed = {**HEADERS, "content-length": str(MOST_BYTES[kind])}
    assert request(parts, "POST", f"/in/{kind}", allowed, lambda size: b"").status == 400


def test_the_size_of_a_question(parts):
    headers = {**HEADERS, "content-length": str(MOST_QUESTION_BYTES + 1)}
    assert request(parts, "POST", "/ask", headers).status == 413
    assert request(parts, "POST", "/ask", HEADERS).status == 411


def test_paths_that_are_nearly_right(parts):
    for target in (
        "/in",
        "/in/",
        "/in/text/",
        "/in/TEXT",
        "/health/",
        "/today/x",
        "/answers",
        "/answers/",
        f"/answers/{ID}/x",
        "//today",
        "/in/text%2F",
    ):
        for method in ("GET", "POST"):
            assert request(parts, method, target).status == 404, target


def test_other_methods(parts):
    for method, target, allow in (
        ("PUT", "/in/audio", "POST"),
        ("HEAD", "/ask", "POST"),
        ("POST", f"/answers/{ID}", "GET, HEAD"),
        ("DELETE", "/health", "GET, HEAD"),
        ("OPTIONS", "/today", "GET, HEAD"),
    ):
        reply = request(parts, method, target)
        assert (reply.status, dict(reply.headers).get("Allow")) == (405, allow)


def test_the_name_of_what_is_sent(parts, rest):
    post(parts, "/in/image?x=1&name=&name=b", b"1", **{"content-type": " image/heic;\tq=1 "})
    post(parts, "/in/audio?name=%E0%A4%98%E0%A4%B0%0A..%2F..%2Fx%20y", b"2")
    post(parts, "/in/link?name=address", b'{"url": "https://a.example", "name": "body"}')
    assert rest.saved == [
        ("image", b"1", "", "image/heic; q=1"),
        ("audio", b"2", "घर ../../x y", ""),
        ("link", b"https://a.example", "body", ""),
    ]


def test_sending_the_same_again(parts, rest):
    rest.is_new = False
    reply = post(parts, "/in/file", b"x")
    assert (reply.status, json.loads(reply.body)) == (202, {"id": ID, "state": "done", "new": False})


def test_the_body_is_read_once_and_with_its_size(parts, rest):
    sizes = []

    def read_body(size):
        sizes.append(size)
        return b"x" * size

    request(parts, "POST", "/in/file", {**HEADERS, "content-length": "0007"}, read_body)
    assert sizes == [7]
    assert rest.saved[0][1] == b"x" * 7


def test_a_body_that_stops(parts, rest):
    def stop(size):
        raise TimeoutError

    assert request(parts, "POST", "/in/file", {**HEADERS, "content-length": "7"}, stop).status == 408
    assert rest.saved == []


def test_errors_say_why(parts):
    with pytest.raises(SubmissionError) as caught:
        read_submission("text", b'{"text": " "}', "")
    reply = post(parts, "/in/text", b'{"text": " "}')
    assert (reply.status, json.loads(reply.body)["error"]) == (400, str(caught.value))
    assert post(parts, "/ask", b'{"question": ""}').status == 400
    assert post(parts, "/in/audio", b"").status == 400


@pytest.mark.parametrize(("state", "status"), [("ready", 200), ("failed", 200), ("thinking", 202)])
def test_the_status_of_a_reply(parts, rest, state, status):
    rest.reply = Reply(ID, state, "हाँ")
    asked = post(parts, "/ask", '{"question": "क्यों?"}'.encode())
    assert (asked.status, asked.body.isascii()) == (status, True)
    assert json.loads(asked.body) == {"id": ID, "state": state, "text": "हाँ"}
    found = request(parts, "GET", f"/answers/{ID}")
    assert (found.status, found.body) == (200, asked.body)
    assert request(parts, "HEAD", f"/answers/{ID}") == found


def test_an_id_is_decoded(parts, rest):
    assert request(parts, "GET", f"/answers/{ID.replace('-', '%2D')}?x=1").status == 200
    assert request(parts, "GET", "/answers/a%20b").status == 404
    assert rest.found[0] == ID


def test_a_day_with_half_a_character(parts, rest):
    rest.today = "घर \ud800"
    reply = request(parts, "GET", "/today?x")
    assert (reply.status, reply.content_type) == (200, "text/plain; charset=utf-8")
    assert reply.body == "घर ?".encode()


def test_what_is_logged(parts, caplog):
    with caplog.at_level(logging.DEBUG):
        post(parts, "/in/text?name=private-name", b'{"text": "private words"}')
        post(parts, "/ask", b'{"question": "private question"}')
    assert ID in caplog.text
    assert "private" not in caplog.text
    assert "s3cret" not in caplog.text


@pytest.fixture
def port(parts):
    server = make_server(parts, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()
    server.server_close()


def raw(port, data, finish=True):
    with socket.create_connection(("127.0.0.1", port), timeout=30) as connection:
        connection.sendall(data)
        if finish:
            connection.shutdown(socket.SHUT_WR)
        received = b""
        while piece := connection.recv(65536):
            received += piece
    head, _, body = received.partition(b"\r\n\r\n")
    return head.decode("latin-1"), body


def test_a_name_that_is_sent_twice(port):
    head, _ = raw(port, b"GET /health HTTP/1.1\r\nHost: home.example\r\nHost: other\r\n\r\n")
    assert " 403 " in head.split("\r\n")[0]


def test_a_request_line_that_makes_no_sense(port):
    head, body = raw(port, b"NONSENSE\r\n\r\n")
    assert " 400 " in head.split("\r\n")[0]
    assert json.loads(body)["error"]
    for name, value in COMMON_HEADERS:
        assert f"{name}: {value}" in head


def test_every_method_reaches_the_answer(port):
    for method in ("PUT", "PATCH", "DELETE", "OPTIONS", "POST"):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        connection.request(method, "/today", headers=HEADERS)
        reply = connection.getresponse()
        assert (reply.status, reply.getheader("Allow")) == (405, "GET, HEAD")
        reply.read()
        connection.close()


def test_a_client_that_goes_on_sending_gets_the_reason(port, rest):
    size = 30_000_000
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    connection.request("POST", "/in/file", b"x" * size, {**HOST, "Authorization": "Bearer wrong"})
    reply = connection.getresponse()
    assert (reply.status, reply.getheader("WWW-Authenticate")) == (401, "Bearer")
    connection.close()
    assert rest.saved == []


def test_a_client_that_announces_more_than_it_sends_is_not_waited_for_long(port):
    started = time.monotonic()
    head = f"POST /in/text HTTP/1.1\r\nHost: home.example\r\nAuthorization: Bearer s3cret\r\nContent-Length: {10**9}\r\n\r\n"
    status, _ = raw(port, head.encode(), finish=False)
    assert " 413 " in status.split("\r\n")[0]
    assert time.monotonic() - started < 10


def test_a_client_that_goes_away_leaves_no_traceback(port, caplog, capfd):
    with socket.create_connection(("127.0.0.1", port), timeout=10) as connection:
        connection.sendall(b"POST /in/file HTTP/1.1\r\nHost: home.example\r\nContent-Length: 10\r\n\r\nx")
    with socket.create_connection(("127.0.0.1", port), timeout=10) as connection:
        connection.sendall(b"GET /hea")
    time.sleep(0.3)
    assert "Traceback" not in caplog.text + capfd.readouterr().err


def test_a_slow_client_does_not_hold_up_the_others(port):
    with socket.create_connection(("127.0.0.1", port), timeout=10) as slow:
        slow.sendall(b"POST /in/file HTTP/1.1\r\n")
        started = time.monotonic()
        _, body = raw(port, b"GET /health HTTP/1.1\r\nHost: home.example\r\n\r\n")
        assert body == b"ok\n"
        assert time.monotonic() - started < 5
