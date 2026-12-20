import asyncio
import logging
import secrets
import os
import time
from contextlib import asynccontextmanager
from typing import Annotated, Optional
from fastapi import Depends, FastAPI, WebSocket, Response, Cookie, HTTPException, WebSocketDisconnect, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from util import Lobby, Session, accounts, runtime
from util.runtime import cm, state, transact, transactional, queue_result
from util.recovery import advance_match, question_payload
from util import get_random_string
from util import (
    CreateGame,
    GameIdData,
    LobbyStateData,
    LobbyPlayer,
    QuestionData,
    ScoreEntry,
    LeaderboardEntry,
    ResponseEnvelope,
)
from util import lobby_event
from util.lobby import (
    FINISH_TARGET_SCORE,
    MATCH_FINISHED,
    MATCH_IN_PROGRESS,
    MATCH_WAITING,
)
from util.problem_generator import (
    normalize_difficulty,
    normalize_target_score,
    normalize_time_limit_seconds,
    normalize_win_mode,
)
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from dotenv import load_dotenv
import uvicorn

# Get the base directory of your project
BASE_DIR = Path(__file__).resolve().parent

# Load the .env file from the root
load_dotenv(BASE_DIR.parent / ".env")


def cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:5173")
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["http://localhost:5173"]


def resolve_ssl_file(path_value: str | None) -> Path | None:
    if not path_value or not path_value.strip():
        return None
    candidate = Path(path_value.strip())
    if not candidate.is_absolute():
        candidate = BASE_DIR.parent / candidate
    return candidate if candidate.is_file() else None


def resolve_static_dir() -> Path | None:
    candidates: list[Path] = []
    configured = os.getenv("STATIC_DIR")
    if configured and configured.strip():
        candidates.append(Path(configured.strip()))
    candidates.extend([
        BASE_DIR.parent / "math_blitz" / "dist",
        Path("/app/static"),
    ])
    for candidate in candidates:
        if candidate.is_dir() and (candidate / "index.html").is_file():
            return candidate.resolve()
    return None


def request_is_https(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto")
    if forwarded:
        return forwarded.split(",")[0].strip().lower() == "https"
    return request.url.scheme == "https"


def server_port() -> int:
    try:
        return int(os.getenv("PORT", "8000"))
    except ValueError:
        return 8000

@asynccontextmanager
async def lifespan(_app: FastAPI):
    await accounts.initialize()
    async with runtime.shared_state():
        tasks = [asyncio.create_task(presence_sweeper())]
        if os.getenv("DATABASE_URL"):
            tasks.append(asyncio.create_task(runtime.deliver_results()))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(accounts.router)

# Expose the in-process state for local tooling and existing tests.
lobbies = runtime.local.lobbies
sessions = runtime.local.sessions
disconnect_deadlines = runtime.local.disconnect_deadlines
disconnect_lobbies = runtime.local.disconnect_lobbies

WS_CLOSE_UNAUTHORIZED = 4401
WS_CLOSE_FORBIDDEN = 4403
WS_CLOSE_NOT_FOUND = 4404


def reconnect_grace_seconds() -> float:
    try:
        return float(os.getenv("LOBBY_RECONNECT_GRACE_SECONDS", "90" if runtime.store else "8"))
    except ValueError:
        return 8.0


def match_countdown_seconds() -> float:
    try:
        return max(0.0, float(os.getenv("MATCH_COUNTDOWN_SECONDS", "3")))
    except ValueError:
        return 3.0


def match_time_limit_seconds(configured: int) -> float:
    """Return the live timer duration.

    API validation still only accepts 60 or 120. Tests may set
    ``MATCH_TIME_LIMIT_OVERRIDE_SECONDS`` to expire a timer quickly.
    """
    override = os.getenv("MATCH_TIME_LIMIT_OVERRIDE_SECONDS")
    if override is not None and str(override).strip() != "":
        try:
            return max(0.05, float(override))
        except ValueError:
            pass
    return float(configured)


def error_body(error: str) -> dict:
    return {"status": "error", "data": None, "error": error}


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    error = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return JSONResponse(status_code=exc.status_code, content=error_body(error))


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError):
    messages = []
    for err in exc.errors():
        loc_parts = [str(part) for part in err.get("loc", []) if part != "body"]
        loc = ".".join(loc_parts)
        msg = err.get("msg", "Invalid input")
        messages.append(f"{loc}: {msg}" if loc else msg)
    error = "; ".join(messages) if messages else "Invalid or missing input."
    return JSONResponse(status_code=400, content=error_body(error))


