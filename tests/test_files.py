import os

import pytest

from home_inbox.files import create_once, write_atomically


def test_the_file_and_its_folders_are_private(tmp_path):
    path = tmp_path / "a" / "b.txt"
    write_atomically(path, b"one")
    assert path.read_bytes() == b"one"
    assert path.stat().st_mode & 0o777 == 0o600
    write_atomically(path, b"two")
    assert [entry.name for entry in path.parent.iterdir()] == ["b.txt"]
    assert path.read_bytes() == b"two"


def test_a_file_that_is_there_is_left_alone(tmp_path):
    path = tmp_path / "b.txt"
    assert create_once(path, b"one") is True
    assert create_once(path, b"two") is False
    assert path.read_bytes() == b"one"
    assert [entry.name for entry in tmp_path.iterdir()] == ["b.txt"]


@pytest.mark.parametrize("write", [write_atomically, create_once])
def test_a_failure_leaves_nothing_behind(tmp_path, monkeypatch, write):
    def fail(*_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", fail)
    with pytest.raises(OSError, match="No space left"):
        write(tmp_path / "b.txt", b"one")
    assert list(tmp_path.iterdir()) == []
