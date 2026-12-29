# Architecture

Four zoom levels (the C4 model). Stop reading when you know enough. Every diagram must be true today; parts that are planned and not built say so.

## Level 1: Context
One person carries an iPhone and uses Macs; at home there is a Linux server with a local language model. Home Inbox is the one private door between them: things go in by a tap or by voice, and short answers come back.

```mermaid
flowchart LR
  owner([Owner, on an iPhone or a Mac])
  inbox[Home inbox]
  model[Local language model]
  ideas[Idea box]
  briefing[Morning briefing]
  queues[Overnight coding queues]
  notes[Notes]

  owner -->|sends text, links, voice, pictures, files| inbox
  owner -->|asks a question, asks for the day| inbox
  inbox -->|question, no tools| model
  inbox -->|files| ideas
  inbox -->|files| notes
  inbox -->|"adds to the reading list; reads the titles"| briefing
  inbox -->|reads progress| queues
```

What it is not: it never reaches into a phone (the phone pushes, the server never pulls), it never runs anything a sent text asks for, and it is not on the public internet.

## Level 2: Containers

```mermaid
flowchart TB
  shortcut["Four iPhone Shortcuts"]
  proxy["tailscale serve (HTTPS, inside the tailnet, never Funnel)"]
  service["Inbox service (Python, 127.0.0.1:9950)"]
  token[("token file: only the SHA-256 of the token")]
  config[("inbox.toml: names, paths, rules")]
  items[("data/items: one body and one JSON record per item")]
  answers[("data/answers: one JSON file per question")]
  llm["llama.cpp server, 127.0.0.1:9931"]
  ideas[("ideas/*.md")]
  reading[("reading-list.jsonl")]
  notes[("notes/YYYY-MM/")]
  queues[("nightshift queue folders")]
  outbox[("briefing outbox folders")]

  shortcut -->|"HTTPS, Authorization: Bearer"| proxy
  proxy -->|HTTP| service
  service -->|reads| token & config
  service -->|"writes, flushes, then answers 202"| items
  service -->|writes| answers
  service -->|"POST /v1/chat/completions"| llm
  service -->|"creates, never changes"| ideas & notes
  service -->|adds a line| reading
  service -->|reads| queues & outbox & ideas
```

| Container | Technology | Runs as | Lost if it dies |
|---|---|---|---|
| Shortcuts | Built by hand, see [shortcuts.md](shortcuts.md) | On the phone | Nothing |
| Inbox service | Python 3.12, standard library only | One process: web threads and one worker thread | Nothing that got a 202. A question in progress has to be asked again |
| Items | Two files per item | A folder, mode 0700 | The things that were sent |
| Answers | One small file per question | A folder | Late answers |
| Token file | `sha256:` and 64 hexadecimal digits, mode 0600 | A file outside every repository | The phone is refused until a new token is made |
| Settings | TOML, edited by the owner | A file | The service does not start, and says why |

The service listens on 127.0.0.1 only. Publishing it with `tailscale serve` is a step for the owner; this repository never does it.

## Level 3: Components

```mermaid
flowchart TB
  main["__main__"] --> web & worker & processing & desk & today & config & tokens
  web --> guard & tokens & intake
  web -->|types and errors| store & desk
  worker --> store
  processing --> router & filing & ideas
  router -->|Rule| config
  filing --> files
  store & desk & ideas & tokens --> files
  today --> sources & speech
  model --> speech
  model -->|type Post| outside
  main --> model & sources & outside & transcriber
  transcriber -->|type Transcribe| processing
  config & store & processing & worker & filing & desk & sources & ideas & model & outside --> items
```

