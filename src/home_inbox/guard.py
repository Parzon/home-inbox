"""Decide whether a request may be answered at all: who asks, how large it is, how often.

The service listens on 127.0.0.1 behind `tailscale serve`, so every request seems to come from this machine. What
tells them apart is the name they asked for, a mark that Tailscale sets, and the token (see `tokens`).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

FUNNEL_HEADER = "tailscale-funnel-request"
"""Tailscale adds it to a request that came from the public internet through Funnel."""

MEBIBYTE = 1024 * 1024
MOST_BYTES = {
    "text": MEBIBYTE,
    "link": 16 * 1024,
    "audio": 100 * MEBIBYTE,
    "image": 50 * MEBIBYTE,
    "file": 100 * MEBIBYTE,
}
"""The largest body for each kind of item."""

MOST_QUESTION_BYTES = 16 * 1024
"""The largest body for a question."""


@dataclass(frozen=True)
class Refusal:
    """Why a request is not answered: the HTTP status, and a sentence for the JSON body."""

    status: int
    error: str


def allowed_hosts(port: int, extra_hosts: Iterable[str]) -> frozenset[str]:
    """The Host values the service answers to: "127.0.0.1:PORT", "localhost:PORT", and `extra_hosts` as they are.

    An extra host without a port means without a port: `tailscale serve` uses the standard one, which clients leave
    out.
    """
    raise NotImplementedError


def check_source(headers: Mapping[str, str], hosts: frozenset[str]) -> Refusal | None:
    """None when the request may go on, else 403 when
      - "host" is absent or not one of `hosts`. Compared as a whole, without regard to capitals: neither a longer
        name that contains an allowed one nor another port will do
      - FUNNEL_HEADER is present, whatever its value, also an empty one

    `headers` has lower-case names. A header that was sent more than once arrives as its values joined by ", ", so a
    second Host never slips through. The error says which rule was broken, in your own words, without repeating
    anything the request sent.
    """
    raise NotImplementedError


def check_size(headers: Mapping[str, str], most_bytes: int) -> Refusal | None:
    """None when the body announced by `headers` may be read, else the first of these that applies:

    411  "transfer-encoding" is present, or "content-length" is absent or not made of the digits 0 to 9 only
    413  "content-length" is more than `most_bytes`; the error says how many bytes are allowed

    A length of 0 is fine here. Leading zeros do not count, and a number with thousands of digits is too large, not an
    error. `headers` as in `check_source`.
    """
    raise NotImplementedError


class RateLimit:
    """At most `most` requests in any `seconds` seconds. May be used by several threads at once."""

    def __init__(self, most: int, seconds: float) -> None:
        """`most` is at least 1 and `seconds` more than 0."""
        raise NotImplementedError

    def take(self, now: float) -> int:
        """0 when a request at `now` may pass, which also counts it. Otherwise how long to wait, in whole seconds,
        rounded up and at least 1; such a request is not counted.

        A request may pass when fewer than `most` have passed at a time later than `now - seconds`. So the wait ends
        when the oldest of the last `most` requests is exactly `seconds` old. `now` is in seconds from a clock that
        never goes back.
        """
        raise NotImplementedError
