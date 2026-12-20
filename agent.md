# MathBlitz

MathBlitz is a browser-based multiplayer math game. Players create or join a lobby with a short game code, then race to answer the same questions in real time.

## App overview and game rules

- A player enters a display name, then either creates a lobby or joins one with a lobby code.
- Use **Copy code**, **Copy invite link**, or native **Share** when available. Opening `/?game=CODE` prefills the join form. Joining still requires a name and explicit submission.
- Hosts can select any nonempty subset of `+`, `-`, `*`, `/`, `mod` and `percent`. The first four are selected by default. Easy uses two operands, medium three and hard four. Multiplication, division, remainder and percent-of run left to right before addition and subtraction. Division and percentage steps are exact and final answers are nonnegative integers.
- **Solo play is allowed.** A lobby with one or more players can start a game.
- Target-score matches use a **synchronized race-to-answer**:
  - Everyone in the lobby sees the same question at the same time.
  - The first player to answer correctly scores the point.
  - That question immediately disappears from every screen, and a new question appears for everyone.
- Questions are generated infinitely until the match win condition is met. There is no question-count / round-limit win mode.
- The host chooses a win mode at lobby creation and can change it in the lobby before a match starts:
  - **Target score:** first player to reach `15` or `30` points wins immediately.
  - **Timer:** players work through the same sequence independently under one shared 60 or 120 second clock. Each correct answer advances only that player. Highest score wins.
- Scoring:
  - A correct answer that claims the question awards `+1`.
  - The first wrong guess by a player on a given question has **no penalty**.
  - Each later wrong guess by that player on the same question deducts `1` point. Scores may go negative.
  - Wrong-guess counts reset when the next question starts or the match resets.
- The server is the source of truth for sessions, lobbies, questions, answers, scores, timers, and results.

## Tech stack and local setup

| Layer | Stack |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, React Router, Tailwind CSS 4 |
| Backend | FastAPI, Uvicorn, Pydantic, python-dotenv |
| Realtime | FastAPI WebSockets (`/ws`) |
| Session | HTTP-only `session_id` cookie |

### Local HTTPS (required)

Local development uses HTTPS with self-signed certificates. There is no plain HTTP backend mode for local development.

1. Generate a local key and certificate (example):

```bash
mkdir -p certs
openssl req -x509 -newkey rsa:4096 -keyout certs/localhost-key.pem -out certs/localhost-cert.pem -days 365 -nodes -subj "/CN=localhost"
```

2. Create a `.env` file in the repository root:

```bash
SSL_KEY_FILE=certs/localhost-key.pem
SSL_CERT_FILE=certs/localhost-cert.pem
```

3. Install backend dependencies and start the API from `backend/`:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd backend
python main.py
```

The API listens on `https://localhost:8000`. Trust or accept the self-signed certificate in the browser before calling the API.

4. Install and start the frontend from `math_blitz/`:

```bash
npm install
npm run dev
```

The Vite app runs on `http://localhost:5173` and calls the HTTPS API with `credentials: "include"`.

`certs/` and `.env` are gitignored. Do not commit private keys.

### Production deployment (Render)

Production runs as one Render Free Web Service with the Docker runtime. Render terminates public HTTPS and WebSocket TLS, then forwards plain HTTP/WS to the container. The container serves both the FastAPI API/WebSocket backend and the built React SPA from that single origin.

- Blueprint: `render.yaml` (`runtime: docker`, `plan: free`, `healthCheckPath: /api/health`, `autoDeploy: true`)
- Image: multi-stage `Dockerfile`. Node 24 builds `math_blitz/`; `python:3.13-slim` installs `requirements-unix.txt`, copies `backend/` and the frontend `dist/` to `/app/static`, and starts `python main.py`
- Process: bind `0.0.0.0` on `PORT` (Render provides this; local default is `8000`) with one worker by default. See [shared game state and accounts](PERSISTENCE.md) for multi-worker setup and recovery tests
- TLS: when `SSL_KEY_FILE` and `SSL_CERT_FILE` are both set and the files exist, Uvicorn serves HTTPS for local development. When those files are absent, Uvicorn serves HTTP and trusts proxy headers (`X-Forwarded-Proto`, `X-Forwarded-For`) from Render
- CORS: `CORS_ORIGINS` is a comma-separated allow-list and defaults to `http://localhost:5173` for the Vite dev server. Same-origin production traffic does not need extra CORS origins
- Static files: FastAPI serves the SPA when a built frontend exists at `STATIC_DIR`, `../math_blitz/dist`, or `/app/static`. `/`, `/:gameId`, and `/:gameId/play` fall back to `index.html`. `/api/*` and `/ws/*` stay on the backend
- Health: `GET /api/health` returns `{ "status": "ok", "data": { "healthy": true }, "error": null }` and does not create a session
- Keep-alive: lobby sockets exchange application-level `ping` / `pong` events so idle proxies do not drop an open lobby

