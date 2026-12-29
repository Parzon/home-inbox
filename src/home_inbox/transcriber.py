"""Voice notes to text, by a program on this machine such as `cpu-voice transcribe`.

The program gets the path of an audio file as its last argument and prints {"text": "..."} on standard output. Exit
code 2 means that the file is not audio and never will be; every other failure may pass by itself.
"""

import json
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from home_inbox.items import PermanentError, TemporaryError
from home_inbox.processing import Transcribe

NOT_AUDIO = 2
TIME_LIMIT_SECONDS = 1800.0


def make_transcribe(command: Sequence[str], timeout_seconds: float = TIME_LIMIT_SECONDS) -> Transcribe:
    """A Transcribe that starts `command` for each voice note. The audio is in a temporary file only meanwhile.

    The client's content type is not used: the program looks at the file itself. Neither the audio's path nor what was
    said gets into an error.
    """

    def transcribe(audio: bytes, content_type: str) -> str:
        with tempfile.TemporaryDirectory(prefix="home-inbox-") as folder:
            path = Path(folder) / "note"
            path.write_bytes(audio)
            try:
                done = subprocess.run(
                    [*command, str(path)],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired as error:
                raise TemporaryError(f"no transcript within {timeout_seconds:g} s") from error
            except OSError as error:
                raise TemporaryError(
                    f"the transcription program cannot be started: {error.strerror}"
                ) from error
        if done.returncode == NOT_AUDIO:
            raise PermanentError("the file is not audio")
        if done.returncode != 0:
            raise TemporaryError(f"the transcription program failed with exit code {done.returncode}")
        return _text_of(done.stdout)

    return transcribe


def _text_of(output: bytes) -> str:
    try:
        text = json.loads(output)["text"]
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise TemporaryError("the transcription program's answer cannot be read") from error
    if not isinstance(text, str):
        raise TemporaryError("the transcription program's answer has no text")
    return text