def require_session(session_id: str | None) -> Session:
    if not session_id or session_id not in state().sessions:
        raise HTTPException(status_code=404, detail="Session does not exist.")
    return state().sessions[session_id]


def require_player_name(player_name: str | None) -> str:
    if player_name is None or not player_name.strip():
        raise HTTPException(status_code=400, detail="player_name is required.")
    return player_name.strip()


def require_game_id(game_id: str | None) -> str:
    if game_id is None or not game_id.strip():
        raise HTTPException(status_code=400, detail="game_id is required.")
    return game_id.strip()


def parse_lobby_settings(
    *,
    win_mode=None,
    target_score=None,
    time_limit_seconds=None,
    difficulty=None,
    require_all: bool = False,
) -> dict:
    try:
        parsed = {}
        if require_all or win_mode is not None:
            parsed["win_mode"] = normalize_win_mode(win_mode)
        if require_all or target_score is not None:
            parsed["target_score"] = normalize_target_score(target_score)
        if require_all or time_limit_seconds is not None:
            parsed["time_limit_seconds"] = normalize_time_limit_seconds(time_limit_seconds)
        if require_all or difficulty is not None:
            parsed["difficulty"] = normalize_difficulty(difficulty)
        return parsed
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def player_payload(session: Session, lobby: Lobby) -> dict:
    return {
        "player_id": session.player_id,
        "name": session.name,
        "is_host": session.session_id == lobby.host_session_id,
        "connected": session.session_id in lobby.connected,
        "score": lobby.scores.get(session.session_id, 0),
    }


def lobby_state_payload(lobby: Lobby, viewer: Session) -> dict:
    host_player_id = None
    if lobby.host_session_id and lobby.host_session_id in state().sessions:
        host_player_id = state().sessions[lobby.host_session_id].player_id
    match = lobby.match_payload(state().sessions)
    return {
        "game_id": lobby.id,
        "host_player_id": host_player_id,
        "you": player_payload(viewer, lobby),
        "players": lobby.snapshot_players(state().sessions),
        **match,
    }


def lobby_state_model(snapshot: dict) -> LobbyStateData:
    question = snapshot.get("question")
    return LobbyStateData(
        game_id=snapshot["game_id"],
        host_player_id=snapshot["host_player_id"],
        you=LobbyPlayer(**snapshot["you"]),
        players=[LobbyPlayer(**player) for player in snapshot["players"]],
        status=snapshot["status"],
        win_mode=snapshot["win_mode"],
        target_score=snapshot["target_score"],
        time_limit_seconds=snapshot["time_limit_seconds"],
        difficulty=snapshot["difficulty"],
        current_round=snapshot["current_round"],
        countdown_seconds=snapshot["countdown_seconds"],
        ends_at=snapshot["ends_at"],
        remaining_seconds=snapshot["remaining_seconds"],
        question=QuestionData(**question) if question else None,
        scores=[ScoreEntry(**entry) for entry in snapshot["scores"]],
        leaderboard=[LeaderboardEntry(**entry) for entry in snapshot["leaderboard"]],
        last_winner_player_id=snapshot["last_winner_player_id"],
        finish_reason=snapshot["finish_reason"],
    )


def finished_payload(lobby: Lobby) -> dict:
    return {
        "scores": lobby.scores_payload(state().sessions),
        "leaderboard": lobby.leaderboard_payload(state().sessions),
        "win_mode": lobby.win_mode,
        "target_score": lobby.target_score,
        "time_limit_seconds": lobby.time_limit_seconds,
        "difficulty": lobby.difficulty,
        "finish_reason": lobby.finish_reason,
        "last_winner_player_id": lobby.last_winner_player_id,
        "status": lobby.status,
    }