Frontend production builds call the same origin by default. Override with `VITE_API_BASE` and `VITE_WS_BASE` when the API is hosted elsewhere. Vite development still defaults to `https://localhost:8000` and `wss://localhost:8000`.

Session cookies stay HTTP-only. On HTTPS, including Render after forwarded-proto handling, they use `Secure` and `SameSite=None` so local Vite (`http://localhost:5173`) can still call `https://localhost:8000`. On plain HTTP they use `SameSite=Lax` without `Secure`.

Useful environment variables:

| Variable | Where | Purpose |
| --- | --- | --- |
| `PORT` | backend | Listen port. Defaults to `8000`. |
| `CORS_ORIGINS` | backend | Comma-separated CORS allow-list. Defaults to `http://localhost:5173`. |
| `STATIC_DIR` | backend | Built SPA directory. Docker sets `/app/static`. |
| `SSL_KEY_FILE` / `SSL_CERT_FILE` | backend | Local HTTPS certificate paths. Omit them behind Render. |
| `VITE_API_BASE` | frontend build | REST origin. Dev default `https://localhost:8000`; production default same-origin. |
| `VITE_WS_BASE` | frontend build | WebSocket origin. Dev default `wss://localhost:8000`; production default `ws(s)://<current host>`. |

### Frontend architecture

The UI is a small React app under `math_blitz/`. Routing stays `/`, `/:gameId`, and `/:gameId/play`. Session, REST, and WebSocket traffic still go through the existing integration layer:

- `src/util_functions/api.ts` — REST helper with `credentials: "include"`. Dev default `https://localhost:8000`; production default same-origin unless `VITE_API_BASE` is set
- `src/util_functions/lobby_protocol.ts` — shared types, event guards, display formatters, and WebSocket base URL resolution
- `src/util_functions/use_lobby_socket.ts` — lobby snapshot load, reconnect loop, and periodic `ping` keep-alive. Dev default `wss://localhost:8000`; production default same-origin unless `VITE_WS_BASE` is set
- `src/util_functions/prelobby_load.ts` — route loader that calls `GET /api/start_session`

Pages:

- `src/pages/HomePage.tsx` — create or join a lobby
- `src/pages/LobbyPage.tsx` — waiting room, host settings, inline rename, start match
- `src/pages/PlayPage.tsx` — countdown, live question, timer, scores, and post-game results

Shared components:

- `PageShell` / `AppHeader` / `ConnectionIndicator` — page frame and a muted connection label only when the socket is not connected
- `Button`, `TextField`, `Notice` — primary, secondary, and destructive actions plus form and status text
- `MatchSettingsPicker` — win mode, target score or timer, and difficulty; used by lobby creation and host lobby controls
- `PlayerRoster` — player list with inline rename for the current player
- `Scoreboard`, `TimerDisplay`, `QuestionCard`, `AnswerFeedback` — live match UI
- `Leaderboard` — ranked post-game table with horizontal scroll on narrow screens

Visual rules: dark zinc surfaces, restrained borders, no emoji, no icon libraries, and a static tabular-nums timer.

## Contributing guidelines

- Keep changes scoped to the current roadmap phase unless a later phase is explicitly requested.
- Match existing project structure: backend code lives in `backend/`, frontend code lives in `math_blitz/`. Keep pages in `src/pages/`, shared UI in `src/components/`, and API/WebSocket helpers in `src/util_functions/`.
- Prefer small, reviewable commits with messages that describe the behavior change.
- Before opening a pull request:
  - `npm run build` and `npm run lint` in `math_blitz/`
  - Backend endpoint checks for the routes you changed
