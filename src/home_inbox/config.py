"""Load and check `inbox.toml`: the names the service answers to, where things are, and the rules for sorting.

The owner edits this file by hand, so a mistake must be found when it is loaded, all of them at once, each with the
place where it is. `inbox.example.toml` shows every setting with its default value.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

HOST_NAME = re.compile(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?(:[0-9]{1,5})?")
"""What an extra host must match in full, after lower-casing: a name, or a name and a port."""

MODEL_URL = re.compile(r"http://(127\.0\.0\.1|localhost)(:[0-9]{1,5})?/*")
"""What the model's address must match in full. Only this machine: questions never leave it."""

RULE_WORD = re.compile(r"[^\s:,.]{1,40}")
"""What the word of a rule must match in full, in any language."""

IDEAS = "ideas"
READING_LIST = "reading-list"
NOTES = "notes"
DESTINATIONS = (IDEAS, READING_LIST, NOTES)
DEFAULT_PORT = 9950
DEFAULT_MODEL_URL = "http://127.0.0.1:9931"
DEFAULT_PATHS: dict[str, str] = {
    "data": "~/.local/share/home-inbox",
    "token": "~/.config/home-inbox/token",
    "notes": "~/home-inbox/notes",
    "reading_list": "~/home-inbox/reading-list.jsonl",
    "ideas": "/opt/killer-projects/ideas",
    "briefings": "~/apps/briefing/outbox",
    "queues": "~/local-ai/queues",
}


class ConfigError(ValueError):
    """The settings cannot be used. `problems` holds one text per mistake; str() joins them by lines."""

    def __init__(self, problems: list[str]) -> None:
        raise NotImplementedError


@dataclass(frozen=True)
class Rule:
    """Where things of this `kind`, or that begin with this `word`, or both, are filed. None means any.

    `to` is one of DESTINATIONS. `folder` is where the notes of this rule go; None is the folder for all notes.
    """

    to: str
    kind: str | None = None
    word: str | None = None
    folder: Path | None = None


@dataclass(frozen=True)
class Paths:
    """Where everything is. All absolute."""

    data: Path
    token: Path
    notes: Path
    reading_list: Path
    ideas: Path
    briefings: Path
    queues: Path


@dataclass(frozen=True)
class Config:
    """Checked settings. `rules` keep the order of the file."""

    port: int
    time_zone: ZoneInfo
    extra_hosts: tuple[str, ...]
    model_url: str
    paths: Paths
    rules: tuple[Rule, ...]


def parse_config(text: str, *, home: Path, folder: Path) -> Config:
    """Check the text of a settings file and return it with defaults filled in.

    The file has three optional parts: a [server] table, a [paths] table, and any number of [[rule]] tables.
    An empty text is valid: all defaults and no rules.

    [server]
      port         a whole number from 1024 to 65535; default DEFAULT_PORT
      time_zone    a name from the time zone database, such as "Asia/Kolkata"; default "UTC"
      extra_hosts  a list of names that match HOST_NAME once lower-cased; stored lower-cased; default empty
      model_url    must match MODEL_URL; stored without slashes at its end; default DEFAULT_MODEL_URL
    [paths]
      the keys of DEFAULT_PATHS, each a string that is not empty. "~" alone or "~/..." starts at `home`; any other
      relative path starts at `folder` (the folder that holds the file).
    [[rule]]
      to      required, one of DESTINATIONS
      kind    one of KINDS
      word    a string that matches RULE_WORD; stored casefolded
      folder  only when `to` is "notes": a path as in [paths]
      A rule needs a kind, a word or both. For the kinds "image" and "file", `to` must be "notes": they have no text
      that could be an idea or something to read.

    Every "must match" means the whole string. TOML's true and false are never accepted as numbers.

    Raises ConfigError with ALL problems, not only the first. Each starts with the place, then ": ":
      - text that is not TOML: one problem, "inbox: not valid TOML: <the parser's message>"
      - a key that is not listed above: "<place>: unknown key"
      - `to` is absent: "rule[0].to: missing"
      - neither kind nor word is there: "rule[0]: needs a kind or a word"
      - a value that breaks a rule: "<place>: " and what it must be, in your own words. For a destination that does
        not fit the kind the place is "rule[0].to", for a folder without "notes" it is "rule[0].folder"
    Places are "server.port", "paths.ideas", "rule[0].word" (counted from 0), "server", "paths" or "rule" when a part
    is not the right kind of table, or the bare name of an unknown top-level key. The order of problems is free. One
    mistake gives one problem: when `to` or `kind` is itself wrong or absent, nothing is said about whether they fit
    each other or the folder.
    """
    raise NotImplementedError


def load_config(path: Path, *, home: Path) -> Config:
    """Read `path` as UTF-8 and return `parse_config` of it, with `folder` the absolute folder of `path`.

    Raises ConfigError as `parse_config` does, and with one problem that starts with the path when the file cannot be
    read or is not UTF-8.
    """
    raise NotImplementedError