def require_lobby_membership(session: Session, game_id: str) -> Lobby:
    if game_id not in state().lobbies:
        raise HTTPException(status_code=404, detail="Lobby does not exist.")
    lobby = state().lobbies[game_id]
    if session.lobby_id != game_id or not lobby.is_member(session.session_id):
        raise HTTPException(status_code=404, detail="You are not in this lobby.")
    return lobby


def cancel_reconnect_task(session_id: str) -> None:
    state().disconnect_deadlines.pop(session_id, None)
    state().disconnect_lobbies.pop(session_id, None)


async def broadcast_lobby(lobby: Lobby, message: dict, exclude: str | None = None) -> None:
    await cm.broadcast(list(lobby.players), message, exclude=exclude, game_id=lobby.id)


async def send_lobby_state(session_id: str, lobby: Lobby) -> None:
    session = state().sessions.get(session_id)
    if session is None:
        return
    await cm.send_json(session_id, lobby_event("lobby_state", lobby_state_payload(lobby, session)), game_id=lobby.id)


async def broadcast_lobby_state(lobby: Lobby) -> None:
    for member_id in list(lobby.players):
        await send_lobby_state(member_id, lobby)


def parse_answer(value) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("-"):
            digits = text[1:]
            if digits.isdigit():
                return int(text)
            return None
        if text.isdigit():
            return int(text)
    return None


def countdown_payload(lobby: Lobby) -> dict:
    return {
        "seconds": lobby.countdown_seconds,
        "win_mode": lobby.win_mode,
        "target_score": lobby.target_score,
        "time_limit_seconds": lobby.time_limit_seconds,
        "difficulty": lobby.difficulty,
        "status": lobby.status,
        "scores": lobby.scores_payload(state().sessions),
    }


def settings_from_payload(payload: dict) -> dict:
    parsed = {}
    try:
        if "win_mode" in payload and payload.get("win_mode") is not None:
            parsed["win_mode"] = normalize_win_mode(payload.get("win_mode"))
        if "target_score" in payload and payload.get("target_score") is not None:
            parsed["target_score"] = normalize_target_score(payload.get("target_score"))
        if "time_limit_seconds" in payload and payload.get("time_limit_seconds") is not None:
            parsed["time_limit_seconds"] = normalize_time_limit_seconds(payload.get("time_limit_seconds"))
        if "difficulty" in payload and payload.get("difficulty") is not None:
            parsed["difficulty"] = normalize_difficulty(payload.get("difficulty"))
    except ValueError as exc:
        raise ValueError(str(exc)) from exc
    return parsed


async def start_match_for_lobby(
    lobby: Lobby,
    session: Session,
    payload: dict,
    *,
    require_finished: bool = False,
) -> Optional[str]:
    if lobby.host_session_id != session.session_id:
        return "Only the host can start the match."
    if require_finished:
        if lobby.status != MATCH_FINISHED:
            return "The match is not finished yet."
    elif lobby.status != MATCH_WAITING:
        return "A match is already in progress."
    if len(lobby.players) < 1:
        return "At least one player is required to start a match."

    try:
        settings = settings_from_payload(payload)
    except ValueError as exc:
        return str(exc)

    lobby.begin_match(
        win_mode=settings.get("win_mode"),
        target_score=settings.get("target_score"),
        time_limit_seconds=settings.get("time_limit_seconds"),
        difficulty=settings.get("difficulty"),
    )
    lobby.schedule_countdown(
        match_countdown_seconds(), match_time_limit_seconds(lobby.time_limit_seconds)
    )
    return None