- Do not add a plain HTTP development server for the local API. Production may listen on HTTP only behind Render's TLS-terminating proxy.

### API conventions

All REST endpoints return this envelope:

```json
{
  "status": "success",
  "data": {},
  "error": null
}
```

On failure:

```json
{
  "status": "error",
  "data": null,
  "error": "Human-readable reason"
}
```

HTTP status codes:

- `200` / `201` on success (`201` for lobby creation)
- `400` for invalid or missing input, such as an empty `player_name` or missing `game_id`
- `404` when a session or lobby does not exist

Current REST routes:

- `GET /api/health` — lightweight readiness check. Returns `{ "status": "ok", "data": { "healthy": true }, "error": null }` and does not mint a session.
- `GET /api/start_session` — idempotent. Reuse a valid `session_id` cookie when it maps to an existing session. Mint a new session and cookie only when no valid session exists.
- `POST /api/create_game` — body `{ "player_name": "...", "win_mode": "target_score" | "timer", "target_score": 15 | 30, "time_limit_seconds": 60 | 120, "difficulty": "easy" | "medium" | "hard", "operators": ["+", "-", "*", "/"] }`. Omitted settings default to `win_mode=target_score`, `target_score=15`, `time_limit_seconds=60`, and `difficulty=medium`. Invalid values return HTTP `400`. Success data: `{ "game_id": "<lobby_code>" }`.
- `POST /api/join_game` — body `{ "player_name": "...", "game_id": "..." }`. Success data: `{ "game_id": "<lobby_code>" }`.
- `GET /api/lobby/{game_id}` — lobby snapshot for a session that belongs to that lobby. Success data includes `game_id`, `host_player_id`, `you`, `players`, match settings, scores, and, when `FINISHED`, the ranked `leaderboard`.
- `POST /api/leave_game` — remove the current session from its lobby.

The frontend must parse this envelope and show the `error` string when a request fails. After create or join succeeds, navigate to `/{game_id}`. During a match, clients use `/{game_id}/play`.

### WebSocket conventions

Lobby clients connect to `/ws/{game_id}` with the `session_id` cookie. Local development uses `wss://localhost:8000/ws/{game_id}`; production uses the page's `ws`/`wss` origin. The server accepts the socket, then rejects unknown sessions, missing lobbies, and sessions that do not belong to `game_id` with a typed error event and a close.

Messages use `{ "type": "...", "payload": { ... } }`.

Client events:

- `sync` — request a fresh lobby snapshot
- `update_name` — payload `{ "player_name": "..." }`
- `leave_lobby` — intentional leave
- `update_settings` — host only, while `WAITING` or `FINISHED`. Payload may include `win_mode`, `target_score`, `time_limit_seconds`, `difficulty` and `operators`. Invalid values return an `error` event.
- `start_match` — host only. Optional payload may override the lobby settings. Allowed with 1+ players while the lobby is `WAITING`.
- `submit_answer` — payload `{ "question_id": "...", "answer": 12 }`
- `play_again` — host only, after `FINISHED`. Optional payload may override settings for the next match.
- `return_to_lobby` — host only, after `FINISHED`; resets the lobby to `WAITING` and keeps the current settings
- `ping` — keep-alive. The server replies with `pong` and does not change lobby state

Server events:

- `lobby_state` — full snapshot for the receiving player, including match `status`, settings, scores, timer fields, and the active question when a match is in progress
- `player_joined` / `player_left` / `player_name_updated` / `host_changed`
- `left_lobby` — acknowledgement for the leaving player
- `match_countdown` — match is starting; payload includes `seconds`, `win_mode`, `target_score`, `time_limit_seconds`, and `difficulty`
- `question` — the receiving player’s active question (`question_id`, `round`, `prompt`, operands). The answer is never sent to clients. Timer matches also include `ends_at` and `remaining_seconds`.
- `answer_feedback` — private result for the submitting player. Wrong answers include `penalty` (`0` or `1`) and the player's updated `score`.
- `scores_updated` — sent for repeat wrong guesses and to other players when a timed player scores
- `round_won` — sent to everyone in target-score mode and only the solver in timed mode, with updated scores
- `match_finished` — ranked leaderboard, stats, and `finish_reason` (`target_score` or `time_up`)
- `returned_to_lobby` — lobby reset to `WAITING`
- `pong` — keep-alive reply to `ping`
- `error` — payload `{ "message": "..." }`

