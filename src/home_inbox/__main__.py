"""Command line entry point, and the one place where all parts are put together.

    python -m home_inbox serve         run the inbox until it is stopped
    python -m home_inbox work-once     work through the saved items once
    python -m home_inbox new-token     make the token for the phone and show it once
    python -m home_inbox check-config  say whether the settings and the token can be used

All take --config PATH; the default is "inbox.toml" in the current folder. Exit codes: 0 all is well, 1 the service
cannot start or the work failed, 2 the command line, the settings or the token are wrong.
"""

import logging
import sys
import threading
from collections.abc import Sequence
from dataclasses import dataclass

from home_inbox.config import Config
from home_inbox.desk import AnswerDesk
from home_inbox.outside import Post, post_json
from home_inbox.processing import Processor, Transcribe
from home_inbox.store import Store
from home_inbox.today import DaySources
from home_inbox.worker import WorkReport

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
        raise NotImplementedError

    def today(self) -> str:
        """`compose_today` for the present time in the settings' time zone."""
        raise NotImplementedError


def assemble(config: Config, *, post: Post, transcribe: Transcribe | None = None) -> Service:
    """Give every part what it needs from `config`. Reads and writes nothing yet.

    Items are kept in "items" and answers in "answers", both in `paths.data`. The desk asks the model at
    `config.model_url` with MODEL_TIMEOUT_SECONDS. The day counts parked and not-configured items in the store.
    """
    raise NotImplementedError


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
    raise NotImplementedError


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
    raise NotImplementedError


if __name__ == "__main__":
    sys.exit(main())
