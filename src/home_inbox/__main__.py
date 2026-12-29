"""Command line entry point."""

import argparse
import sys
from collections.abc import Sequence

from home_inbox import __version__


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the arguments, run the command, return the exit code."""
    parser = argparse.ArgumentParser(
        prog="home_inbox",
        description="A private inbox on your own server that your iPhone and Mac can send things to and ask questions of.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