A brief disconnect starts a short reconnect grace period. Reloading with a valid `session_id` restores the same player, name, and host status. An intentional leave or an expired disconnect removes the player and promotes a new host when needed.

### State conventions

- Session, lobby membership, questions, answers, scores, timers, and results are **server-authoritative**.
- The browser may cache UI state, but it must not decide who scored, which question is active, or when a timer expires.
- `GET /api/start_session` must not wipe an existing player's name or lobby.
- Match status moves through `WAITING` → `COUNTDOWN` → `IN_PROGRESS` → `FINISHED`.
- In target-score mode, the first correct `submit_answer` for the active `question_id` wins the point. Later or stale submissions for that `question_id` are ignored.
- Questions keep a 1-indexed `round` / `current_round` for display. There is no `total_rounds` cap.
- Target-score matches end as soon as a player's score reaches `target_score`. Timer matches start a server deadline when the first question is issued and end when that deadline expires.
- Reloading during a match restores the current question, round, scores, and remaining timer from the server snapshot.
- Accuracy is `correct_answers / total_attempts * 100`, rounded to 1 decimal. It is `null` when a player has 0 attempts; the UI shows `—`.
- Fastest correct answer is the shortest server-measured time from question issue to a winning `submit_answer`, in milliseconds. It is `null` when the player won 0 questions; the UI shows `—`.
- The ranked leaderboard uses standard competition ranking (`1, 1, 3`). Ties share a rank. Sort order is score descending, then fastest correct answer, then join order.

## Build roadmap

Work proceeds in this order. Do not start a later phase until the current phase is complete.

### Phase 1: Session Stability & Pre-Lobby Completion

- Make `GET /api/start_session` idempotent.
- Standardize REST responses on `{ status, data, error }` with correct HTTP status codes.
- Return `game_id` from create/join and navigate the frontend to `/{game_id}`.
- Add a placeholder lobby route at `/:gameId`.
- Rename leftover `fortune_frenzy` labels and remove unused Flask dependencies.
- Document this blueprint in `agent.md`.

### Phase 2: Real-Time Lobby & Multiplayer Sync

- Connect lobby clients over WebSockets.
- Broadcast player join/leave and lobby membership in real time.
- Keep lobby state on the server and render it from server events.
- Restore a reconnecting player from a valid `session_id` without duplicating them.
- Allow a host with 1+ players to start the match.

### Phase 3: Synchronized Race-to-Answer Game Loop

- Host can start a match from the lobby with 1+ players. Non-hosts wait; non-host start attempts are rejected.
- Server generates a shared mental-arithmetic question (`+`, `-`, `×`, `÷` with exact integer answers) and broadcasts it to every player in the lobby. Easy questions use 2 operands, medium questions use 3, and hard questions use 4. Chained expressions use standard operator precedence (`×`/`÷` before `+`/`-`).
- In target-score mode, accept answers, award the point to the first correct responder, and immediately replace the question for everyone.
- Reject late or duplicate answers after a question has been claimed.
- Wrong answers give feedback to that player only and leave the question active.

### Phase 4: Scoring, Win Conditions & Post-Game

- Track per-player scores on the server, including the free first wrong guess and `-1` for each later wrong guess on the same question.
- End the match on the agreed win condition: target score (`15` or `30`) or timer (`60s` or `120s`). Questions continue infinitely until that condition is met.
- Show a ranked post-game leaderboard with ties, accuracy, and fastest correct answer.
- Support Play Again, Return to Lobby, and Return to Home.

### Phase 5: Polish, Testing & Quality of Life

- Automated tests for session, lobby, and game-loop rules.
- Clearer empty, loading, and error states.
- Reconnect handling, accessibility, and small UX improvements.
