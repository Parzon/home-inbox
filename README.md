# Home inbox

One private door on your own server that your iPhone and Macs can throw things into and get short answers from.

**Status:** the server side runs on one machine since 29 December 2026. The iPhone Shortcuts are written down but not tried on a phone yet. Most modules were written by a local 30B model from the contracts and tests in this repository.

## What it does
- **Send** a link, a text, a voice note, a picture or a file from the share sheet. It is checked, written to disk and confirmed with an id. Sorting comes afterwards: "idea: ..." goes to the idea box, links and "read: ..." to a reading list, everything else becomes a note.
- **Ask** a question by voice. A language model on the same server answers in a sentence or two. When it needs longer than 20 seconds, the answer is kept.
- **Hear the day:** what the night's coding queues did, the top of the briefing, open ideas.

Nothing passes through a company's server. The model has no tools, and nothing in a sent text is ever followed.

## Run it

```bash
git clone https://github.com/Parzon/home-inbox && cd home-inbox
./check                                      # needs uv (https://docs.astral.sh/uv/)
cp inbox.example.toml inbox.toml             # then edit it
uv run python -m home_inbox new-token        # shows the token once
uv run python -m home_inbox check-config
uv run python -m home_inbox serve            # http://127.0.0.1:9950
```

Reaching it from the phone needs Tailscale: `tailscale serve --bg http://127.0.0.1:9950`, never Funnel. Then build the four Shortcuts from [docs/shortcuts.md](docs/shortcuts.md).

## How it is built
Python 3.12 and its standard library. See [docs/architecture.md](docs/architecture.md); the requests are in [docs/api.md](docs/api.md), and decisions that are hard to reverse in [docs/decisions/](docs/decisions/).

## Limits
- One owner, one token. There are no users.
- A body is held in memory while it is checked: up to 100 MiB per request.
- Every record is read when the worker looks for work. That is fine for some tens of thousands of items.
- Nothing is deleted by the program, neither items nor answers.
- To send a parked item back to work, set `"state": "waiting"` and `"attempts": 0` in its record by hand.
- The disk should be encrypted before anything truly private goes in.

## Licence

MIT
