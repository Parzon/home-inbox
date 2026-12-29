"""Write a file so that it is complete or absent, also when the power goes in the middle.

The content goes to a temporary file in the same folder, whose name starts with a dot and ends in ".tmp", is flushed
to the disk, and gets its real name in one step. Then the folder is flushed too: without that, the name can be lost.
"""

import contextlib
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path


def write_atomically(path: Path, content: bytes) -> None:
    """Write `content` to `path`, replacing a file that is there. Readable for the owner of the process only.

    Missing folders are created. On any failure the old file is untouched, the temporary file is removed and the error
    is passed on.
    """
    with _complete_temporary_file(path, content) as temporary:
        os.replace(temporary, path)
    _flush_folder(path.parent)


def create_once(path: Path, content: bytes) -> bool:
    """As `write_atomically`, but a file that is there already stays exactly as it is. True when it was written."""
    with _complete_temporary_file(path, content) as temporary:
        try:
            os.link(temporary, path)  # unlike a rename, this fails when the name is taken
        except FileExistsError:
            return False
    _flush_folder(path.parent)
    return True


@contextlib.contextmanager
def _complete_temporary_file(path: Path, content: bytes) -> Iterator[Path]:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        yield temporary
    finally:
        temporary.unlink(missing_ok=True)


def _flush_folder(folder: Path) -> None:
    descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
