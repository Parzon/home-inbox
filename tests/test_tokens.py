import hashlib

import pytest

from home_inbox.tokens import TokenError, hash_token, is_right_token, load_token_hash, new_token, save_token

TOKEN = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"


def test_a_token_is_random_text_for_a_header():
    assert new_token(lambda size: bytes(range(size))) == TOKEN
    assert len(new_token()) == 43
    assert new_token() != new_token()


def test_only_the_hash_is_stored_and_only_for_the_owner(tmp_path):
    path = tmp_path / "config" / "token"
    save_token(path, TOKEN, replace=False)
    assert path.read_text() == f"sha256:{hashlib.sha256(TOKEN.encode()).hexdigest()}\n"
    assert path.stat().st_mode & 0o777 == 0o600
    assert load_token_hash(path) == hash_token(TOKEN)


def test_a_token_in_use_is_not_replaced_by_accident(tmp_path):
    path = tmp_path / "token"
    save_token(path, TOKEN, replace=False)
    with pytest.raises(TokenError, match="token"):
        save_token(path, "another", replace=False)
    assert load_token_hash(path) == hash_token(TOKEN)
    save_token(path, "another", replace=True)
    assert load_token_hash(path) == hash_token("another")


def test_never_inside_a_repository(tmp_path):
    (tmp_path / ".git").mkdir()
    path = tmp_path / "deep" / "token"
    with pytest.raises(TokenError):
        save_token(path, TOKEN, replace=True)
    assert not path.exists()


def test_a_file_that_others_can_read_is_refused(tmp_path):
    path = tmp_path / "token"
    save_token(path, TOKEN, replace=False)
    path.chmod(0o640)
    with pytest.raises(TokenError, match="chmod 600") as caught:
        load_token_hash(path)
    assert str(path) in str(caught.value)


def test_no_file_yet(tmp_path):
    with pytest.raises(TokenError, match="new-token"):
        load_token_hash(tmp_path / "token")


def test_a_file_with_something_else_in_it(tmp_path):
    path = tmp_path / "token"
    path.write_text(TOKEN)
    path.chmod(0o600)
    with pytest.raises(TokenError) as caught:
        load_token_hash(path)
    assert TOKEN not in str(caught.value)


@pytest.mark.parametrize("value", [f"Bearer {TOKEN}", f"bearer  {TOKEN}", f" BEARER {TOKEN} "])
def test_the_right_token(value):
    assert is_right_token(value, hash_token(TOKEN))


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "Bearer",
        TOKEN,
        f"Basic {TOKEN}",
        f"Bearer {TOKEN}x",
        f"Bearer {TOKEN[:-1]}",
        "Bearer é\udc80",
    ],
)
def test_a_wrong_token(value):
    assert not is_right_token(value, hash_token(TOKEN))
