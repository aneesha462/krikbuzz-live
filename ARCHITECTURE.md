# Krikbuzz Live architecture

## The path of a delivery

```mermaid
flowchart TD
    Sim["Simulator or admin"] --> TX["SQLite write transaction"]
    API["Authenticated API"] --> TX
    TX --> DB[("Ball log and match snapshot")]
    TX -->|Commit| Hub["Local WebSocket hub"]
    Hub -->|Ordered queue| Fans["Fans on node A"]
    DB -->|Replay| Hub
    Hub -->|Wake-up| Redis["Optional Redis pub/sub"]
    Redis --> Other["Hub on node B"]
    DB -->|Read missing sequences| Other
    Other --> FansB["Fans on node B"]
    TX -->|After commit| AI["Background AI pool"]
    AI -->|Validated patch| Hub
    AI -->|Save line| DB
```

The Python process serves static assets and the API from one origin. `aiohttp` handles HTTP and WebSockets on a single event loop. The only configured fixture is `demo`. Every match route and socket validates that ID.

The live deployment is hosted on Vexlo Cloud Starter from GitHub `main` using the root `Dockerfile`, app port 8000 and health path `/api/health`. The 26 December 2026 live check confirmed health, advancing balls and model-labelled commentary. The current deployment uses `DB_PATH=/tmp/live.sqlite`; it has not been confirmed to have a persistent volume. This means a restart or redeploy can reset SQLite state. The production fix is to attach a persistent volume, mount it at `/data`, set `DB_PATH=/data/live.sqlite`, redeploy and verify state across a restart.

### State and keys

| Table | Key | Purpose |
| --- | --- | --- |
| `matches` | `id` | Current scorecard JSON and next simulation deadline in Unix milliseconds |
| `balls` | `match_id, seq` | Ordered immutable delivery facts and resulting score, plus separately updatable commentary and source |
| `users` | `id`, unique email | Display name, salted password hash and enforced fan/admin role |
| `sessions` | Digest of opaque bearer token | User reference and seven-day expiry |
| `predictions` | `match_id, game, innings, over, user_id` | Bucket, nullable points, actual runs and cancellation flag |
| `chat` | `id` | Match, author, text and server timestamp with a user/time index |
| `summaries` | `match_id, game, innings` | Three stored highlights and their source |
| `subscriptions` | Push endpoint | Browser subscription public keys and endpoint |

The public fixture keeps its ID. Each completed T20 starts a new `gameId` on the next delivery. Both innings and all subsequent games share a single sequence. A prior game cannot collide with the next game's predictions. Historical events never need renumbering.

## Scoring and concurrency

The simulator checks a persisted deadline approximately every 50 ms. Under `BEGIN IMMEDIATE` only one writer can claim a due delivery. It updates the scorecard, inserts the next ball, settles any completed over and advances the deadline by 2,500 ms. Commit precedes all WebSocket delivery, model calls and push work. Two processes can share this deadline on the same physical SQLite volume.

- Every wide and no-ball adds one extra and consumes a sequence number. Neither advances the legal ball count. The simulator only models a one-run no-ball with no bat runs and carries the free hit through further illegal deliveries.
- With 43 legal balls, overs display as 7.1. Run rate is `runs × 6 / 43`. The decimal-looking display must never be used as a divisor. At zero legal balls the board starts at zero.
- Odd bat runs swap the batters. The sixth legal ball also swaps ends. Wickets in this simulator are bowled dismissals only. Five bowlers rotate, up to four overs each.
- The first innings ends at ten wickets or 120 legal balls. The chase can also finish on any delivery reaching the target, including an extra. Ties stand. There are no super overs, reviews, byes, rain rules or real sports data.
- Over numbers in prediction requests start at one. The UI takes the allowed tuple from `nextPrediction`. The first attempt of an over locks it, including a wide. Until that attempt, the over stays open. The last over allows a pick for the following innings or game.
- The prediction transaction reads the target while holding the same writer lock used by delivery creation. One request wins a concurrent race. A second insert hits the unique key and returns 409. The UI is never the authority.
- Bucket indices are 0, 1 and 2. The absolute difference between prediction and actual maps to 10, 3 and 0 points. A shortened final over settles when the innings ends. A later over that never started is void. Rankings aggregate non-void picks across games and show the top 100. Chat and standings persist across demo loops.

## Reconnect without a gap

```mermaid
sequenceDiagram
    participant Fan
    participant Hub
    participant DB as SQLite
    Fan->>Hub: Connect with since 42
    Hub->>DB: Read committed head
    DB-->>Hub: Head 45
    Hub->>Hub: Register live queue
    Hub->>DB: Read 43 through 45
    DB-->>Hub: Ordered replay
    Hub-->>Fan: 43 then 44
    Hub->>Hub: Queue new 46
    Hub-->>Fan: 45
    Hub-->>Fan: Drain queue starting at 46
```

`Hub.socket` drains its local cursor and registers the new client's queue without an intervening `await`. The same event loop cannot fan out between those operations. A commit from another process is observed when this hub next catches up. The writer reads bounded batches through the high-water mark before consuming the queue. It yields between batches. Only the writer sends event data to that socket.

The browser requests `view=1` for a `ready` marker after replay, then refreshes the scorecard, late commentary and chat from a bounded snapshot. It ignores duplicate balls and closes on a gap. A 256-message queue protects other fans from a stalled client. Overflow closes that client with 1013 so it can resume from its applied cursor. HTTP replay streams batches using the head at request time. A fresh browser uses `snapshot` to avoid downloading weeks of history.

