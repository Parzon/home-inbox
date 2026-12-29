import http.client
import json
import socket
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from home_inbox.__main__ import EXIT_FAILED, EXIT_OK, EXIT_USAGE, assemble, main, serve
from home_inbox.config import load_config
from home_inbox.tokens import hash_token


def post(url, payload, timeout_seconds):
    """Plays the model server."""
    assert url == "http://127.0.0.1:9931/v1/chat/completions"
    return {"choices": [{"message": {"content": f"You asked: {payload['messages'][-1]['content']}"}}]}


@pytest.fixture
def settings(tmp_path):
    """A settings file whose paths all lie in a temporary folder."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    path = tmp_path / "inbox.toml"
    path.write_text(
        f"""
        [server]
        port = {port}
        [paths]
        data = "data"
        token = "token"
        notes = "notes"
        reading_list = "reading.jsonl"
        ideas = "ideas"
        briefings = "briefings"
        queues = "queues"
        [[rule]]
        word = "idea"
        to = "ideas"
        """
    )
    return path


@pytest.fixture
def running(settings):
    """The whole service, with the token "right"."""
    config = load_config(settings, home=Path("/nowhere"))
    stop = threading.Event()
    results = []

    def run():
        results.append(serve(config, stop, token_hash=hash_token("right"), post=post))

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    until(lambda: is_open(config.port))
    yield config
    stop.set()
    thread.join(10)
    assert results == [EXIT_OK]


def is_open(port):
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) == 0


def until(condition):
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, "it never happened"
        time.sleep(0.02)


def send(config, method, target, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", config.port, timeout=20)
    connection.request(method, target, json.dumps(body) if body else None, {"Authorization": "Bearer right"})
    reply = connection.getresponse()
    try:
        return reply.status, reply.read().decode()
    finally:
        connection.close()


def test_a_text_becomes_an_idea_within_moments(running):
    status, body = send(running, "POST", "/in/text", {"text": "idea: a lamp"})
    assert (status, json.loads(body)["state"]) == (202, "waiting")
    until(lambda: running.paths.ideas.exists() and list(running.paths.ideas.glob("*.md")))
    [idea] = running.paths.ideas.glob("*.md")
    assert idea.read_text().endswith("\n\na lamp")


def test_a_question_and_the_day(running):
    status, body = send(running, "POST", "/ask", {"question": "Why?"})
    reply = json.loads(body)
    assert (status, reply["text"]) == (200, "You asked: Why?")
    assert send(running, "GET", f"/answers/{reply['id']}") == (200, body)
    status, day = send(running, "GET", "/today")
    assert status == 200
    assert "Briefing: not available.\nIdeas: 0 open." in day


def test_it_listens_on_this_machine_only(running):
    with socket.socket() as probe:  # a service on 0.0.0.0 would answer here too
        assert probe.connect_ex(("127.0.0.2", running.port)) != 0


def test_a_port_that_is_taken(settings, capsys):
    config = load_config(settings, home=Path("/nowhere"))
    with socket.socket() as other:
        other.bind(("127.0.0.1", config.port))
        other.listen()
        assert serve(config, threading.Event(), token_hash=hash_token("right"), post=post) == EXIT_FAILED
    assert str(config.port) in capsys.readouterr().err


def test_making_a_token_and_checking_the_settings(settings, capsys):
    arguments = ["--config", str(settings)]
    assert main(["check-config", *arguments]) == EXIT_USAGE
    assert "new-token" in capsys.readouterr().err
    assert main(["new-token", *arguments]) == EXIT_OK
    [token] = capsys.readouterr().out.splitlines()
    assert (settings.parent / "token").read_text().strip() == hash_token(token)
    assert main(["new-token", *arguments]) == EXIT_USAGE
    assert capsys.readouterr().out == ""
    assert main(["new-token", "--replace", *arguments]) == EXIT_OK
    capsys.readouterr()
    assert main(["check-config", *arguments]) == EXIT_OK
    assert capsys.readouterr().out == f"{settings}: ok, 1 rules\n"


def test_working_once(settings, capsys):
    service = assemble(load_config(settings, home=Path("/nowhere")), post=post)
    now = datetime.now(UTC)
    service.store.save("text", b"hello", now=now)
    service.store.save("audio", b"sound", now=now)
    for done in (1, 0):
        assert main(["work-once", "--config", str(settings)], post=post) == EXIT_OK
        assert capsys.readouterr().out == f"done {done}, retried 0, parked 0, not configured 1\n"
    assert "Inbox: 1 waiting for a transcription engine." in service.today()


def test_settings_with_mistakes(tmp_path, capsys):
    path = tmp_path / "inbox.toml"
    path.write_text("[server]\nport = 1\ncolour = 2\n")
    assert main(["serve", "--config", str(path)]) == EXIT_USAGE
    assert sorted(line.split(":")[0] for line in capsys.readouterr().err.splitlines()) == [
        "server.colour",
        "server.port",
    ]
