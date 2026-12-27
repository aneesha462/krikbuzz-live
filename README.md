# Krikbuzz Live

Follow a simulated India–Australia T20 on a phone or desktop. Open the match as a guest, inspect either scorecard, ask for a recorded stat, then sign in to predict the next over and join the chat.

**Delivery status** — [Live deployment](https://khjvwz1anzeru7fwt8fn3who.vexlo.cloud) and [public repository](https://github.com/aneesha462/krikbuzz) were verified on 26 December 2026. The Vexlo deployment is running on port 8000 and `/api/health` returns `{"status":"ok"}`. Its SQLite database currently uses `/tmp/live.sqlite`; no persistent Vexlo volume has been confirmed, so restart or redeploy can reset match state, users, predictions, chat and the commentary pool. See [architecture](ARCHITECTURE.md) and [walkthrough practice](WALKTHROUGH.md).

## Start on Windows 11

Install Python 3.12 and open PowerShell in the project folder. The server serves the frontend and API together. No frontend compilation is needed.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m krikbuzz.server
```

Open [localhost on port 8000](http://127.0.0.1:8000/). The score should change about every 2.5 seconds. Use Ctrl+C to stop. Copy the example environment file only on the first run.

### macOS or Linux

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m krikbuzz.server
```

The remaining commands use `python` from that virtual environment. In PowerShell, replace `python` with `.\.venv\Scripts\python.exe` if the environment is inactive.

## Test logins

Guests have read access, including Ask. For a deployed fan login, choose **Sign in → New here? Create account**. Use your own email and a unique password of at least eight characters. The service does not send email. The server always assigns the fan role at signup.

For isolated local testing run `python -m scripts.seed_demo`. It prints two new random passwords to the terminal. Set `DB_PATH=data/practice.sqlite` in the local `.env` and start the server. Rerunning the command rotates those practice passwords and clears their sessions.

| Practice account | What to try |
| --- | --- |
| `fan@krikbuzz.test` | Predict, post a message, confirm that simulate returns 403 |
| `admin@krikbuzz.test` | Log in through the API and call simulate to append one ball |

Production has no default admin password. Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` in the hosting dashboard before first boot. Use a distinct address and a randomly generated password of at least 12 characters. The first boot creates that account once. Changing those variables does not rotate an existing credential. Never use the practice database or publish admin credentials on the live service.

## Enable NVIDIA NIM safely

The server uses NVIDIA NIM's OpenAI-compatible endpoint with one server-side key. Set the private key only in `.env` locally or in the hosting dashboard:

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

Keep the key out of the browser, screenshots, the ZIP and Git. Production uses NVIDIA NIM with `nvidia/nemotron-3.5-lightning-30b-a3b`. Thinking is disabled through `LLM_DISABLE_THINKING=1` because Krikbuzz sends short structured tasks with small token limits and strict latency requirements.

The app never calls NVIDIA NIM for every ball. It refreshes a validated commentary pool in the background, retries missing outcome labels within the UTC day only under the RPM/daily budget and circuit-breaker cooldown, and uses outcome-matched stored lines for delivery events. Without provider capacity, balls use deterministic local templates and remain on time.

Priority order is chat moderation, Ask routing/answers, innings summaries, then commentary pool refresh. The pool can use no more than 150 default requests: 400 requests/day minus the 250-request chat/Ask reserve. Clear Ask questions use stored data directly. Normal chat stays allowed and abusive chat remains blocked locally when the provider is unavailable.

Run `python -m scripts.check_ai` with a key and model that have available quota. Provider 429, 404, 5xx, invalid responses and timeouts open an exponential-backoff circuit breaker, so the app does not retry every ball.

## Verification

```bash
python -m unittest discover -v
python -m scripts.check_live --samples 8
```

The second command starts a temporary server with a fresh SQLite file. It opens 50 WebSockets, requires contiguous delivery to every socket, checks the three-second interval and one-second latency thresholds, reconnects after missing two balls and compares replay against HTTP.

**Fresh-clone local run on 26 December 2026** — 27 tests passed in the Python virtual environment. The 50-client loopback check delivered 400 of 400 ordered live events across 50 sockets. Median latency was 13 ms, p95 was 16 ms and maximum was 18 ms in the most recent local run; replay returned sequences 11 and 12 before live 13 and HTTP replay agreed. These are single-machine loopback measurements, not live-deployment measurements.

**Live deployment check on 26 December 2026** — `/api/health` returned `{"status":"ok"}`. Live checks verified advancing demo balls, fan signup, prediction creation, normal chat, abusive chat returning 422, fan simulation returning 403, a grounded Ask answer, unsupported-question refusal, leaderboard activity and commentary labels with `"commentarySource":"model"` after the final AI redeploy.

**Public WebSocket check** — The public 50-client command was attempted against the live HTTPS origin with 8 samples. It timed out after 7 seconds while waiting for WebSocket delivery and produced no public latency or delivery sample to claim. This does not replace the successful local 50-client loopback result.

Rerun the same test on your own public URL from a machine with its clock synchronized. Replace the sample origin below.

```bash
python -m scripts.check_live https://your-service.example --samples 8
```

The result uses server timestamps and client receipt time. Clock skew affects it. Also open a private browser window, create a fan, submit a pick, wait for settlement and verify the leaderboard and chat from a second window.

### Two hubs on one Docker host

```bash
docker compose up --build -d
python -m scripts.check_live http://127.0.0.1:8000 --peer http://127.0.0.1:8001
docker compose down
```

The two servers share a local volume and use a private Redis pub/sub channel. Open both origins and send a chat to check cross-node delivery. To start the same setup with a private Ollama service and model download, use `docker compose -f compose.yaml -f compose.ollama.yaml up --build -d`. The first startup downloads the model. Warm it up before the demo. Use the same two files when bringing it down. Neither command is required for a single-node deployment.

CI in `.github/workflows/verify.yml` also runs `python -m scripts.check_redis` against a dedicated Redis service and builds the container. Those jobs need a runner with Docker and package access.

## Vexlo deployment checklist

1. Deploy [aneesha462/krikbuzz](https://github.com/aneesha462/krikbuzz) from the `main` branch using the root `Dockerfile`. Keep `origin` pointed to the same repository and do not commit `.env`, keys or database files.
2. Configure the Vexlo Cloud Starter service for app port `8000`, health path `/api/health`, HTTPS and WebSocket upgrades at `/ws`.
3. Set the required environment variable names privately in the hosting dashboard: `HOST`, `PORT`, `DB_PATH`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `LLM_URL`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_DISABLE_THINKING`, `LLM_DAILY_BUDGET`, `LLM_RPM`, `LLM_CHAT_ASK_RESERVE`, `LLM_SUMMARY_DAILY`, `VAPID_SUBJECT` and, if used, `REDIS_URL`/`REDIS_CHANNEL`.
4. Use `LLM_URL=https://integrate.api.nvidia.com/v1/chat/completions`, `LLM_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b` and `LLM_DISABLE_THINKING=1`. Keep the NVIDIA key and admin credential only in the dashboard.
5. Keep the deployment running through 31 January 2027 and monitor service, AI quota and hosting availability.

### Persistence status

The current verified Vexlo deployment uses `DB_PATH=/tmp/live.sqlite` because creating the app data directory failed with a permission error and no persistent Vexlo volume has been confirmed. A restart or redeploy can reset the SQLite database, delivery sequence, users, predictions, chat, leaderboard and commentary pool. Restart persistence is not currently verified.

Production fix: attach a persistent volume, mount it at `/data`, set `DB_PATH=/data/live.sqlite`, redeploy and verify that the sequence and at least one user survive a restart. Do not report `/data` persistence as active until that restart check passes.

## Feature status

| Area | Implementation and verification |
| --- | --- |
| M1 Auth | Random opaque bearer sessions, salted scrypt hashes, server-side roles. Tested locally. |
| M2 Feed | Every attempt persisted, legal overs, run rate, strike, target and loops. Tested. |
| M3 Realtime | Ordered replay, bounded per-socket queue and live delivery. Local 50-client pass. |
| M4 Predictions | Unique picks, transactional closure, 10/3/0 points, live standings. Tested. |
| M5 Chat | Stored messages, five per rolling ten seconds, HTTP 422 moderation. Provider contract tested with a stub. |
| M6 AI | NVIDIA NIM quota-budgeted pool, grounded Ask answers and deterministic fallback moderation. Live balls showed `commentarySource:"model"` after the final redeploy. |
| M7 UX | Desktop and 320, 390 and 528 px layouts inspected. Keyboard controls, status announcements, empty and reconnect states. |
| G1 | Two-process Compose setup and Redis test supplied. Real Redis run pending. |
| G2 | Three validated highlights at innings end. Local and controlled model responses tested. |
| Bonuses | Offline scorecard, speech input and optional background Web Push are implemented in code but remain unverified. Offline reload, microphone access and actual push delivery are not marked as verified. |

### API quick reference

All match-specific routes use `/api/matches/demo` as the base. Events include extra fields so the browser can render the full card without re-fetching on every ball.

| Method and path | Request or result |
| --- | --- |
| `GET /api/health` | `{"status":"ok"}` |
| `POST /api/auth/signup` | `{email,password,name}` → `{token,user}` |
| `POST /api/auth/login` | `{email,password}` → `{token,user}` |
| `GET /api/matches` | `{matches:[…]}` including `seq`, `innings` and `nextPrediction` |
| `GET /api/matches/:id/balls?since=42` | `{balls:[…]}`, strictly after 42 |
| `WS /ws?matchId=demo&since=42` | Filter `type === "ball"` and save each applied `seq` |
| `POST /api/matches/:id/predictions` | Bearer, `{innings,over,bucket}`. Send the advertised one-based values and optionally `gameId`. |
| `GET /api/matches/:id/leaderboard` | `{leaderboard:[…]}` |
| `POST /api/matches/:id/chat` | Bearer, `{text}`. Rejected abuse returns 422 and excess messages return 429. |
| `POST /api/matches/:id/ask` | `{question}` → `{answer,seq}` |
| `POST /api/matches/:id/simulate` | Admin bearer. Append one delivery. |

Additional routes include `GET snapshot`, `GET chat`, authenticated `GET predictions`, `POST/DELETE subscription` and `POST /api/auth/logout`. Use `Authorization: Bearer <token>`. Errors use `{"error":"…" }`.

## AI usage log

- AI tools assisted with project scaffolding and implementation, test development, documentation and walkthrough preparation. The final repository and deployment remain under the owner's review and control.
- Image generation produced the stadium backdrop. The UI uses local SVG marks and flags. DM Sans is distributed with its license in `web/OFL.txt`.
- Runtime AI is a separate NVIDIA NIM integration configured through server-side environment variables. The local tests use synthetic responses to check grounding, refusal, moderation and timeouts. No provider token or production session is bundled.
