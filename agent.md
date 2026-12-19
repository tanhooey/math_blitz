# MathBlitz

MathBlitz is a browser-based multiplayer math game. Players create or join a lobby with a short game code, then race to answer the same questions in real time.

## App overview and game rules

- A player enters a display name, then either creates a lobby or joins one with a lobby code.
- **Solo play is allowed.** A lobby with one or more players can start a game.
- The game format is **synchronized race-to-answer**:
  - Everyone in the lobby sees the same question at the same time.
  - The first player to answer correctly scores the point.
  - That question immediately disappears from every screen, and a new question appears for everyone.
- The server is the source of truth for sessions, lobbies, questions, answers, and scores.

## Tech stack and local setup

| Layer | Stack |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, React Router, Tailwind CSS |
| Backend | FastAPI, Uvicorn, Pydantic, python-dotenv |
| Realtime | FastAPI WebSockets (`/ws`) |
| Session | HTTP-only `session_id` cookie |

### Local HTTPS (required)

Local development uses HTTPS with self-signed certificates. There is no plain HTTP backend mode.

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

## Contributing guidelines

- Keep changes scoped to the current roadmap phase unless a later phase is explicitly requested.
- Match existing project structure: backend code lives in `backend/`, frontend code lives in `math_blitz/`.
- Prefer small, reviewable commits with messages that describe the behavior change.
- Before opening a pull request:
  - `npm run build` and `npm run lint` in `math_blitz/`
  - Backend endpoint checks for the routes you changed
- Do not add a plain HTTP development server for the API.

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

- `GET /api/start_session` — idempotent. Reuse a valid `session_id` cookie when it maps to an existing session. Mint a new session and cookie only when no valid session exists.
- `POST /api/create_game` — body `{ "player_name": "..." }`. Success data: `{ "game_id": "<lobby_code>" }`.
- `POST /api/join_game` — body `{ "player_name": "...", "game_id": "..." }`. Success data: `{ "game_id": "<lobby_code>" }`.
- `GET /api/lobby/{game_id}` — lobby snapshot for a session that belongs to that lobby. Success data includes `game_id`, `host_player_id`, `you`, and `players`.
- `POST /api/leave_game` — remove the current session from its lobby.

The frontend must parse this envelope and show the `error` string when a request fails. After create or join succeeds, navigate to `/{game_id}`. During a match, clients use `/{game_id}/play`.

### WebSocket conventions

Lobby clients connect to `wss://localhost:8000/ws/{game_id}` with the `session_id` cookie. The server accepts the socket, then rejects unknown sessions, missing lobbies, and sessions that do not belong to `game_id` with a typed error event and a close.

Messages use `{ "type": "...", "payload": { ... } }`.

Client events:

- `sync` — request a fresh lobby snapshot
- `update_name` — payload `{ "player_name": "..." }`
- `leave_lobby` — intentional leave
- `start_match` — host only. Optional payload `{ "round_count": 10, "difficulty": "medium" }`. Allowed with 1+ players while the lobby is `WAITING`.
- `submit_answer` — payload `{ "question_id": "...", "answer": 12 }`
- `play_again` — host only, after `FINISHED`
- `return_to_lobby` — host only, after `FINISHED`; resets the lobby to `WAITING`

Server events:

- `lobby_state` — full snapshot for the receiving player, including match `status`, scores, and the active question when a match is in progress
- `player_joined` / `player_left` / `player_name_updated` / `host_changed`
- `left_lobby` — acknowledgement for the leaving player
- `match_countdown` — match is starting; payload includes `seconds`, `round_count`, and `difficulty`
- `question` — the shared active question for every player (`question_id`, `round`, `prompt`, operands). The answer is never sent to clients.
- `answer_feedback` — private result for the submitting player
- `round_won` — first correct answer for the active `question_id`; includes updated scores
- `match_finished` — final scores after the last round is claimed
- `returned_to_lobby` — lobby reset to `WAITING`
- `error` — payload `{ "message": "..." }`

A brief disconnect starts a short reconnect grace period. Reloading with a valid `session_id` restores the same player, name, and host status. An intentional leave or an expired disconnect removes the player and promotes a new host when needed.

### State conventions

- Session, lobby membership, questions, answers, and scores are **server-authoritative**.
- The browser may cache UI state, but it must not decide who scored or which question is active.
- `GET /api/start_session` must not wipe an existing player's name or lobby.
- Match status moves through `WAITING` → `COUNTDOWN` → `IN_PROGRESS` → `FINISHED`.
- The first correct `submit_answer` for the active `question_id` wins the point. Later or stale submissions for that `question_id` are ignored.
- Reloading during a match restores the current question, round, and scores from the server snapshot.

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
- Server generates a shared mental-arithmetic question (`+`, `-`, `×`, `÷` with exact integer answers) and broadcasts it to every player in the lobby. Easy questions use 2 operands, medium questions use 3, and hard questions use 4–5. Chained expressions use standard operator precedence (`×`/`÷` before `+`/`-`).
- Accept answers, award the point to the first correct responder, and immediately replace the question for everyone.
- Reject late or duplicate answers after a question has been claimed.
- Wrong answers give feedback to that player only and leave the question active.
- After the configured round count, show a finished view with play-again and return-to-lobby controls.

### Phase 4: Scoring, Win Conditions & Post-Game

- Track per-player scores on the server.
- End the match on the agreed win condition (target score or question/time limit).
- Show results and support returning to the lobby or home screen.

### Phase 5: Polish, Testing & Quality of Life

- Automated tests for session, lobby, and game-loop rules.
- Clearer empty, loading, and error states.
- Reconnect handling, accessibility, and small UX improvements.
