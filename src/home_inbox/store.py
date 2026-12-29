"""The items that were sent: one body and one record for each, in one folder. The only writer of these files.

`ID.body` holds the content and `ID.json` the record as `item_to_json` writes it. The body is written first and the
record last, both with `write_atomically`, so a record that is there always has its whole body, and a cut in the middle leaves nothing that is listed.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from home_inbox.items import Item

SAME_ITEM_FOR = timedelta(hours=24)
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Saved:
    """The item that holds what was sent, and whether this call made it."""

    item: Item
    is_new: bool


class Store:
    """The folder of items. May be used by several threads at once."""

    def __init__(self, folder: Path) -> None:
        """`folder` is created when the first item is saved, not before."""
        raise NotImplementedError

    def save(
        self, kind: str, content: bytes, *, now: datetime, name: str = "", content_type: str = ""
    ) -> Saved:
        """Keep `content` and return its item, once both files are flushed to the disk.

        When an item with the same kind and the same content was received within SAME_ITEM_FOR of `now` (the limit
        included), that item is returned with `is_new` false and nothing is written: also when its name or content
        type differ, when it is done already, when another run of the program saved it, and when two threads save at
        the same moment.

        A new item has `received_at` = `now` in UTC to the second and the state "waiting". Its `digest` is the SHA-256,
        in lower-case hexadecimal, of the kind in UTF-8, one newline and the content. Its id is the UTC time and the
        first 12 digits of the digest: "20261229-003000-0123456789ab". Nothing of `name` gets into a file name.

        `kind` is one of KINDS and `now` is timezone-aware. An OSError while writing is passed on; then no new item is
        listed.
        """
        raise NotImplementedError

    def get(self, item_id: str) -> Item | None:
        """The item with this id. None when there is none, when its record is damaged or holds another id, and for
        anything that does not match ITEM_ID, such as "../x"."""
        raise NotImplementedError

    def read_body(self, item_id: str) -> bytes:
        """The content of an item. Raises KeyError when there is no such item (as in `get`) or its body is gone; any
        other failure to read is an OSError."""
        raise NotImplementedError

    def items(self) -> tuple[Item, ...]:
        """Every item, oldest `received_at` first, then by id. Without a folder there are none.

        Only files named ID.json count. A record that is damaged, or that holds another id than its name says, is left
        out and logged as a warning with its file name: one bad file must not hide the others. An OSError while
        listing the folder is passed on.
        """
        raise NotImplementedError

    def update(self, item: Item) -> None:
        """Replace the record of an item that is there, atomically. The body does not change.

        Raises KeyError when there is no such item (as in `get`), and passes on an OSError; then the old record stays.
        """
        raise NotImplementedError
