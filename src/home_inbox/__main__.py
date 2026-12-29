"""Command line entry point, and the one place where all parts are put together.

    python -m home_inbox serve         run the inbox until it is stopped
    python -m home_inbox work-once     work through the saved items once
    python -m home_inbox new-token     make the token for the phone and show it once
    python -m home_inbox check-config  say whether the settings and the token can be used

All take --config PATH; the default is "inbox.toml" in the current folder. Exit codes: 0 all is well, 1 the service
cannot start or the work failed, 2 the command line, the settings or the token are wrong.
"""

import argparse
import logging
import random
import signal
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from home_inbox import __version__
from home_inbox.config import Config, ConfigError, load_config
from home_inbox.desk import AnswerDesk
from home_inbox.guard import RateLimit, allowed_hosts
from home_inbox.ideas import count_open_ideas
from home_inbox.items import NOT_CONFIGURED, PARKED
from home_inbox.model import ask_model
from home_inbox.outside import Post, post_json
from home_inbox.processing import Places, Processor, Transcribe
from home_inbox.sources import read_briefing, read_queues
from home_inbox.store import Saved, Store
from home_inbox.today import DaySources, InboxNews, compose_today
from home_inbox.tokens import TokenError, load_token_hash, new_token, save_token
from home_inbox.transcriber import make_transcribe
from home_inbox.web import ADDRESS, Parts, make_server
from home_inbox.worker import AnotherWorkerError, WorkReport, run_worker, work_once

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

ASK_WAIT_SECONDS = 18.0
"""How long POST /ask waits for the model. The phone must hear something within 20 seconds."""

MODEL_TIMEOUT_SECONDS = 600.0
MOST_REQUESTS = 60
REQUESTS_WITHIN_SECONDS = 60.0

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Service:
    """The parts that the commands use, put together."""

    store: Store
    processor: Processor
    desk: AnswerDesk
    day: DaySources
    config: Config

    def work(self) -> WorkReport:
        """One round of `work_once` with the present time, random jitter and the lock "worker.lock" in `paths.data`."""
        return work_once(
            self.store,
            self.processor.process,
            self.processor.missing_engine,
            now=_now,
            jitter=random.random,
            lock_path=self.config.paths.data / "worker.lock",
        )

    def today(self) -> str:
        """`compose_today` for the present time in the settings' time zone."""
        return compose_today(self.day, now=_now(), time_zone=self.config.time_zone)


def assemble(config: Config, *, post: Post, transcribe: Transcribe | None = None) -> Service:
    """Give every part what it needs from `config`. Reads and writes nothing yet.

    Items are kept in "items" and answers in "answers", both in `paths.data`. The desk asks the model at
    `config.model_url` with MODEL_TIMEOUT_SECONDS. The day counts parked and not-configured items in the store.
    Voice notes go to `transcribe`, or else to the program in the settings when there is one.
    """
    store = Store(config.paths.data / "items")
    paths = config.paths
    if transcribe is None and config.transcribe:
        transcribe = make_transcribe(config.transcribe)

    def count_stuck() -> InboxNews:
        states = [item.state for item in store.items()]
        return InboxNews(states.count(PARKED), states.count(NOT_CONFIGURED))

    return Service(
        store=store,
        processor=Processor(
            config.rules,
            Places(paths.notes, paths.ideas, paths.reading_list, paths.recordings),
            store.read_body,
            transcribe,
        ),
        desk=AnswerDesk(
            paths.data / "answers",
            lambda question: ask_model(
                question, post=post, url=config.model_url, timeout_seconds=MODEL_TIMEOUT_SECONDS
            ),
            now=_now,
        ),
        day=DaySources(
            queues=lambda: read_queues(paths.queues, config.time_zone),
            briefing=lambda today: read_briefing(paths.briefings, today),
            open_ideas=lambda: count_open_ideas(paths.ideas),
            inbox=count_stuck,
        ),
        config=config,
    )


