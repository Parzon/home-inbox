# Rules for coding agents in this repository

The global house rules apply (names, tests, errors, safe to run twice). This file adds what is specific here.

- The one check is `./check`. `./check lint` runs without the tests.
- Python 3.12. Runtime dependencies: none yet. Adding one needs a reason in the commit.
- Code lives in `src/home_inbox/`, tests in `tests/`.
- Never edit, delete or skip tests.
- The docstrings are the contracts. `docs/api.md` says the same for a client; when they differ, the docstring of `web.answer` is right.
- Finished, do not change: `items.py`, `files.py`, `outside.py`. They also show the style.
- Write files only with `files.write_atomically` and `files.create_once`.
- Never log content, names, questions, answers or tokens. Never use a name from a client in a path.
- Tests use temporary folders, fixed times and plain functions. No test needs the network, a model or a real token.