| Module | One job | Needs | Pure? |
|---|---|---|---|
| `items` | The `Item` type, its kinds and states, the errors a step can end with, times as text | | yes |
| `files` | Write a file so that it is complete or absent, also after a power cut | | no |
| `outside` | The one real door to the outside: POST JSON to a local address with a time limit | `items` | no |
| `config` | Load and check `inbox.toml` | `items` | yes, given the text |
| `tokens` | Make a token, keep only its hash, compare in constant time | `files` | takes a source of randomness |
| `guard` | Who may ask, how large, how often | | yes, given the time |
| `intake` | Turn the body of a request into checked content, or say what is wrong with it | | yes |
| `store` | The only writer of items: save once, list, change a record | `files`, `items` | writes files |
| `router` | Kind and leading word to a destination | `config` | yes |
| `ideas` | The idea file, exactly as Flight Deck writes and reads it; count the open ones | `files`, `items` | writes files |
| `filing` | Notes, attachments and the reading list, each safe to do twice | `files`, `items` | writes files |
| `processing` | One item to its result: text, transcript or attachment, routed and filed | `router`, `filing`, `ideas`, `items`, `config` | takes functions |
| `transcriber` | A voice note to text, by a program on this machine | `items`, `processing` | no |
| `worker` | Which item is next, one worker at a time, when to retry, when to give up | `store`, `items` | takes functions |
| `speech` | Text made fit to be read aloud | | yes |
| `model` | One question to the language model, one short answer | `speech`, `outside`, `items` | takes a `post` function |
| `desk` | Wait for an answer until a deadline, finish it in the background, keep it | `files`, `items` | takes functions |
| `sources` | What the night queues did, what the briefing found | `items` | reads files |
| `today` | The day as a few sentences, whatever is missing | `sources`, `speech` | takes functions |
| `web` | HTTP: paths, statuses, the server on 127.0.0.1 | `guard`, `tokens`, `intake`, `store`, `desk` | takes functions |
| `__main__` | Command line: `serve`, `work-once`, `new-token`, `check-config`; the one place that puts the parts together | all of the above | no |

## Level 4: Code

**The record is the commit.** An item is `ID.body` and `ID.json`. The body is written and flushed first, the record last; only records are listed. A cut before the record leaves a body that nobody sees, and the phone never got its 202, so it sends again.

**The id carries the duplicate check.** `20261229-003000-0123456789ab` is the UTC time of arrival and the first 12 digits of the SHA-256 of kind and content. The same content is found by the end of a file name, without a database, and counts as the same item for 24 hours.

**An item's life**
```mermaid
stateDiagram-v2
  [*] --> waiting: 202
  waiting --> done: filed
  waiting --> waiting: temporary failure, longer delay
  waiting --> parked: permanent failure, or 10 attempts
  waiting --> not_configured: no engine for this kind
  not_configured --> waiting: the engine is there
  parked --> waiting: the owner, by hand
```
The attempt is counted and the next time is set *before* the work begins. An item that kills the process therefore runs out of attempts like any other instead of killing it for ever.

**Doing it twice.** Every result has a name that follows from the item: the note and the attachment from its id, the idea from its time and text, the line in the reading list from its id. A file that exists is left alone, because the owner may have changed it since.

**A deadline that is not a time limit.** `POST /ask` waits 18 seconds for a thread that goes on without it. The question is on disk as "thinking" before the thread starts. After a restart no thread belongs to it, and `GET /answers/ID` says so instead of "thinking" for ever.

## Across all levels
- **Where state lives.** Items: `store`. Answers: `desk`. The reading list: `filing`. The token file: `tokens`. Each has one writer. The worker's lock is `data/worker.lock`.
- **What comes in from outside.** Requests pass `guard` (host, Funnel, size, rate), `tokens` and `intake` before anything is written. Names from the client are kept to be shown and never become a path. Text that was sent goes to files or to a model without tools; nothing in it is ever followed. Titles from the briefing are web text: they are cleaned before they are read aloud.
- **What a client learns.** Without the token: "ok" from `/health`, and refusals. With it: no traceback, no path.
- **What is logged.** Ids, kinds, sizes, durations and reasons. Never content, names, questions, answers or tokens.
- **When the power goes.** What got a 202 is on disk, flushed. The worker continues with the items that are not done. Leftover bodies and temporary files cost space and nothing else.
