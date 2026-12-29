"""The one token: make it, keep only its hash, and compare in constant time.

The token itself is shown once and never stored, so whoever reads the file learns nothing that opens the door. A
plain SHA-256 is enough because the token is 256 random bits: there is no dictionary to try.
"""

import base64
import hashlib
import hmac
import os
import re
import secrets
import stat
from collections.abc import Callable
from pathlib import Path

from home_inbox.files import create_once, write_atomically

TOKEN_BYTES = 32
TOKEN_HASH = re.compile(r"sha256:[0-9a-f]{64}")
"""What a token file holds, followed by one newline."""

_AUTHORIZATION = re.compile(r"Bearer +(\S+)", re.IGNORECASE)


class TokenError(Exception):
    """The token file cannot be used or written. str() says why and what to do, and never holds what is in it."""


def new_token(random_bytes: Callable[[int], bytes] = secrets.token_bytes) -> str:
    """TOKEN_BYTES random bytes in URL-safe base64 without "=" at the end: 43 letters, digits, "-" and "_"."""
    return base64.urlsafe_b64encode(random_bytes(TOKEN_BYTES)).rstrip(b"=").decode("ascii")


def hash_token(token: str) -> str:
    """The text "sha256:" and the SHA-256 of the token's UTF-8 bytes in lower-case hexadecimal.

    Never raises: text that cannot be UTF-8 (half of a surrogate pair) gets the hash of some other text.
    """
    return "sha256:" + hashlib.sha256(token.encode("utf-8", errors="replace")).hexdigest()


def save_token(path: Path, token: str, *, replace: bool) -> None:
    """Write `hash_token(token)` and a newline to `path`, atomically, readable for the owner only.

    Raises TokenError, and writes nothing, when `path` is inside a git repository (its folder or one above it holds an
    entry called ".git"), when something is there already and `replace` is false, and when it cannot be written.
    """
    if _inside_git_repository(path):
        raise TokenError(f"{path}: inside a git repository; choose a folder outside it")
    content = (hash_token(token) + "\n").encode("utf-8")
    if replace:
        try:
            write_atomically(path, content)
        except OSError as error:
            raise TokenError(f"{path}: cannot write the token file") from error
        return
    try:
        written = create_once(path, content)
    except OSError as error:
        raise TokenError(f"{path}: cannot write the token file") from error
    if not written:
        raise TokenError(f"{path}: a token file is already there; use replace=True to replace it")


def load_token_hash(path: Path) -> str:
    """The hash that `save_token` wrote, without the newline.

    Raises TokenError, always with the path in it, when
      - there is no file: the message has the word "new-token", the command that makes one
      - it is a symbolic link or not a regular file
      - the group or others have any permission on it: the message has "chmod 600"
      - it is inside a git repository, as in `save_token`
      - it cannot be read, or holds anything but one TOKEN_HASH, with or without white space around it
    """
    try:
        info = os.lstat(path)
    except FileNotFoundError as error:
        raise TokenError(f"{path}: no token file; run new-token to make one") from error
    except OSError as error:
        raise TokenError(f"{path}: cannot be used") from error
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise TokenError(f"{path}: not a regular file")
    if info.st_mode & 0o077:
        raise TokenError(f"{path}: readable by the group or others; run chmod 600 on it")
    if _inside_git_repository(path):
        raise TokenError(f"{path}: inside a git repository; choose a folder outside it")
    try:
        content = path.read_bytes()
    except OSError as error:
        raise TokenError(f"{path}: cannot be read") from error
    return _token_hash_from_content(path, content)


def is_right_token(authorization: str | None, expected_hash: str) -> bool:
    """Whether the value of an Authorization header carries the token with this hash. Never raises.

    The value is the word "Bearer" in any mix of capitals, one or more spaces, and the token exactly. White space
    around the whole value is ignored. None, another scheme and a header that was sent twice (two values joined by a
    comma) are false. Hashes are compared with `hmac.compare_digest`, so the time says nothing about the token.
    """
    if not isinstance(authorization, str) or not isinstance(expected_hash, str):
        return False
    value = authorization.strip()
    if not value or "," in value:
        return False
    match = _AUTHORIZATION.fullmatch(value)
    if match is None:
        return False
    try:
        return hmac.compare_digest(hash_token(match.group(1)), expected_hash)
    except TypeError:
        return False


def _inside_git_repository(path: Path) -> bool:
    folder = path.absolute().parent
    while True:
        if os.path.lexists(folder / ".git"):
            return True
        if folder.parent == folder:
            return False
        folder = folder.parent


def _token_hash_from_content(path: Path, content: bytes) -> str:
    try:
        text = content.strip().decode("utf-8")
    except UnicodeDecodeError as error:
        raise TokenError(f"{path}: does not hold a token hash") from error
    if TOKEN_HASH.fullmatch(text) is None:
        raise TokenError(f"{path}: does not hold a token hash")
    return text
