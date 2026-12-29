# The API

For the person who builds a Shortcut or a script. The service answers on `http://127.0.0.1:9950`; from other devices through `https://MACHINE.TAILNET.ts.net`, the address `tailscale serve` gives it. That name must be in `extra_hosts` in `inbox.toml`.

## Every request
- `Authorization: Bearer TOKEN` on everything except `GET /health`. The token comes from `python -m home_inbox new-token`, which shows it once.
- A POST needs a `Content-Length` (every normal client sends it). Chunked bodies are refused.
- At most 60 requests a minute with the right token.
- Errors are JSON: `{"error": "a sentence"}`.

| Status | Meaning |
|---|---|
| 400 | The body makes no sense; the error says why |
| 401 | No token, or a wrong one. The answer has `WWW-Authenticate: Bearer` |
| 403 | The address is not one of the allowed names, or the request came through Funnel |
| 404 | No such path, kind or answer |
| 405 | The path exists for another method; `Allow` names it |
| 408 | The body stopped arriving |
| 411 | No `Content-Length` |
| 413 | Too large |
| 429 | Too many requests; `Retry-After` says how many seconds to wait |
| 500 | A fault on the server, such as a full disk. **Nothing was saved**, send it again |
| 503 | Two questions are already being answered |

They are checked in this order: 403, `/health`, 401, 429, 404, 405, 411, 413, and then the body. Without the token, every path other than `/health` gives 401, whether or not it exists.

## Send something: `POST /in/KIND`

| Kind | Body | Largest |
|---|---|---|
| `text` | JSON `{"text": "idea: a lamp that follows the sun"}` | 1 MiB |
| `link` | JSON `{"url": "https://site.example/article", "name": "Its title"}`, `name` may be left out | 16 KiB |
| `audio` | The file itself, a voice note: it becomes text | 100 MiB |
| `recording` | The file itself, a meeting or a call: it is only kept, nothing is transcribed | 100 MiB |
| `image` | The file itself | 50 MiB |
| `file` | The file itself | 100 MiB |

`?name=report.pdf` (percent-encoded) gives anything a name. It is kept to be shown; it is never used as a path. For a link, the `name` in the body wins.

```
202 {"id": "20261229-003000-0123456789ab", "state": "waiting", "new": true}
```
202 means: complete, on disk and flushed. The work happens afterwards. The same kind and content again within 24 hours gives the same id and `"new": false`, so sending twice is safe.

## Ask something: `POST /ask`
Body: JSON `{"question": "Why is the sky blue?"}`, at most 2,000 characters.

```
200 {"id": "20261229-003000-a1b2c3d4e5f6", "state": "ready", "text": "Because air scatters blue light more than red."}
202 {"id": "20261229-003000-a1b2c3d4e5f6", "state": "thinking", "text": "I am still thinking. Ask me again in a moment."}
200 {"id": "20261229-003000-a1b2c3d4e5f6", "state": "failed", "text": "I cannot reach the model right now. Please ask again later."}
```
It answers within 20 seconds. `text` can always be read aloud. After "thinking", the answer is kept under its id.

## Fetch a late answer: `GET /answers/ID`
200 with the same object as above, in the state it has now. 404 for an id that does not exist.

## The day: `GET /today`
200 with plain text, UTF-8, made to be read aloud:

```
Good morning. It is Tuesday, 29 December.
Night queues: garden, 12 of 12 tasks done. kitchen, 5 of 9 tasks done, 2 blocked.
Briefing from yesterday: A small tutor. Lamps that listen. The price of memory.
Ideas: 4 open.
Inbox: 1 parked, 2 waiting for a transcription engine.
```
A source that cannot be read is "not available"; the rest is still there. The last line is only there when it has something to say.

## Is it alive: `GET /health`
200 with `ok`, without a token and without details.
