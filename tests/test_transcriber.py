import sys

import pytest

from home_inbox.config import ConfigError, parse_config
from home_inbox.items import PermanentError, TemporaryError
from home_inbox.transcriber import make_transcribe


def program(code, **more):
    return make_transcribe([sys.executable, "-c", code], **more)


def test_the_program_gets_the_audio_and_its_text_comes_back():
    code = "import sys, json; print(json.dumps({'text': open(sys.argv[1], 'rb').read().decode().upper(), 'words': []}))"
    assert program(code)("नमस्ते hello".encode(), "audio/mp4") == "नमस्ते HELLO"


def test_the_audio_does_not_stay_behind(tmp_path):
    code = (
        f"import sys; open({str(tmp_path / 'where')!r}, 'w').write(sys.argv[1]); print('{{\"text\": \"x\"}}')"
    )
    program(code)(b"x", "")
    from pathlib import Path

    assert not Path((tmp_path / "where").read_text()).exists()


@pytest.mark.parametrize(
    "code, kind",
    [
        ("raise SystemExit(2)", PermanentError),
        ("raise SystemExit(1)", TemporaryError),
        ("print('secret words')", TemporaryError),
        ("print('[]')", TemporaryError),
        ("print('{\"text\": 5}')", TemporaryError),
        ("import time; time.sleep(30)", TemporaryError),
    ],
)
def test_failures(code, kind):
    with pytest.raises(kind) as error:
        program(code, timeout_seconds=1)(b"x", "")
    assert "secret" not in str(error.value) and "/tmp" not in str(error.value)


def test_a_program_that_is_not_there_may_come_back():
    with pytest.raises(TemporaryError):
        make_transcribe(["/no/such/program"])(b"x", "")


def test_the_setting(tmp_path):
    def read(text):
        return parse_config(text, home=tmp_path, folder=tmp_path)

    assert read("").transcribe == ()
    assert read('[speech]\ntranscribe = ["~/bin/v", "transcribe"]').transcribe == (
        f"{tmp_path}/bin/v",
        "transcribe",
    )
    for bad, place in (
        ('transcribe = "v"', "transcribe"),
        ("transcribe = []", "transcribe"),
        ('transcribe = ["v", ""]', "transcribe"),
        ("x = 1", "x"),
    ):
        with pytest.raises(ConfigError) as error:
            read(f"[speech]\n{bad}")
        assert error.value.problems[0].startswith(f"speech.{place}:")
