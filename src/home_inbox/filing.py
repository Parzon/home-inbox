"""Put a thing where the owner finds it: a note, a note with an attachment, a line in the reading list.

Every name follows from the item, so doing it again finds what is there and leaves it alone. This module is the only
one that writes the reading list.
"""

import json
import re
from pathlib import Path

from home_inbox.files import create_once, write_atomically
from home_inbox.items import Item, iso_time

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
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/m4a": ".m4a",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
}
"""The ending of a file by its content type."""

KNOWN_ENDINGS = frozenset(
    {
        *ENDINGS.values(),
        ".jpeg",
        ".tiff",
        ".md",
        ".docx",
        ".xlsx",
        ".pptx",
        ".epub",
        ".mov",
        ".mp4",
        ".aac",
        ".caf",
    }
)
"""The endings that may be taken from a client's file name."""


def ending_for(item: Item) -> str:
    """The ending of the file for an attachment, never a text that the client chose.

    From ENDINGS by the item's content type, without regard to capitals and ignoring anything from the first ";" on
    and white space around it. Otherwise the ending of its name (the last "." and what follows, in lower case) when
    that is in KNOWN_ENDINGS. Otherwise ".bin".
    """
    content_type = item.content_type.split(";", 1)[0].strip().lower()
    if content_type in ENDINGS:
        return ENDINGS[content_type]
    return _ending_from_name(item.name)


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
    lines = ["---", f"id: {item.id}", f"kind: {item.kind}", f"received: {iso_time(item.received_at)}"]
    if item.name:
        lines.append(f"name: {json.dumps(item.name, ensure_ascii=False)}")
    if attachment:
        lines.append(f"file: {attachment}")
    lines.append("---")
    header = "\n".join(lines) + "\n"
    body = text.strip()
    content = header if not body else f"{header}\n{body}\n"
    path = _month_folder(folder, item) / f"{item.id}.md"
    create_once(path, content.encode("utf-8"))
    return path


def file_attachment(folder: Path, item: Item, content: bytes) -> Path:
    """Write `content` to FOLDER/YYYY-MM/ID with the ending of `ending_for`, then its note, with an empty text, as
    `file_note` does. Returns the path of the note.

    The note comes last, so a note never names a file that is not there. Files that exist are left as they are.
    """
    attachment = f"{item.id}{ending_for(item)}"
    create_once(_month_folder(folder, item) / attachment, content)
    return file_note(folder, item, "", attachment=attachment)


def file_recording(folder: Path, item: Item, content: bytes) -> Path:
    """Put a recording at "FOLDER/YYYY-MM/ID.m4a" (the ending as in `ending_for`) and return the path. No note is made,
    and nothing is done when the file is there already."""
    path = _month_folder(folder, item) / f"{item.id}{ending_for(item)}"
    create_once(path, content)
    return path


def first_link(text: str) -> str | None:
    """The first web link in `text`, or None.

    It starts with "http://" or "https://" in any mix of capitals, goes on to the next white space and has at least
    one character after the slashes. Then the characters . , ; : ! ? " ' > are removed from its end, as often as they
    are there, and ")" too when the link has no "(" in it. If nothing is left after the slashes, it was no link, and
    the search goes on.
    """
    for match in _LINK_PATTERN.finditer(text):
        candidate = _trim_link(match.group(0))
        if len(candidate) > len(match.group(1)):
            return candidate
    return None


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
    try:
        existing = path.read_bytes()
    except FileNotFoundError:
        existing = b""
    if _has_id(existing, item.id):
        return
    content = existing
    if content and not content.endswith(b"\n"):
        content += b"\n"
    write_atomically(path, content + _reading_line(item, text))


_LINK_PATTERN = re.compile(r"(?i)(https?://)\S*")


def _ending_from_name(name: str) -> str:
    if "." not in name:
        return ".bin"
    ending = "." + name.rsplit(".", 1)[1].lower()
    return ending if ending in KNOWN_ENDINGS else ".bin"


def _month_folder(folder: Path, item: Item) -> Path:
    return folder / iso_time(item.received_at)[:7]


def _trim_link(candidate: str) -> str:
    while candidate and (candidate[-1] in ".,;:!?\"'>" or (candidate[-1] == ")" and "(" not in candidate)):
        candidate = candidate[:-1]
    return candidate


def _has_id(existing: bytes, item_id: str) -> bool:
    for raw_line in existing.split(b"\n"):
        try:
            parsed = json.loads(raw_line.decode("utf-8"))
        except (ValueError, RecursionError):
            continue
        if isinstance(parsed, dict) and parsed.get("id") == item_id:
            return True
    return False


def _reading_line(item: Item, text: str) -> bytes:
    if item.kind == "link":
        url: str | None = text
        entry_text = item.name
    else:
        url = first_link(text)
        entry_text = text
    record: dict[str, str | None] = {
        "id": item.id,
        "added": iso_time(item.received_at),
        "url": url,
        "text": entry_text,
    }
    return (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
