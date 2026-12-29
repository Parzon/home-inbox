import fcntl
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

import home_inbox
from home_inbox.__main__ import EXIT_FAILED, EXIT_OK, EXIT_USAGE, assemble, main, serve
from home_inbox.config import load_config
from home_inbox.items import SourceError
from home_inbox.tokens import hash_token

SOURCE = Path(home_inbox.__file__).parent.parent


def no_model(url, payload, timeout_seconds):
    raise SourceError("nobody is there")


def until(condition):
    deadline = time.monotonic() + 15
    while not condition():
        assert time.monotonic() < deadline, "it never happened"
        time.sleep(0.02)


@pytest.fixture
def port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def settings(tmp_path, port):
    path = tmp_path / "my settings.toml"
    path.write_text(
        f'[server]\nport = {port}\ntime_zone = "Asia/Kolkata"\n[paths]\n'
        + "".join(
            f'{name} = "{name}"\n' for name in ("data", "token", "notes", "ideas", "briefings", "queues")
        )
        + 'reading_list = "lists/reading.jsonl"\n[[rule]]\nkind = "link"\nto = "reading-list"\n'
    )
    return path


def config_of(settings):
    return load_config(settings, home=Path("/nowhere"))


def send(port, method, target, body=None, token="right"):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    connection.request(method, target, body, {"Authorization": f"Bearer {token}"})
    reply = connection.getresponse()
    try:
        return reply.status, reply.read().decode()
    finally:
        connection.close()


def is_open(port):
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) == 0


def run_service(config, **options):
    stop = threading.Event()
    results = []
    thread = threading.Thread(
        target=lambda: results.append(serve(config, stop, token_hash=hash_token("right"), **options)),
        daemon=True,
    )
    thread.start()
    until(lambda: is_open(config.port))

    def end():
        stop.set()
        thread.join(10)
        assert results == [EXIT_OK]

    return end


def test_putting_the_parts_together_touches_nothing(settings):
    before = sorted(settings.parent.iterdir())
    assemble(config_of(settings), post=no_model)
    assert sorted(settings.parent.iterdir()) == before


def test_a_voice_note_with_an_engine(settings):
    config = config_of(settings)
    service = assemble(
        config, post=no_model, transcribe=lambda audio, content_type: f"heard {audio.decode()}"
    )
    item = service.store.save("audio", b"rain", now=datetime.now(UTC)).item
    assert service.work().done == 1
    done = service.store.get(item.id)
    assert Path(done.result).read_text().endswith("heard rain\n")
    assert (config.paths.data / "items" / f"{item.id}.body").read_bytes() == b"rain"
    assert (config.paths.data / "worker.lock").exists()


def test_a_whole_service_from_link_to_late_answer(settings, port):
    end = run_service(config_of(settings), post=no_model)
    try:
        assert send(port, "GET", "/health", token="")[1] == "ok\n"
        assert send(port, "GET", "/today", token="wrong")[0] == 401
        body = json.dumps({"url": "https://a.example/x"})
        first = json.loads(send(port, "POST", "/in/link", body)[1])
        reading = settings.parent / "lists" / "reading.jsonl"
        until(reading.exists)
        again = json.loads(send(port, "POST", "/in/link", body)[1])
        assert (again["id"], first["new"], again["new"]) == (first["id"], True, False)
        status, reply = send(port, "POST", "/ask", '{"question": "x"}')
        assert (status, json.loads(reply)["state"]) == (200, "failed")
        assert "nobody" not in reply
        assert send(port, "GET", f"/answers/{json.loads(reply)['id']}")[1] == reply
        assert "Night queues: not available." in send(port, "GET", "/today")[1]
    finally:
        end()
    assert len(reading.read_text().splitlines()) == 1
    assert not is_open(port)


def test_the_limit_of_requests(settings, port):
    end = run_service(config_of(settings), post=no_model)
    try:
        statuses = [send(port, "GET", "/answers/none")[0] for _ in range(61)]
    finally:
        end()
    assert statuses == [404] * 60 + [429]


def test_what_was_saved_before_a_restart_is_worked_on(settings):
    config = config_of(settings)
    assemble(config, post=no_model).store.save("text", b"hello", now=datetime.now(UTC))
    end = run_service(config, post=no_model)
    try:
        until(lambda: list(settings.parent.glob("notes/*/*.md")))
    finally:
        end()


def test_a_service_that_cannot_start_works_on_nothing(settings, port, capsys):
    config = config_of(settings)
    assemble(config, post=no_model).store.save("text", b"hello", now=datetime.now(UTC))
    with socket.socket() as other:
        other.bind(("127.0.0.1", port))
        other.listen()
        assert serve(config, threading.Event(), token_hash=hash_token("x"), post=no_model) == EXIT_FAILED
    assert len(capsys.readouterr().err.splitlines()) == 1
    assert not (settings.parent / "notes").exists()


def test_working_once_beside_another_worker(settings, capsys):
    (settings.parent / "data").mkdir()
    with (settings.parent / "data" / "worker.lock").open("ab") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert main(["work-once", "--config", str(settings)]) == EXIT_OK
    out = capsys.readouterr().out
    assert len(out.splitlines()) == 1
    assert "done" not in out.split()[0]


def test_working_once_where_nothing_can_be_written(settings, capsys):
    (settings.parent / "data").write_text("a file where a folder should be")
    assert main(["work-once", "--config", str(settings)]) == EXIT_FAILED
    assert capsys.readouterr().err


def test_serving_needs_a_token(settings, port, capsys):
    assert main(["serve", "--config", str(settings)]) == EXIT_USAGE
    assert "new-token" in capsys.readouterr().err
    assert not is_open(port)


def test_each_new_token_is_another_one(settings, capsys):
    tokens = []
    for _ in range(2):
        assert main(["new-token", "--config", str(settings), "--replace"]) == EXIT_OK
        captured = capsys.readouterr()
        tokens.append(captured.out.strip())
        assert captured.out == f"{tokens[-1]}\n"
        assert tokens[-1] not in captured.err
        assert captured.err
    assert len(set(tokens)) == 2
    assert all(len(token) == 43 for token in tokens)


def test_a_wrong_command_line(capsys):
    for arguments in (["dance"], ["serve", "--replace"], ["--config"]):
        with pytest.raises(SystemExit) as caught:
            main(arguments)
        assert caught.value.code == 2
    assert main([]) == EXIT_OK
    assert "usage: home_inbox" in capsys.readouterr().out


def test_no_settings_file(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["check-config"]) == EXIT_USAGE
    assert capsys.readouterr().err.startswith("inbox.toml")


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_the_real_program_ends_when_it_is_asked_to(settings, port, number, capsys):
    main(["new-token", "--config", str(settings)])
    token = capsys.readouterr().out.strip()
    program = subprocess.Popen(
        [sys.executable, "-m", "home_inbox", "serve", "--config", str(settings)],
        env={**os.environ, "PYTHONPATH": str(SOURCE)},
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        until(lambda: is_open(port))
        assert send(port, "POST", "/in/text", '{"text": "private words"}', token)[0] == 202
        until(lambda: list(settings.parent.glob("notes/*/*.md")))
        program.send_signal(number)
        _, log = program.communicate(timeout=15)
    finally:
        program.kill()
    assert program.returncode == EXIT_OK
    assert str(port) in log
    assert "private" not in log
    assert token not in log
