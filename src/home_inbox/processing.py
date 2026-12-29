"""One item to its result: read it, transcribe it if it is a voice note, find its place and file it.

Nothing here follows what a text says. A text decides only by its first word, and only between places that the owner
has written into the settings.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from home_inbox.config import IDEAS, READING_LIST, Rule
from home_inbox.filing import add_to_reading_list, file_attachment, file_note, file_recording
from home_inbox.ideas import save_idea
from home_inbox.items import Item, PermanentError
from home_inbox.router import find_route

type Transcribe = Callable[[bytes, str], str]
"""transcribe(audio, content_type): the text that was spoken. Raises TemporaryError when it may work later, such as
when the GPU is busy, and PermanentError when it never will, such as for a damaged file."""


@dataclass(frozen=True)
class Places:
    """Where the results go."""

    notes: Path
    ideas: Path
    reading_list: Path
    recordings: Path = Path("recordings")


@dataclass(frozen=True)
class Processor:
    """Turns items into results.

    read_body(id)  as Store.read_body: the content, KeyError when it is gone
    transcribe     None while no transcription engine is set up
    """

    rules: Sequence[Rule]
    places: Places
    read_body: Callable[[str], bytes]
    transcribe: Transcribe | None = None

    def missing_engine(self, item: Item) -> str | None:
        """What has to be set up before this item can be worked on, in words for the owner, or None when nothing is
        missing. Only the kind "audio" needs something, and only while `transcribe` is None. Reads and writes nothing.
        """
        if item.kind == "audio" and self.transcribe is None:
            return "no transcription engine is set up"
        return None

    def process(self, item: Item) -> str:
        """File the item and return where it went: the path of the note, of the idea or of the reading list as text.

          text, link   the content as UTF-8 text
          audio        what `transcribe` makes of the content and the item's `content_type`
          image, file  has no text
          recording    has no text, goes to `places.recordings` by `file_recording`, and no rule changes that

        `find_route` with that text ("" for an image or a file) says where it belongs: an idea is written with
        `save_idea` for the time `received_at`, something to read with `add_to_reading_list`, a note with `file_note`
        in the route's folder or else in `places.notes`. An image or a file is always filed with `file_attachment`,
        in one of those same two folders.

        Doing it twice gives the same result and the same files.

        Raises PermanentError when the content is gone, when it should be text and is not UTF-8, when the transcript is
        blank, and when an audio item comes while `transcribe` is None. Errors of `transcribe` and an OSError are
        passed on.
        """
        content = self._read_body(item)
        if item.kind == "recording":
            return str(file_recording(self.places.recordings, item, content))
        route = find_route(self.rules, item.kind, self._text_of(item, content))
        if item.kind in ("image", "file"):
            return str(file_attachment(route.folder or self.places.notes, item, content))
        if route.to == IDEAS:
            return str(save_idea(self.places.ideas, route.text, item.received_at))
        if route.to == READING_LIST:
            add_to_reading_list(self.places.reading_list, item, route.text)
            return str(self.places.reading_list)
        return str(file_note(route.folder or self.places.notes, item, route.text))

    def _read_body(self, item: Item) -> bytes:
        try:
            return self.read_body(item.id)
        except KeyError as error:
            raise PermanentError("the content is gone") from error

    def _text_of(self, item: Item, content: bytes) -> str:
        if item.kind in ("text", "link"):
            try:
                return content.decode("utf-8")
            except UnicodeDecodeError as error:
                raise PermanentError("the content is not UTF-8") from error
        if item.kind == "audio":
            if self.transcribe is None:
                raise PermanentError("no transcription engine is set up")
            text = self.transcribe(content, item.content_type)
            if not text.strip():
                raise PermanentError("the transcript is blank")
            return text
        if item.kind in ("image", "file"):
            return ""
        raise PermanentError(f"unknown kind: {item.kind}")
