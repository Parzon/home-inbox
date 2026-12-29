"""The items that were sent: one body and one record for each, in one folder. The only writer of these files.

`ID.body` holds the content and `ID.json` the record as `item_to_json` writes it. The body is written first and the
record last, both with `write_atomically`, so a record that is there always has its whole body, and a cut in the middle leaves nothing that is listed.
"""

import hashlib
import logging
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from home_inbox.files import write_atomically
from home_inbox.items import ITEM_ID, KINDS, WAITING, Item, item_from_json, item_to_json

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
        self._folder = folder
        self._lock = threading.Lock()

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
        if kind not in KINDS:
            raise ValueError(f"unknown kind: {kind}")
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError(f"a time without a time zone: {now.isoformat()}")
        received_at = now.astimezone(UTC).replace(microsecond=0)
        digest = hashlib.sha256(kind.encode("utf-8") + b"\n" + content).hexdigest()
        with self._lock:
            duplicate = self._find_duplicate(kind, digest, received_at)
            if duplicate is not None:
                return Saved(duplicate, False)
            item = Item(
                id=f"{received_at.strftime('%Y%m%d-%H%M%S')}-{digest[:12]}",
                kind=kind,
                received_at=received_at,
                digest=digest,
                size=len(content),
                name=name,
                content_type=content_type,
                state=WAITING,
            )
            write_atomically(self._body_path(item.id), content)
            write_atomically(self._record_path(item.id), item_to_json(item))
            return Saved(item, True)

    def get(self, item_id: str) -> Item | None:
        """The item with this id. None when there is none, when its record is damaged or holds another id, and for
        anything that does not match ITEM_ID, such as "../x"."""
        if not ITEM_ID.fullmatch(item_id):
            return None
        with self._lock:
            return self._load_record(self._record_path(item_id), item_id)

    def read_body(self, item_id: str) -> bytes:
        """The content of an item. Raises KeyError when there is no such item (as in `get`) or its body is gone; any
        other failure to read is an OSError."""
        if not ITEM_ID.fullmatch(item_id):
            raise KeyError(item_id)
        with self._lock:
            if self._load_record(self._record_path(item_id), item_id) is None:
                raise KeyError(item_id)
            try:
                return self._body_path(item_id).read_bytes()
            except FileNotFoundError as error:
                raise KeyError(item_id) from error

    def items(self) -> tuple[Item, ...]:
        """Every item, oldest `received_at` first, then by id. Without a folder there are none.

        Only files named ID.json count. A record that is damaged, or that holds another id than its name says, is left
        out and logged as a warning with its file name: one bad file must not hide the others. An OSError while
        listing the folder is passed on.
        """
        with self._lock:
            return self._all_items()

    def update(self, item: Item) -> None:
        """Replace the record of an item that is there, atomically. The body does not change.

        Raises KeyError when there is no such item (as in `get`), and passes on an OSError; then the old record stays.
        """
        with self._lock:
            if (
                not ITEM_ID.fullmatch(item.id)
                or self._load_record(self._record_path(item.id), item.id) is None
            ):
                raise KeyError(item.id)
            write_atomically(self._record_path(item.id), item_to_json(item))

    def _record_path(self, item_id: str) -> Path:
        return self._folder / f"{item_id}.json"

    def _body_path(self, item_id: str) -> Path:
        return self._folder / f"{item_id}.body"

    def _load_record(self, path: Path, item_id: str) -> Item | None:
        try:
            content = path.read_bytes()
        except FileNotFoundError:
            return None
        try:
            item = item_from_json(content)
        except ValueError:
            log.warning("damaged record %s", path.name)
            return None
        if item.id != item_id:
            log.warning("record %s holds another id", path.name)
            return None
        return item

    def _record_files(self) -> list[Path]:
        try:
            entries = list(self._folder.iterdir())
        except FileNotFoundError:
            return []
        return [path for path in entries if path.name.endswith(".json") and ITEM_ID.fullmatch(path.name[:-5])]

    def _all_items(self) -> tuple[Item, ...]:
        loaded: list[Item] = []
        for path in self._record_files():
            item = self._load_record(path, path.name[:-5])
            if item is not None:
                loaded.append(item)
        loaded.sort(key=lambda item: (item.received_at, item.id))
        return tuple(loaded)

    def _find_duplicate(self, kind: str, digest: str, received_at: datetime) -> Item | None:
        candidates: list[Item] = []
        for path in self._record_files():
            if not path.name[:-5].endswith(digest[:12]):
                continue
            item = self._load_record(path, path.name[:-5])
            if item is None or item.kind != kind or item.digest != digest:
                continue
            if abs(item.received_at - received_at) > SAME_ITEM_FOR:
                continue
            candidates.append(item)
        if not candidates:
            return None
        candidates.sort(key=lambda item: (item.received_at, item.id))
        return candidates[0]