async def remove_player_from_lobby(session_id: str, *, notify_self: bool = False) -> None:
    session = state().sessions.get(session_id)
    if session is None or not session.lobby_id:
        return

    game_id = session.lobby_id
    lobby = state().lobbies.get(game_id)
    cancel_reconnect_task(session_id)

    if lobby is None or not lobby.is_member(session_id):
        session.set_lobby(None)
        return

    leaving_player = player_payload(session, lobby)
    was_host = lobby.host_session_id == session_id
    lobby.remove_player(session_id)
    session.set_lobby(None)

    if notify_self:
        await cm.send_json(session_id, lobby_event("left_lobby", {"game_id": game_id}), game_id=game_id)

    if not lobby.players:
        state().lobbies.pop(game_id, None)
        return

    await broadcast_lobby(
        lobby,
        lobby_event("player_left", {
            "player_id": leaving_player["player_id"],
            "name": leaving_player["name"],
            "host_player_id": state().sessions[lobby.host_session_id].player_id if lobby.host_session_id in state().sessions else None,
        }),
    )
    if was_host and lobby.host_session_id in state().sessions:
        new_host = state().sessions[lobby.host_session_id]
        await broadcast_lobby(
            lobby,
            lobby_event("host_changed", {
                "host_player_id": new_host.player_id,
                "name": new_host.name,
            }),
        )


def schedule_reconnect_grace(session_id: str, game_id: str) -> None:
    state().disconnect_lobbies[session_id] = game_id
    state().disconnect_deadlines[session_id] = time.time() + reconnect_grace_seconds()


async def tick(check_presence: bool):
    changed = False
    active = list(state().lobbies.values())
    if check_presence and runtime.store:
        absent = await cm.missing_by_game(active)
    for lobby in active:
        transition = advance_match(lobby)
        if transition == "question":
            await broadcast_lobby(lobby, lobby_event("question", question_payload(lobby, state().sessions)))
            changed = True
        elif transition == "match_finished":
            queue_result(lobby)
            await broadcast_lobby(lobby, lobby_event("match_finished", finished_payload(lobby)))
            await broadcast_lobby_state(lobby)
            changed = True

        if check_presence and runtime.store:
            missing = absent.get(lobby.id, set())
            for sid in lobby.connected - missing:
                if time.time() - state().last_seen.get(sid, 0) > runtime.store.ttl / 2:
                    state().touch(sid)
                    changed = True
            for sid in missing:
                lobby.mark_disconnected(sid)
                schedule_reconnect_grace(sid, lobby.id)
                changed = True
            if missing:
                await broadcast_lobby_state(lobby)

    for sid, deadline in list(state().disconnect_deadlines.items()):
        if time.time() < deadline:
            continue
        changed = True
        game_id = state().disconnect_lobbies.get(sid)
        cancel_reconnect_task(sid)
        session = state().sessions.get(sid)
        if session and session.lobby_id == game_id and not await cm.present(sid, game_id):
            await remove_player_from_lobby(sid)
    if not changed:
        return runtime.UNCHANGED


async def presence_sweeper() -> None:
    next_check = 0
    while True:
        await asyncio.sleep(0.1)
        try:
            check = time.monotonic() >= next_check
            await transact(tick, check)
            if check:
                next_check = time.monotonic() + 3
        except Exception:
            logging.exception("Game maintenance failed, retrying")
            await asyncio.sleep(1)


async def leave_current_lobby_if_needed(session: Session, next_game_id: str | None = None) -> None:
    if session.lobby_id and session.lobby_id != next_game_id:
        await remove_player_from_lobby(session.session_id)


@app.get("/api/health")
def health() -> ResponseEnvelope[dict]:
    return ResponseEnvelope(status="ok", data={"healthy": True}, error=None)


@app.get("/api/start_session")
async def start_session(
    request: Request,
    response: Response,
    session_id: Annotated[str | None, Cookie()] = None,
) -> ResponseEnvelope[None]:
    async def ensure_session():
        if session_id and session_id in state().sessions:
            return session_id
        new_id = secrets.token_urlsafe(32)
        state().sessions[new_id] = Session(new_id)
        return new_id

    session_id = await transact(ensure_session, session_id=session_id)
    https = request_is_https(request)
    response.set_cookie(
        key="session_id",
        value=session_id,
        # SECURITY CRITICAL SETTINGS:
        httponly=True,  # Prevents JavaScript from reading this (stops XSS)
        secure=https,    # Only sends cookie over HTTPS, including Render's forwarded proto
        samesite="none" if https else "lax",
        max_age=3600    # Cookie expires in 1 hour (persistence)
    )

    return ResponseEnvelope(status="success", data=None, error=None)


