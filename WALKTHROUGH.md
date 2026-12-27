# Prepare for the 20-minute walkthrough

Run the app and practice tracing one ball, one prediction and one question in the source. You should be able to explain each change and its trade-offs in your own words. Keep your actual AI usage visible. Only confirm the submission declaration once it is true.

## First five minutes

1. Open the match in two windows. Read the score and current-over markers aloud. Open Scorecard to compare the batter runs plus extras against the total.
2. In `krikbuzz/server.py` start at `Service.simulator` and follow `step`. In `store.py` find `tick`, `_append` and `transaction`. In `game.py` read `advance`.
3. Explain why one delivery is one row. If 42 legal balls have been bowled and the next ball is wide, the over display stays at 7.0. The next sequence still increases by one. The total and extras both increase by one.
4. In `web/app.js` follow `receive` into `draw`. In `web/views.js` find `renderScore` and `renderFeed`. Explain the difference between a ball event and a late commentary patch.

## Minutes 5–9 · Disconnect and replay

Run `python -m scripts.check_live`. While it runs, open `krikbuzz/hub.py`. Identify the cursor, high-water mark, queue and single writer.

**What if a fan disconnects at 42 and the server is at 45 when they return?**

The browser sends `since=42`. The server registers a live queue while its local head is 45. It replays 43, 44 and 45 from SQLite. If 46 arrives before replay finishes, the writer sends it only after 45. The browser skips duplicates and reconnects if the next sequence is missing.

**Why use both HTTP and WebSocket?**

HTTP provides initial state, explicit history and authenticated writes. A socket keeps a connection open so the server can send updates immediately. Both replay paths read the same ordered records. The browser refreshes the bounded snapshot after reconnect for non-ball state such as chat.

**What if a socket is slow?**

Its own queue absorbs a short delay. When the queue fills the server closes that client so it can resume from storage. Other clients do not wait on it.

## Minutes 9–13 · Picks, roles and chat

Make a prediction and wait for a full over to finish. Open Predictions and Leaderboard. Try a second pick for the same over in a local test. Trace `Store.predict` and the primary key in `krikbuzz/schema.sql`.

- At 5 runs the correct bucket is `0-5`. At 6 it is `6-10`. At 11 it is `11+`.
- If the actual total is 11, the three picks earn 0, 3 and 10 respectively.
- A pick and the first ball compete for the same SQLite write lock. Once the delivery wins, a later pick sees the new target and returns 409.
- A request cannot grant itself the admin role. Signup inserts a fan. `actor` resolves the bearer token to a live session and fetches the role from the database.
- For chat, two checks surround the asynchronous moderator. The final rate check and insert run inside one write transaction. Simultaneous messages cannot all pass an outdated count.

## Minutes 13–17 · AI and guardrails

Ask **Who’s the top scorer?** Compare the response against the scorecard at the same sequence. Ask **Who will win tomorrow?** and explain the refusal. Read `question_keys`, `Language.answer` and `facts` in `krikbuzz/ai.py`.

Clear Ask questions answer directly from stored match data and do not consume provider quota. Server code formats names and numbers. Unsupported or ambiguous questions are refused. If routing is used, the model can only choose a known metric and cannot invent a response; the client never shows raw model prose as a statistic.

Per-ball NVIDIA NIM calls are intentionally removed. Production uses `nvidia/nemotron-3.5-lightning-30b-a3b` and disables reasoning with `LLM_DISABLE_THINKING=1` for short structured tasks, small token limits and strict latency. A background pool refresh requests up to 12 validated lines for each of nine outcome labels and retries missing labels without repeating labels already filled. A ball selects one matching stored line or a local template. This makes `commentarySource: "model"` truthful and keeps provider latency off the live feed. The persistent daily counter, RPM limiter and circuit-breaker cooldown prevent quota or retry storms.

On 26 December 2026, the live deployment passed health, ball advancement, fan signup, prediction, chat, 422 abuse moderation, 403 fan simulation, grounded Ask, unsupported Ask refusal and leaderboard checks. Live snapshots also contained recent balls with `commentarySource:"model"`.

Chat first uses deterministic abuse filtering. It then uses AI moderation only when budget and circuit-breaker rules allow. HTTP 429 or provider failure does not block normal chat or return 503; the local policy remains authoritative and the same server-side five-in-ten-seconds limit still applies.

Run `python -m unittest tests.test_ai -v` to inspect controlled cases. Show a real provider check separately if one is configured. Explain the difference between successful adapter tests, model quality and availability.

## Minutes 17–20 · Scale and limitations

At 100,000 fans, start with the number of sockets, network egress and the amount of work on one event loop. Estimate the bytes per ball times connected fans. Explain how chat traffic changes that estimate. Describe the backpressure policy, independent gateways, a single sequencer per match, persistent event recovery, compact deltas and a shared database.

Name an actual limit. The supplied two-node Compose setup shares one host's SQLite volume. Redis announces changes. Two separate containers with independent disks cannot use this configuration reliably. Discuss how a shared database and an outbox would address that.

The current Vexlo deployment uses `/tmp/live.sqlite`, not a confirmed persistent volume. A restart or redeploy can erase the sequence, users, predictions, chat, leaderboard and commentary pool. The fix is to attach a persistent volume, mount it at `/data`, set `DB_PATH=/data/live.sqlite`, redeploy and prove sequence and user persistence across restart.

## Before locking the links

- Open the repository while signed out. Confirm all source, docs, the environment example and the license are present. Check the full history for secrets.
- Open the deployed HTTPS origin incognito. Verify the score changes for at least two overs, then test a reconnect, a pick, a chat message, a refusal and a legitimate question.
- Run the 50-client command against that origin. Record the observed timings separately from the local run.
- Verify 422 for abuse, 429 after five accepted messages in ten seconds, and 403 when a fan requests simulation. Keep the admin credential private.
- Test offline reload after a successful online visit. Confirm old data is visibly marked. Test microphone access and a wicket notification on a supported device.
- Check storage, model quota and hosting through 31 January. Confirm the submission deadline on the portal before submitting.

## Three-line form draft

Use this draft only after checking which features are live. Edit it to reflect your own work and the deployed configuration.

```text
Krikbuzz Live simulates an India–Australia T20 with a live scorecard, ball-by-ball updates and ordered WebSocket replay.
Fans can predict the next over, earn points on a live leaderboard and join rate-limited match chat.
A validated AI commentary pool is refreshed within quota, while chat moderation and Ask answers use deterministic safeguards. Match answers use stored stats, and the last scorecard is available offline.
```