def serve(
    config: Config,
    stop: threading.Event,
    *,
    token_hash: str,
    post: Post,
    transcribe: Transcribe | None = None,
) -> int:
    """Run the web part and the worker until `stop` is set, then return EXIT_OK.

    Starts the server on `config.port` and the worker (`Service.work` in `run_worker`), each in a thread of its own,
    and logs the address at the level INFO. A new item wakes the worker, so it is worked on at once and not after the
    pause; one that was known already does not. POST /ask waits ASK_WAIT_SECONDS. At most MOST_REQUESTS requests within
    REQUESTS_WITHIN_SECONDS.

    When `stop` is set, no more requests are taken and the worker finishes the item it is working on. Returns within a
    second when there is nothing to finish.

    Returns EXIT_FAILED, with one line on standard error that says why, when the port is taken. Nothing is left running
    then, and the worker has not been started.
    """
    service = assemble(config, post=post, transcribe=transcribe)
    wake = threading.Event()

    def save(kind: str, content: bytes, name: str, content_type: str) -> Saved:
        saved = service.store.save(kind, content, now=_now(), name=name, content_type=content_type)
        if saved.is_new:
            wake.set()
        return saved

    parts = Parts(
        save=save,
        ask=lambda question: service.desk.ask(question, ASK_WAIT_SECONDS),
        find_reply=service.desk.find,
        today=service.today,
        hosts=allowed_hosts(config.port, config.extra_hosts),
        token_hash=token_hash,
        limit=RateLimit(MOST_REQUESTS, REQUESTS_WITHIN_SECONDS),
        clock=time.monotonic,
    )
    try:
        server = make_server(parts, config.port)
    except OSError as error:
        print(f"cannot listen on {ADDRESS}:{config.port}: {error.strerror}", file=sys.stderr)
        return EXIT_FAILED
    web_thread = threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True, name="web")
    worker_thread = threading.Thread(
        target=run_worker, args=(service.work, stop, wake), daemon=True, name="worker"
    )
    web_thread.start()
    worker_thread.start()
    log.info("the inbox is at http://%s:%d", ADDRESS, config.port)
    stop.wait()
    wake.set()
    server.shutdown()
    server.server_close()
    web_thread.join()
    worker_thread.join()
    return EXIT_OK


def main(argv: Sequence[str] | None = None, *, post: Post = post_json) -> int:
    """Parse the arguments, run the command, return the exit code.

    Without a command, print the help and return EXIT_OK. A wrong command line ends in SystemExit with code 2, as
    argparse does.

    Every command loads the settings first, with the user's home folder. On ConfigError each problem is printed on a
    line of its own on standard error and the result is EXIT_USAGE. A TokenError is printed there too, with EXIT_USAGE.

      check-config  loads the token file too, and prints "PATH: ok, N rules"
      new-token     makes a token, saves its hash at `paths.token` and prints the token as the only line on standard
                    output. A hint about what to do with it goes to standard error. With --replace an existing token
                    is replaced; without it that is a TokenError, and no token is printed
      work-once     does not need a token. Prints "done 3, retried 1, parked 0, not configured 2". When another worker
                    is running it prints one line about that instead and returns EXIT_OK, because the work is being done.
                    An OSError is printed on standard error, with EXIT_FAILED
      serve         `serve` with the hash from `load_token_hash`, with logging at the level INFO, until SIGTERM or SIGINT
    """
    arguments = _parser().parse_args(argv)
    if arguments.command is None:
        _parser().print_help()
        return EXIT_OK
    try:
        config = load_config(arguments.config, home=Path.home())
        if arguments.command == "new-token":
            return _make_token(config, replace=arguments.replace)
        if arguments.command == "work-once":
            return _work(config, post)
        token_hash = load_token_hash(config.paths.token)
    except (ConfigError, TokenError) as error:
        print(error, file=sys.stderr)
        return EXIT_USAGE
    if arguments.command == "check-config":
        print(f"{arguments.config}: ok, {len(config.rules)} rules")
        return EXIT_OK
    return _serve_until_signal(config, token_hash, post)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="home_inbox",
        description="A private inbox on your own server that your iPhone and Mac can send things to and ask questions of.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")
    for name, summary in (
        ("serve", "run the inbox until it is stopped"),
        ("work-once", "work through the saved items once"),
        ("new-token", "make the token for the phone and show it once"),
        ("check-config", "say whether the settings and the token can be used"),
    ):
        command = commands.add_parser(name, help=summary, description=summary)
        command.add_argument("--config", type=Path, default=Path("inbox.toml"), help="the settings file")
        if name == "new-token":
            command.add_argument("--replace", action="store_true", help="replace the token that is in use")
    return parser


def _make_token(config: Config, *, replace: bool) -> int:
    token = new_token()
    save_token(config.paths.token, token, replace=replace)
    print(token)
    print(
        "Put this into the Shortcuts now; it is not shown again. Restart the service if it is running.",
        file=sys.stderr,
    )
    return EXIT_OK


def _work(config: Config, post: Post) -> int:
    try:
        report = assemble(config, post=post).work()
    except AnotherWorkerError:
        print("another worker is running, nothing to do here")
        return EXIT_OK
    except OSError as error:
        print(f"the work failed: {error}", file=sys.stderr)
        return EXIT_FAILED
    print(
        f"done {report.done}, retried {report.retried}, parked {report.parked}, "
        f"not configured {report.not_configured}"
    )
    return EXIT_OK


def _serve_until_signal(config: Config, token_hash: str, post: Post) -> int:
    logging.basicConfig(level=logging.INFO)
    stop = threading.Event()
    before = {
        number: signal.signal(number, lambda *_: stop.set()) for number in (signal.SIGTERM, signal.SIGINT)
    }
    try:
        return serve(config, stop, token_hash=token_hash, post=post)
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def _now() -> datetime:
    return datetime.now(UTC)


if __name__ == "__main__":
    sys.exit(main())
