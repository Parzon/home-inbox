"""The one real door to the outside: POST JSON to an address on this machine, with a time limit.

Everything else takes it as an argument (`post: Post`), so tests replace it with a plain function.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from home_inbox.items import SourceError

MOST_REPLY_BYTES = 4 * 1024 * 1024

type Post = Callable[[str, Mapping[str, Any], float], Any]
"""post(url, payload, timeout_seconds): the parsed JSON reply; raises SourceError for every kind of failure."""


def post_json(url: str, payload: Mapping[str, Any], timeout_seconds: float) -> Any:
    """POST `payload` as JSON and return the parsed reply, never through a proxy.

    Raises SourceError for a refusal, a time-out, an HTTP error status, a reply over MOST_REPLY_BYTES and one that is
    not JSON. The message has the address and never the payload or the reply.
    """
    request = urllib.request.Request(
        url, json.dumps(payload).encode("utf-8"), {"Content-Type": "application/json"}, method="POST"
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout_seconds) as reply:
            body = reply.read(MOST_REPLY_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise SourceError(f"{url} answered {error.code}") from error
    except OSError as error:
        raise SourceError(f"{url} does not answer: {getattr(error, 'reason', error)}") from error
    if len(body) > MOST_REPLY_BYTES:
        raise SourceError(f"{url} sent more than {MOST_REPLY_BYTES} bytes")
    try:
        return json.loads(body)
    except (ValueError, RecursionError) as error:
        raise SourceError(f"{url} did not send JSON") from error