@app.post("/api/create_game", status_code=201)
@transactional
async def create_game(
    game: CreateGame,
    account_id: Annotated[int | None, Depends(accounts.account_id)],
    session_id: Annotated[str | None, Cookie()] = None,
) -> ResponseEnvelope[GameIdData]:
    current_session = require_session(session_id)
    host_name = require_player_name(game.player_name)
    settings = parse_lobby_settings(
        win_mode=game.win_mode,
        target_score=game.target_score,
        time_limit_seconds=game.time_limit_seconds,
        difficulty=game.difficulty,
        require_all=True,
    )

    await leave_current_lobby_if_needed(current_session)
    current_session.account_id = account_id

    # Generate unique id for lobby
    uuid = get_random_string()
    while uuid in state().lobbies:
        uuid = get_random_string()

    # Create player and add host
    new_lobby = Lobby(
        uuid,
        win_mode=settings["win_mode"],
        target_score=settings["target_score"],
        time_limit_seconds=settings["time_limit_seconds"],
        difficulty=settings["difficulty"],
    )
    new_lobby.add_player(session_id)
    state().lobbies[uuid] = new_lobby

    current_session.set_lobby(uuid)
    current_session.set_name(host_name)
    if runtime.store:
        schedule_reconnect_grace(session_id, uuid)

    return ResponseEnvelope(
        status="success",
        data=GameIdData(game_id=uuid),
        error=None,
    )


@app.post("/api/join_game")
@transactional
async def join_game(
    game: CreateGame,
    account_id: Annotated[int | None, Depends(accounts.account_id)],
    session_id: Annotated[str | None, Cookie()] = None,
) -> ResponseEnvelope[GameIdData]:
    current_session = require_session(session_id)
    name = require_player_name(game.player_name)
    game_id = require_game_id(game.game_id)

    if game_id not in state().lobbies:
        raise HTTPException(status_code=404, detail="Lobby does not exist.")

    lobby = state().lobbies[game_id]
    if not lobby.is_member(session_id) and not lobby.is_joinable():
        raise HTTPException(status_code=400, detail="Match already in progress.")

    if not lobby.is_member(session_id):
        if account_id is not None and any(
            state().sessions[sid].account_id == account_id for sid in lobby.players
        ):
            raise HTTPException(status_code=409, detail="This account is already in the lobby.")
        await leave_current_lobby_if_needed(current_session, next_game_id=game_id)
        current_session.account_id = account_id
        if runtime.store:
            schedule_reconnect_grace(session_id, game_id)

    is_new_player = lobby.add_player(session_id)
    previous_name = current_session.name
    current_session.set_lobby(game_id)
    current_session.set_name(name)

    if is_new_player:
        await broadcast_lobby(
            lobby,
            lobby_event("player_joined", {"player": player_payload(current_session, lobby)}),
            exclude=session_id,
        )
    elif previous_name != name:
        await broadcast_lobby(
            lobby,
            lobby_event("player_name_updated", {
                "player_id": current_session.player_id,
                "name": name,
            }),
            exclude=session_id,
        )

    return ResponseEnvelope(
        status="success",
        data=GameIdData(game_id=game_id),
        error=None,
    )


@app.get("/api/lobby/{game_id}")
@transactional
async def get_lobby(game_id: str, session_id: Annotated[str | None, Cookie()] = None) -> ResponseEnvelope[LobbyStateData]:
    current_session = require_session(session_id)
    normalized_id = require_game_id(game_id)
    lobby = require_lobby_membership(current_session, normalized_id)
    snapshot = lobby_state_payload(lobby, current_session)
    return ResponseEnvelope(
        status="success",
        data=lobby_state_model(snapshot),
        error=None,
    )


