import os

import pytest

from home_inbox.tokens import TokenError, hash_token, is_right_token, load_token_hash, new_token, save_token

GOOD = "zZ9-_" * 8 + "abc"


def test_a_token_asks_for_enough_randomness():
    asked = []

    def random_bytes(size):
        asked.append(size)
        return b"\xff" * size

    assert new_token(random_bytes) == "_" * 42 + "8"
    assert asked == [32]


def test_the_known_hash_of_a_known_text():
    assert hash_token("abc") == "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert hash_token("\ud800").startswith("sha256:")


def test_neither_file_nor_error_shows_the_token(tmp_path):
    path = tmp_path / "token"
    save_token(path, GOOD, replace=False)
    assert GOOD not in path.read_text()
    with pytest.raises(TokenError) as caught:
        save_token(path, GOOD, replace=False)
    assert GOOD not in str(caught.value)
    assert [entry.name for entry in tmp_path.iterdir()] == ["token"]


def test_a_new_file_is_never_open_to_others(tmp_path):
    before = os.umask(0)
    try:
        save_token(tmp_path / "token", GOOD, replace=True)
    finally:
        os.umask(before)
    assert (tmp_path / "token").stat().st_mode & 0o077 == 0


def test_replacing_makes_the_permissions_right_again(tmp_path):
    path = tmp_path / "token"
    path.write_text("old")
    path.chmod(0o644)
    save_token(path, GOOD, replace=True)
    assert load_token_hash(path) == hash_token(GOOD)


@pytest.mark.parametrize("mode", [0o604, 0o620, 0o610, 0o777])
def test_any_permission_for_others_is_too_much(tmp_path, mode):
    path = tmp_path / "token"
    save_token(path, GOOD, replace=False)
    path.chmod(mode)
    with pytest.raises(TokenError, match="chmod 600"):
        load_token_hash(path)


def test_a_file_that_only_the_owner_may_read(tmp_path):
    path = tmp_path / "token"
    save_token(path, GOOD, replace=False)
    path.chmod(0o400)
    assert load_token_hash(path) == hash_token(GOOD)


def test_links_and_folders_are_refused(tmp_path):
    real = tmp_path / "real"
    save_token(real, GOOD, replace=False)
    (tmp_path / "link").symlink_to(real)
    (tmp_path / "folder").mkdir(mode=0o700)
    for name in ("link", "folder"):
        with pytest.raises(TokenError) as caught:
            load_token_hash(tmp_path / name)
        assert str(tmp_path / name) in str(caught.value)


def test_a_worktree_is_a_repository_too(tmp_path):
    path = tmp_path / "a" / "token"
    save_token(path, GOOD, replace=False)
    (tmp_path / ".git").write_text("gitdir: /elsewhere\n")
    with pytest.raises(TokenError):
        load_token_hash(path)
    with pytest.raises(TokenError):
        save_token(path, GOOD, replace=True)


@pytest.mark.parametrize("content", [b"", b"sha256:", b"sha256:" + b"A" * 64, b"\xff" * 71, b"0" * 64])
def test_content_that_is_no_hash(tmp_path, content):
    path = tmp_path / "token"
    path.write_bytes(content)
    path.chmod(0o600)
    with pytest.raises(TokenError) as caught:
        load_token_hash(path)
    assert str(path) in str(caught.value)


def test_white_space_around_the_hash_does_not_matter(tmp_path):
    path = tmp_path / "token"
    path.write_text(f"\n  {hash_token(GOOD)}\r\n")
    path.chmod(0o600)
    assert load_token_hash(path) == hash_token(GOOD)


@pytest.mark.parametrize(
    "value",
    [
        f"Bearer {GOOD}, Bearer {GOOD}",
        f"Bearer{GOOD}",
        f"Bearer {GOOD.lower()}",
        f"Bearer {GOOD} x",
        "Bearer ",
        "Bearer  ",
        f"Token {GOOD}",
        f"Bearer {hash_token(GOOD)}",
    ],
)
def test_values_that_are_nearly_right(value):
    assert is_right_token(value, hash_token(GOOD)) is False


def test_hashes_are_compared_in_constant_time(monkeypatch):
    import hmac

    calls = []
    real = hmac.compare_digest
    monkeypatch.setattr(hmac, "compare_digest", lambda one, two: calls.append(1) or real(one, two))
    monkeypatch.setattr("home_inbox.tokens.compare_digest", hmac.compare_digest, raising=False)
    assert is_right_token(f"Bearer {GOOD}", hash_token(GOOD))
    assert calls
