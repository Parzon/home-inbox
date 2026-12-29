"""One item to its result: read it, transcribe it if it is a voice note, find its place and file it.

Nothing here follows what a text says. A text decides only by its first word, and only between places that the owner
has written into the settings.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from home_inbox.config import Rule
from home_inbox.items import Item

type Transcribe = Callable[[bytes, str], str]
"""transcribe(audio, content_type): the text that was spoken. Raises TemporaryError when it may work later, such as
when the GPU is busy, and PermanentError when it never will, such as for a damaged file."""


@dataclass(frozen=True)
class Places:
    """Where the results go."""

    notes: Path
    ideas: Path
    reading_list: Path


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
        raise NotImplementedError

    def process(self, item: Item) -> str:
        """File the item and return where it went: the path of the note, of the idea or of the reading list as text.

          text, link   the content as UTF-8 text
          audio        what `transcribe` makes of the content and the item's `content_type`
          image, file  has no text

        `find_route` with that text ("" for an image or a file) says where it belongs: an idea is written with
        `save_idea` for the time `received_at`, something to read with `add_to_reading_list`, a note with `file_note`
        in the route's folder or else in `places.notes`. An image or a file is always filed with `file_attachment`,
        in one of those same two folders.

        Doing it twice gives the same result and the same files.

        Raises PermanentError when the content is gone, when it should be text and is not UTF-8, when the transcript is
        blank, and when an audio item comes while `transcribe` is None. Errors of `transcribe` and an OSError are
        passed on.
        """
        raise NotImplementedError