@app.post("/api/leave_game")
@transactional
async def leave_game(session_id: Annotated[str | None, Cookie()] = None) -> ResponseEnvelope[None]:
    current_session = require_session(session_id)
    if not current_session.lobby_id:
        raise HTTPException(status_code=404, detail="You are not in a lobby.")
    await remove_player_from_lobby(current_session.session_id, notify_self=True)
    return ResponseEnvelope(status="success", data=None, error=None)


async def reject_websocket(websocket: WebSocket, message: str, close_code: int) -> None:
    await websocket.accept()
    await websocket.send_json(lobby_event("error", {"message": message}))
    await websocket.close(code=close_code)


async def handle_submit_answer(websocket: WebSocket, lobby: Lobby, session: Session, payload: dict) -> None:
    question_id = payload.get("question_id")
    if not isinstance(question_id, str) or not question_id.strip():
        await cm.reply(websocket, lobby_event("error", {"message": "question_id is required."}))
        return

    parsed_answer = parse_answer(payload.get("answer"))
    if parsed_answer is None:
        await cm.reply(websocket, lobby_event("error", {"message": "answer must be an integer."}))
        return

    question_id = question_id.strip()
    winner_payload = None
    next_question_payload = None
    finished = None
    feedback = None
    scores_updated = None
    stale = False

    async with lobby.lock:
        active = lobby.question
        if (
            lobby.status != MATCH_IN_PROGRESS
            or lobby.timer_expired()
            or active is None
            or active.question_id != question_id
            or question_id in lobby.claimed_question_ids
        ):
            stale = True
        elif parsed_answer != active.answer:
            penalty = lobby.record_wrong_guess(session.session_id)
            current_score = lobby.scores.get(session.session_id, 0)
            feedback = {
                "question_id": question_id,
                "correct": False,
                "penalty": penalty,
                "score": current_score,
                "message": "Incorrect. -1 point." if penalty else "Incorrect. Try again.",
            }
            if penalty:
                scores_updated = {
                    "scores": lobby.scores_payload(state().sessions),
                    "player_id": session.player_id,
                    "penalty": penalty,
                }
        else:
            lobby.claimed_question_ids.add(question_id)
            new_score = lobby.record_correct_win(session.session_id)
            lobby.last_winner_player_id = session.player_id
            winner_payload = {
                "question_id": question_id,
                "round": active.round_number,
                "winner_player_id": session.player_id,
                "winner_name": session.name,
                "scores": lobby.scores_payload(state().sessions),
            }
            feedback = {
                "question_id": question_id,
                "correct": True,
                "penalty": 0,
                "score": new_score,
                "message": "Correct!",
            }
            if lobby.player_reached_target(session.session_id):
                lobby.finish_match(FINISH_TARGET_SCORE)
                queue_result(lobby)
                finished = finished_payload(lobby)
            else:
                lobby.start_next_question()
                next_question_payload = question_payload(lobby, state().sessions)

    if stale:
        await cm.reply(websocket, lobby_event("answer_feedback", {
            "question_id": question_id,
            "correct": False,
            "ignored": True,
            "message": "That question is no longer active.",
        }))
        return

    if feedback is not None:
        await cm.reply(websocket, lobby_event("answer_feedback", feedback))

    if scores_updated is not None:
        await broadcast_lobby(lobby, lobby_event("scores_updated", scores_updated))

    if winner_payload is None:
        return

    # Keep round_won / question / match_finished in order when two wins land
    # back-to-back. State mutation stays on lobby.lock; this lock only
    # serializes the follow-up broadcasts for this lobby.
    async with lobby.broadcast_lock:
        await broadcast_lobby(lobby, lobby_event("round_won", winner_payload))
        if next_question_payload is not None:
            await broadcast_lobby(lobby, lobby_event("question", next_question_payload))
        if finished is not None:
            await broadcast_lobby(lobby, lobby_event("match_finished", finished))
            await broadcast_lobby_state(lobby)


