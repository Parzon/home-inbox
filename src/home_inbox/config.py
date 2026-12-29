"""Load and check `inbox.toml`: the names the service answers to, where things are, and the rules for sorting.

The owner edits this file by hand, so a mistake must be found when it is loaded, all of them at once, each with the
place where it is. `inbox.example.toml` shows every setting with its default value.
"""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from home_inbox.items import KINDS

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
    "recordings": "~/home-inbox/recordings",
}


class ConfigError(ValueError):
    """The settings cannot be used. `problems` holds one text per mistake; str() joins them by lines."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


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
    recordings: Path = Path("recordings")


@dataclass(frozen=True)
class Config:
    """Checked settings. `rules` keep the order of the file. `transcribe` is a program with its arguments, see
    `transcriber`; empty means that voice notes wait.
    """

    port: int
    time_zone: ZoneInfo
    extra_hosts: tuple[str, ...]
    model_url: str
    paths: Paths
    rules: tuple[Rule, ...]
    transcribe: tuple[str, ...] = ()


def _resolve_path(value: str, *, home: Path, folder: Path) -> Path:
    if value == "~":
        return home
    if value.startswith("~/"):
        return home / value[2:]
    path = Path(value)
    if path.is_absolute():
        return path
    return folder / path


def _check_path(value: Any, place: str, problems: list[str], *, home: Path, folder: Path) -> Path | None:
    if not isinstance(value, str) or value == "":
        problems.append(f"{place}: must be a non-empty string")
        return None
    return _resolve_path(value, home=home, folder=folder)


def _paths_from_values(values: dict[str, Path]) -> Paths:
    return Paths(
        data=values["data"],
        token=values["token"],
        notes=values["notes"],
        reading_list=values["reading_list"],
        ideas=values["ideas"],
        briefings=values["briefings"],
        queues=values["queues"],
        recordings=values["recordings"],
    )


def _check_port(value: Any, problems: list[str]) -> int:
    if type(value) is not int or not 1024 <= value <= 65535:
        problems.append("server.port: must be a whole number from 1024 to 65535")
        return DEFAULT_PORT
    return value


def _check_time_zone(value: Any, problems: list[str]) -> ZoneInfo:
    if not isinstance(value, str):
        problems.append("server.time_zone: must be a time zone name")
        return ZoneInfo("UTC")
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        problems.append("server.time_zone: not a known time zone")
        return ZoneInfo("UTC")


def _check_extra_hosts(value: Any, problems: list[str]) -> tuple[str, ...]:
    if not isinstance(value, list):
        problems.append("server.extra_hosts: must be a list of host names")
        return ()
    hosts: list[str] = []
    for entry in value:
        if not isinstance(entry, str):
            problems.append("server.extra_hosts: each host must be a name")
            continue
        lowered = entry.lower()
        if not HOST_NAME.fullmatch(lowered):
            problems.append("server.extra_hosts: each host must be a name or a name and a port")
            continue
        hosts.append(lowered)
    return tuple(hosts)


def _check_model_url(value: Any, problems: list[str]) -> str:
    if not isinstance(value, str) or not MODEL_URL.fullmatch(value):
        problems.append("server.model_url: must be an http address on this machine")
        return DEFAULT_MODEL_URL
    return value.rstrip("/")


def _parse_server(raw: Any, problems: list[str]) -> tuple[int, ZoneInfo, tuple[str, ...], str]:
    if not isinstance(raw, dict):
        problems.append("server: must be a table")
        return DEFAULT_PORT, ZoneInfo("UTC"), (), DEFAULT_MODEL_URL
    for key in raw:
        if key not in ("port", "time_zone", "extra_hosts", "model_url"):
            problems.append(f"server.{key}: unknown key")
    port = DEFAULT_PORT
    if "port" in raw:
        port = _check_port(raw["port"], problems)
    time_zone = ZoneInfo("UTC")
    if "time_zone" in raw:
        time_zone = _check_time_zone(raw["time_zone"], problems)
    extra_hosts: tuple[str, ...] = ()
    if "extra_hosts" in raw:
        extra_hosts = _check_extra_hosts(raw["extra_hosts"], problems)
    model_url = DEFAULT_MODEL_URL
    if "model_url" in raw:
        model_url = _check_model_url(raw["model_url"], problems)
    return port, time_zone, extra_hosts, model_url


def _parse_paths(raw: Any, problems: list[str], *, home: Path, folder: Path) -> Paths:
    values: dict[str, Path] = {
        key: _resolve_path(value, home=home, folder=folder) for key, value in DEFAULT_PATHS.items()
    }
    if not isinstance(raw, dict):
        problems.append("paths: must be a table")
        return _paths_from_values(values)
    for key in raw:
        if key not in DEFAULT_PATHS:
            problems.append(f"paths.{key}: unknown key")
    for key, value in raw.items():
        if key not in DEFAULT_PATHS:
            continue
        resolved = _check_path(value, f"paths.{key}", problems, home=home, folder=folder)
        if resolved is not None:
            values[key] = resolved
    return _paths_from_values(values)


def _check_rule_to(raw: dict[str, Any], index: int, problems: list[str]) -> tuple[str, bool]:
    if "to" not in raw:
        problems.append(f"rule[{index}].to: missing")
        return "notes", False
    value = raw["to"]
    if not isinstance(value, str) or value not in DESTINATIONS:
        problems.append(f"rule[{index}].to: must be one of: {', '.join(DESTINATIONS)}")
        return "notes", False
    return value, True


def _check_rule_kind(raw: dict[str, Any], index: int, problems: list[str]) -> tuple[str | None, bool]:
    if "kind" not in raw:
        return None, False
    value = raw["kind"]
    if not isinstance(value, str) or value not in KINDS:
        problems.append(f"rule[{index}].kind: must be one of: {', '.join(KINDS)}")
        return None, False
    return value, True


def _check_rule_word(raw: dict[str, Any], index: int, problems: list[str]) -> str | None:
    if "word" not in raw:
        return None
    value = raw["word"]
    if not isinstance(value, str) or not RULE_WORD.fullmatch(value):
        problems.append(f"rule[{index}].word: must be one word without spaces, colons, commas or full stops")
        return None
    return value.casefold()


def _check_rule_folder(
    raw: dict[str, Any],
    index: int,
    problems: list[str],
    *,
    to: str,
    to_is_valid: bool,
    home: Path,
    folder: Path,
) -> Path | None:
    if "folder" not in raw:
        return None
    resolved = _check_path(raw["folder"], f"rule[{index}].folder", problems, home=home, folder=folder)
    if resolved is None:
        return None
    if to_is_valid and to != "notes":
        problems.append(f'rule[{index}].folder: only allowed when to is "notes"')
        return None
    return resolved


def _parse_rule(raw: dict[str, Any], index: int, problems: list[str], *, home: Path, folder: Path) -> Rule:
    for key in raw:
        if key not in ("to", "kind", "word", "folder"):
            problems.append(f"rule[{index}].{key}: unknown key")
    to, to_is_valid = _check_rule_to(raw, index, problems)
    kind, kind_is_valid = _check_rule_kind(raw, index, problems)
    word = _check_rule_word(raw, index, problems)
    if "kind" not in raw and "word" not in raw:
        problems.append(f"rule[{index}]: needs a kind or a word")
    folder_path = _check_rule_folder(
        raw, index, problems, to=to, to_is_valid=to_is_valid, home=home, folder=folder
    )
    if kind_is_valid and kind in ("image", "file") and to_is_valid and to != "notes":
        problems.append(f'rule[{index}].to: kind "{kind}" can only go to "notes"')
    return Rule(to=to, kind=kind, word=word, folder=folder_path)


def _parse_rules(raw: Any, problems: list[str], *, home: Path, folder: Path) -> tuple[Rule, ...]:
    if not isinstance(raw, list) or any(not isinstance(item, dict) for item in raw):
        problems.append("rule: must be a list of tables")
        return ()
    return tuple(
        _parse_rule(item, index, problems, home=home, folder=folder) for index, item in enumerate(raw)
    )


def _parse_speech(raw: Any, problems: list[str], *, home: Path, folder: Path) -> tuple[str, ...]:
    if not isinstance(raw, dict):
        problems.append("speech: must be a table")
        return ()
    problems.extend(f"speech.{key}: unknown key" for key in raw if key != "transcribe")
    if "transcribe" not in raw:
        return ()
    command = raw["transcribe"]
    if not isinstance(command, list) or not command or any(not isinstance(x, str) or not x for x in command):
        problems.append("speech.transcribe: must be a list of non-empty strings, the program first")
        return ()
    return (str(_resolve_path(command[0], home=home, folder=folder)), *command[1:])


def parse_config(text: str, *, home: Path, folder: Path) -> Config:
    """Check the text of a settings file and return it with defaults filled in.

    The file has four optional parts: the tables [server], [paths] and [speech], and any number of [[rule]] tables.
    An empty text is valid: all defaults and no rules.

    [server]
      port         a whole number from 1024 to 65535; default DEFAULT_PORT
      time_zone    a name from the time zone database, such as "Asia/Kolkata"; default "UTC"
      extra_hosts  a list of names that match HOST_NAME once lower-cased; stored lower-cased; default empty
      model_url    must match MODEL_URL; stored without slashes at its end; default DEFAULT_MODEL_URL
    [paths]
      the keys of DEFAULT_PATHS, each a string that is not empty. "~" alone or "~/..." starts at `home`; any other
      relative path starts at `folder` (the folder that holds the file).
    [speech]
      transcribe   a list of non-empty strings: the program, a path as in [paths], then its arguments; default empty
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
    try:
        data = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError) as error:
        raise ConfigError([f"inbox: not valid TOML: {error}"]) from error
    problems: list[str] = []
    for key in data:
        if key not in ("server", "paths", "speech", "rule"):
            problems.append(f"{key}: unknown key")
    port, time_zone, extra_hosts, model_url = _parse_server(data.get("server", {}), problems)
    paths = _parse_paths(data.get("paths", {}), problems, home=home, folder=folder)
    rules: tuple[Rule, ...] = ()
    if "rule" in data:
        rules = _parse_rules(data["rule"], problems, home=home, folder=folder)
    transcribe = _parse_speech(data.get("speech", {}), problems, home=home, folder=folder)
    if problems:
        raise ConfigError(problems)
    return Config(
        port=port,
        time_zone=time_zone,
        extra_hosts=extra_hosts,
        model_url=model_url,
        paths=paths,
        rules=rules,
        transcribe=transcribe,
    )


def load_config(path: Path, *, home: Path) -> Config:
    """Read `path` as UTF-8 and return `parse_config` of it, with `folder` the absolute folder of `path`.

    Raises ConfigError as `parse_config` does, and with one problem that starts with the path when the file cannot be
    read or is not UTF-8.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError([f"{path}: cannot be read: {error}"]) from error
    return parse_config(text, home=home, folder=path.resolve().parent)
