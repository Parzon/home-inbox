"""Put a thing where the owner finds it: a note, a note with an attachment, a line in the reading list.

Every name follows from the item, so doing it again finds what is there and leaves it alone. This module is the only
one that writes the reading list.
"""

from pathlib import Path

from home_inbox.items import Item

ENDINGS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/heic": ".heic",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
    "application/zip": ".zip",
    "text/plain": ".txt",
    "text/csv": ".csv",
}
"""The ending of a file by its content type."""

KNOWN_ENDINGS = frozenset(
    {*ENDINGS.values(), ".jpeg", ".tiff", ".md", ".docx", ".xlsx", ".pptx", ".epub", ".mov", ".mp4"}
)
"""The endings that may be taken from a client's file name."""


def ending_for(item: Item) -> str:
    """The ending of the file for an attachment, never a text that the client chose.

    From ENDINGS by the item's content type, without regard to capitals and ignoring anything from the first ";" on
    and white space around it. Otherwise the ending of its name (the last "." and what follows, in lower case) when
    that is in KNOWN_ENDINGS. Otherwise ".bin".
    """
    raise NotImplementedError


def file_note(folder: Path, item: Item, text: str, *, attachment: str = "") -> Path:
    """Write a note for `item` and return its path: FOLDER/YYYY-MM/ID.md, by the UTC month of `received_at`.

        ---
        id: 20261229-003000-0123456789ab
        kind: file
        received: 2026-12-29T00:30:00Z
        name: "report.pdf"
        file: 20261229-003000-0123456789ab.pdf
        ---

        the text

    The line `name` is there only when the item has a name, written as a JSON string with its characters as they are
    (json.dumps with ensure_ascii=False). The line `file` is there only when `attachment`, the name of a file in the
    same folder, is not "". After the closing line come an empty line, the text without white space around it, and one
    newline; when the text is blank, the file ends with the newline after the closing line.

    Missing folders are created. A note that exists is left as it is, because the owner may have changed it. An
    OSError is passed on, and leaves no note.
    """
    raise NotImplementedError


def file_attachment(folder: Path, item: Item, content: bytes) -> Path:
    """Write `content` to FOLDER/YYYY-MM/ID with the ending of `ending_for`, then its note, with an empty text, as
    `file_note` does. Returns the path of the note.

    The note comes last, so a note never names a file that is not there. Files that exist are left as they are.
    """
    raise NotImplementedError


def first_link(text: str) -> str | None:
    """The first web link in `text`, or None.

    It starts with "http://" or "https://" in any mix of capitals, goes on to the next white space and has at least
    one character after the slashes. Then the characters . , ; : ! ? " ' > are removed from its end, as often as they
    are there, and ")" too when the link has no "(" in it. If nothing is left after the slashes, it was no link, and
    the search goes on.
    """
    raise NotImplementedError


def add_to_reading_list(path: Path, item: Item, text: str) -> None:
    """Add one line for `item` to the reading list at `path`, unless a line with its id is there: then the
    file is not touched.

    The file has one JSON object per line, for The Briefing to read:

        {"id": "20261229-003000-0123456789ab", "added": "2026-12-29T00:30:00Z", "url": "https://a.example/x", "text": "A page"}

    `added` is `received_at`. For a link, `text` is its address: `url` is that text and "text" is the item's name. For
    every other kind `url` is the `first_link` of the text, or null, and "text" is the text itself.
    Characters other than ASCII are written as they are.

    The file is replaced as a whole, so a cut leaves the old list or the new one. Everything that is in it stays byte
    for byte and in order, also lines that are not JSON or not UTF-8; only a missing newline at its end is added. A
    missing file or folder is created. An OSError is passed on, and leaves the old list.
    """
    raise NotImplementedError
