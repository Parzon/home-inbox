"""The one token: make it, keep only its hash, and compare in constant time.

The token itself is shown once and never stored, so whoever reads the file learns nothing that opens the door. A
plain SHA-256 is enough because the token is 256 random bits: there is no dictionary to try.
"""

import re
import secrets
from collections.abc import Callable
from pathlib import Path

TOKEN_BYTES = 32
TOKEN_HASH = re.compile(r"sha256:[0-9a-f]{64}")
"""What a token file holds, followed by one newline."""


class TokenError(Exception):
    """The token file cannot be used or written. str() says why and what to do, and never holds what is in it."""


def new_token(random_bytes: Callable[[int], bytes] = secrets.token_bytes) -> str:
    """TOKEN_BYTES random bytes in URL-safe base64 without "=" at the end: 43 letters, digits, "-" and "_"."""
    raise NotImplementedError


def hash_token(token: str) -> str:
    """The text "sha256:" and the SHA-256 of the token's UTF-8 bytes in lower-case hexadecimal.

    Never raises: text that cannot be UTF-8 (half of a surrogate pair) gets the hash of some other text.
    """
    raise NotImplementedError


def save_token(path: Path, token: str, *, replace: bool) -> None:
    """Write `hash_token(token)` and a newline to `path`, atomically, readable for the owner only.

    Raises TokenError, and writes nothing, when `path` is inside a git repository (its folder or one above it holds an
    entry called ".git"), when something is there already and `replace` is false, and when it cannot be written.
    """
    raise NotImplementedError


def load_token_hash(path: Path) -> str:
    """The hash that `save_token` wrote, without the newline.

    Raises TokenError, always with the path in it, when
      - there is no file: the message has the word "new-token", the command that makes one
      - it is a symbolic link or not a regular file
      - the group or others have any permission on it: the message has "chmod 600"
      - it is inside a git repository, as in `save_token`
      - it cannot be read, or holds anything but one TOKEN_HASH, with or without white space around it
    """
    raise NotImplementedError


def is_right_token(authorization: str | None, expected_hash: str) -> bool:
    """Whether the value of an Authorization header carries the token with this hash. Never raises.

    The value is the word "Bearer" in any mix of capitals, one or more spaces, and the token exactly. White space
    around the whole value is ignored. None, another scheme and a header that was sent twice (two values joined by a
    comma) are false. Hashes are compared with `hmac.compare_digest`, so the time says nothing about the token.
    """
    raise NotImplementedError