async def dispatch(websocket, game_id, session_id, message):
    event_type = message.get("type")
    payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}

    # Session or lobby may have changed while the socket was open.
    if session_id not in state().sessions or game_id not in state().lobbies:
        await cm.reply(websocket, lobby_event("error", {"message": "Lobby is no longer available."}))
        await cm.close_socket(websocket, code=WS_CLOSE_NOT_FOUND)
        return True

    current_session = state().sessions[session_id]
    lobby = state().lobbies[game_id]
    if current_session.lobby_id != game_id or not lobby.is_member(session_id):
        await cm.reply(websocket, lobby_event("error", {"message": "Session does not belong to this lobby."}))
        await cm.close_socket(websocket, code=WS_CLOSE_FORBIDDEN)
        return True

    if event_type == "ping":
        await cm.reply(websocket, lobby_event("pong", {}))
    elif event_type == "sync":
        await cm.reply(websocket, lobby_event("lobby_state", lobby_state_payload(lobby, current_session)))
    elif event_type == "update_name":
        new_name = payload.get("player_name")
        if not isinstance(new_name, str) or not new_name.strip():
            await cm.reply(websocket, lobby_event("error", {"message": "player_name is required."}))
            return
        new_name = new_name.strip()
        current_session.set_name(new_name)
        await broadcast_lobby(
            lobby,
            lobby_event("player_name_updated", {
                "player_id": current_session.player_id,
                "name": new_name,
            }),
        )
    elif event_type == "leave_lobby":
        await remove_player_from_lobby(session_id, notify_self=True)
        await cm.close_socket(websocket, code=1000)
        return True
    elif event_type == "update_settings":
        if lobby.host_session_id != session_id:
            await cm.reply(websocket, lobby_event("error", {"message": "Only the host can change match settings."}))
            return
        async with lobby.lock:
            try:
                settings = settings_from_payload(payload)
                lobby.apply_settings(
                    win_mode=settings.get("win_mode"),
                    target_score=settings.get("target_score"),
                    time_limit_seconds=settings.get("time_limit_seconds"),
                    difficulty=settings.get("difficulty"),
                )
            except ValueError as exc:
                await cm.reply(websocket, lobby_event("error", {"message": str(exc)}))
                return
        await broadcast_lobby_state(lobby)
    elif event_type == "start_match":
        async with lobby.lock:
            error = await start_match_for_lobby(lobby, current_session, payload)
            started = countdown_payload(lobby) if error is None else None
        if error:
            await cm.reply(websocket, lobby_event("error", {"message": error}))
            return
        await broadcast_lobby(lobby, lobby_event("match_countdown", started))
    elif event_type == "play_again":
        async with lobby.lock:
            error = await start_match_for_lobby(
                lobby,
                current_session,
                payload,
                require_finished=True,
            )
            started = countdown_payload(lobby) if error is None else None
        if error:
            await cm.reply(websocket, lobby_event("error", {"message": error}))
            return
        await broadcast_lobby(lobby, lobby_event("match_countdown", started))
    elif event_type == "submit_answer":
        await handle_submit_answer(websocket, lobby, current_session, payload)
    elif event_type == "return_to_lobby":
        if lobby.host_session_id != session_id:
            await cm.reply(websocket, lobby_event("error", {"message": "Only the host can return the lobby to waiting."}))
            return
        async with lobby.lock:
            if lobby.status not in (MATCH_FINISHED, MATCH_WAITING):
                await cm.reply(websocket, lobby_event("error", {"message": "The match is still in progress."}))
                return
            lobby.reset_match()
        await broadcast_lobby(lobby, lobby_event("returned_to_lobby", {"game_id": game_id, "status": MATCH_WAITING}))
        await broadcast_lobby_state(lobby)
    else:
        await cm.reply(websocket, lobby_event("error", {"message": "Unknown event type."}))


