"""The idea box: one Markdown file per idea, exactly as Flight Deck writes and reads them.

A file looks like this. Claude or the owner changes `status` later, by hand:

    ---
    id: 20261229-003000-2cf24dba
    status: open
    created: 2026-12-29T00:30:00Z
    ---

    the text, exactly as it was sent
"""

from datetime import datetime
from pathlib import Path

STATUSES = ("open", "taken", "done", "rejected")


def save_idea(folder: Path, text: str, created: datetime) -> Path:
    """Write a new idea with the status "open" and return its path.

    The id is the UTC time of `created` and the first 8 hexadecimal digits of the SHA-256 of the text in UTF-8:
    "20261229-003000-2cf24dba". The file is the id and ".md", in `folder`, which is created if needed. Its bytes are
    exactly those shown at the top of this module: the five lines of the header, an empty line, and the text without
    any change. No newline is added at the end.

    When that file exists it is left as it is, whatever is in it: saving the same idea twice changes nothing, and the
    owner may have changed its status. `text` is not blank and can be written as UTF-8, `created` is timezone-aware.
    An OSError is passed on, and leaves no file.
    """
    raise NotImplementedError


def is_open_idea(content: bytes) -> bool:
    """Whether the content of a file is an idea that is still open.

    It is an idea when it is UTF-8, its first line is "---", and before the next line that is "---" there are an `id`
    that is not blank and a `created` time with a time zone. Each header line is "key: value", split at the first
    colon, with white space around both ignored; other keys and lines without a colon are ignored too. A line may end
    in "\\n" or "\\r\\n".

    `status` is compared without regard to capitals. An absent status, or one that is not in STATUSES, counts as
    "open": a typing mistake must not make an idea disappear.
    """
    raise NotImplementedError


def count_open_ideas(folder: Path) -> int:
    """How many files in `folder` whose name ends in ".md" are open ideas. Without a folder there are none.

    A file that disappears meanwhile does not count. Raises SourceError when the folder or a file cannot be read.
    """
    raise NotImplementedError