### Quota-safe AI and commentary pool

The provider documentation uses NVIDIA NIM's OpenAI-compatible chat endpoint:

```dotenv
LLM_URL=https://integrate.api.nvidia.com/v1/chat/completions
LLM_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
LLM_API_KEY=<set only in hosting dashboard>
LLM_DISABLE_THINKING=1
LLM_DAILY_BUDGET=400
LLM_RPM=8
LLM_CHAT_ASK_RESERVE=250
LLM_SUMMARY_DAILY=4
```

The provider adapter uses a persistent SQLite `llm_usage` counter keyed by UTC day and priority. Defaults cap the process at 400 requests/day and 8 requests/minute. A circuit breaker opens after provider 429, 404, 5xx, timeout or invalid response, then uses exponential cooldown from 15 seconds to five minutes. Provider failures are logged once per cooldown; user text and secrets are not logged.

Production uses `nvidia/nemotron-3.5-lightning-30b-a3b`. `LLM_DISABLE_THINKING=1` sends `chat_template_kwargs.enable_thinking=false`; these short structured tasks need small token limits and low latency, so reasoning output is intentionally disabled.

Priority is chat moderation, Ask, innings summaries and commentary pool refresh. At least 250 of the 400 daily requests are reserved for chat/Ask. Commentary pool refresh is limited to the remaining budget and is spaced to respect eight requests per minute. The pool stores background batches for nine outcome labels and retries only labels still missing validated lines after provider failures or invalid responses. It uses bounded same-UTC-day retries and circuit-breaker cooldown instead of a once-per-day consumed attempt or a busy retry loop.

The first ball remains deterministic and independent of provider latency. Every stored ball selects the least-recently-used model line matching its outcome label, or a local template if the pool is empty. `commentarySource` distinguishes real model pool text from local text. Pool validation applies the same allowed-word and outcome rules used by live commentary.

Chat always performs local abuse filtering before optional model moderation. Provider failure falls back to allowing normal chat, never returns 503 for a normal message and keeps the transactional five-messages-per-ten-seconds limit. Clear Ask questions are answered directly from stored state; only ambiguous/routing cases could consume provider budget, and unsupported questions are refused by server code.

Summaries default to deterministic highlights. Model curation is capped independently to four requests per UTC day and consumes only budget left outside the chat/Ask reserve.

## Guardrails and availability

- The first ball event already includes a deterministic factual line. A background task asks the model once per outcome label for a JSON line pool, validates every line against the required word and vocabulary, and persists only valid model text. New balls select an outcome-matched pool line or a local template. Provider work never delays delivery or relabels local text as model text.
- Ask takes one stored state and the delivery matching its sequence. A conservative English allowlist produces candidate metrics. The model can confirm the metric or decline. Only server code creates the answer text, reading actual runs, wickets, names and rates. Unsupported, ambiguous and future questions are refused. Conservative routing can refuse reasonable paraphrases. A provider timeout uses the matching local metric when available.
- Moderation checks obvious abuse first, then obtains a model decision if configured. A final transactional rate check prevents concurrent accepted messages from exceeding five in ten seconds. The model sees untrusted text and has no tool access. Classification can still miss contextual abuse or reject benign messages.
- A summary uses verified candidate highlights. The model chooses three distinct valid indices. Malformed results fall back to three deterministic highlights. Commentary and summary work never delays publication of the ball.
- The API stores password hashes and only digests of random session tokens. Password hashing runs in a bounded thread pool. A role is fetched from the database for protected requests. The browser stores its bearer token locally, so script injection is a serious risk. User content is escaped, assets are served locally and a restrictive content policy is applied. A production extension should add external rate limiting, email verification, revocable device sessions and stricter origin handling.
- The service worker caches only the app shell. The last public card and 60 deliveries are saved in local storage. Offline users see a timestamp and cannot submit predictions. Private API responses are excluded from the service-worker cache.

## What breaks first at 100,000 fans?

The first pressure points are open sockets, queue memory, bandwidth and the single Python event loop. At an illustrative 4 KB per live message, 100,000 recipients need roughly 400 MB per delivery before transport overhead. At 2.5 seconds per ball that averages 160 MB/s, with a tighter burst requirement to deliver within a second. The actual size depends on the number of batters and innings. This is a capacity estimate, not a benchmark.

1. Send compact deltas and share serialized buffers. Spread sockets over several event hubs behind a WebSocket-capable load balancer. Keep queues bounded and terminate slow consumers.
2. Run a single authoritative sequencer per match. Move durable records to a partitioned database, publish committed events through an outbox and use a replayable stream for recovery. Redis pub/sub is currently only a notification path. A 350 ms database check repairs lost ball notifications. Other missed patches or chats are refreshed on reconnect.
3. Replace same-host SQLite with shared PostgreSQL for independent hosts. Batch prediction settlement, maintain a sorted leaderboard and apply global limits across instances. Coalesce or shard high-volume chat. A single chat message broadcast to every fan can dwarf the ball stream.
4. Keep model work once per delivery, queue expensive tasks, cache popular answers by sequence and metric, and track provider errors. Measure socket lag, dropped clients, replay backlog, database write latency, outgoing bytes and p99 end-to-end delay under representative traffic.

The current repository demonstrates a single-host design. It does not claim 100,000-user capacity or multi-region high availability.