async def validate_socket(session_id, game_id):
    if not session_id or session_id not in state().sessions:
        return "Session does not exist.", WS_CLOSE_UNAUTHORIZED
    if game_id not in state().lobbies:
        return "Lobby does not exist.", WS_CLOSE_NOT_FOUND
    if state().sessions[session_id].lobby_id != game_id or not state().lobbies[game_id].is_member(session_id):
        return "Session does not belong to this lobby.", WS_CLOSE_FORBIDDEN


async def attach(websocket, game_id, session_id):
    error = await validate_socket(session_id, game_id)
    if error:
        return error
    lobby = state().lobbies[game_id]
    cancel_reconnect_task(session_id)
    lobby.mark_connected(session_id)
    snapshot = lobby_state_payload(lobby, state().sessions[session_id])
    await cm.reply(websocket, lobby_event("lobby_state", snapshot))
    for member_id in list(lobby.players):
        if member_id != session_id:
            await send_lobby_state(member_id, lobby)


async def detach(game_id, session_id):
    if await validate_socket(session_id, game_id) or await cm.present(session_id, game_id):
        return runtime.UNCHANGED
    lobby = state().lobbies[game_id]
    lobby.mark_disconnected(session_id)
    schedule_reconnect_grace(session_id, game_id)
    await broadcast_lobby_state(lobby)


@app.websocket("/ws/{game_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    game_id: str,
    session_id: Annotated[str | None, Cookie()] = None,
):
    origin = websocket.headers.get("origin")
    host = websocket.headers.get("host")
    if origin and origin not in cors_origins() and origin not in (f"https://{host}", f"http://{host}"):
        await reject_websocket(websocket, "Origin is not allowed.", WS_CLOSE_FORBIDDEN)
        return
    error = await transact(validate_socket, session_id, game_id, readonly=True)
    if error:
        await reject_websocket(websocket, *error)
        return

    await websocket.accept()
    await cm.register_socket(session_id, websocket, game_id)
    try:
        error = await transact(attach, websocket, game_id, session_id, session_id=session_id)
        if error:
            await websocket.close(code=error[1])
            return
        while True:
            try:
                message = await websocket.receive_json()
            except ValueError:
                message = None
            if not isinstance(message, dict) or "type" not in message:
                await websocket.send_json(lobby_event("error", {"message": "Invalid message."}))
                continue
            closed = await transact(
                dispatch, websocket, game_id, session_id, message, session_id=session_id
            )
            if closed:
                await cm.wait_closed(websocket)
                return
    except WebSocketDisconnect:
        pass
    finally:
        await cm.unregister_socket(session_id, websocket)
        await transact(detach, game_id, session_id)


STATIC_DIR = resolve_static_dir()
if STATIC_DIR is not None:
    assets_dir = STATIC_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

    @app.get("/")
    async def spa_index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str):
        if full_path == "api" or full_path.startswith("api/") or full_path == "ws" or full_path.startswith("ws/"):
            raise HTTPException(status_code=404, detail="Not found.")

        candidate = (STATIC_DIR / full_path).resolve()
        try:
            candidate.relative_to(STATIC_DIR)
        except ValueError:
            raise HTTPException(status_code=404, detail="Not found.")

        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(STATIC_DIR / "index.html")


if __name__ == "__main__":
    ssl_key_abs = resolve_ssl_file(os.getenv("SSL_KEY_FILE"))
    ssl_cert_abs = resolve_ssl_file(os.getenv("SSL_CERT_FILE"))
    use_ssl = ssl_key_abs is not None and ssl_cert_abs is not None

    run_kwargs = {
        "app": "main:app",
        "host": "0.0.0.0",
        "port": server_port(),
        "proxy_headers": True,
        "forwarded_allow_ips": "*",
        "workers": int(os.getenv("WEB_CONCURRENCY", "1")) if os.getenv("REDIS_URL") else 1,
    }
    if use_ssl:
        print(f"Loading SSL key from: {ssl_key_abs}")
        run_kwargs["ssl_keyfile"] = str(ssl_key_abs)
        run_kwargs["ssl_certfile"] = str(ssl_cert_abs)

    uvicorn.run(**run_kwargs)
