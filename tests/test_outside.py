import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from home_inbox.items import SourceError
from home_inbox.outside import post_json


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        body = b"<html>" if self.path == "/html" else json.dumps({"got": sent}).encode()
        self.send_response(500 if self.path == "/broken" else 200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


@pytest.fixture
def address():
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_the_reply_is_parsed(address, monkeypatch):
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    assert post_json(address + "/x", {"question": "क्यों?"}, 5) == {"got": {"question": "क्यों?"}}


@pytest.mark.parametrize(("path", "reason"), [("/broken", "answered 500"), ("/html", "did not send JSON")])
def test_a_reply_that_cannot_be_used(address, path, reason):
    with pytest.raises(SourceError, match=reason):
        post_json(address + path, {}, 5)


def test_nobody_listens():
    with pytest.raises(SourceError, match="does not answer"):
        post_json("http://127.0.0.1:1/x", {}, 5)
