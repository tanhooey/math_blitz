import asyncio
import os
import time
from contextlib import asynccontextmanager
from typing import Annotated, Dict, Optional
from fastapi import FastAPI, WebSocket, Response, Cookie, HTTPException, WebSocketDisconnect, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from util import Lobby, Session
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
    ConnectionManager,
)
from util import lobby_event
from util.lobby import (
    FINISH_TARGET_SCORE,
    FINISH_TIME_UP,
    MATCH_COUNTDOWN,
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
    sweeper = asyncio.create_task(presence_sweeper())
    try:
        yield
    finally:
        sweeper.cancel()
        try:
            await sweeper
        except asyncio.CancelledError:
            pass
        for lobby in list(lobbies.values()):
            lobby.cancel_countdown()
            lobby.cancel_timer()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

cm = ConnectionManager()

lobbies: Dict[str, Lobby] = {}
sessions: Dict[str, Session] = {}
disconnect_deadlines: Dict[str, float] = {}
disconnect_lobbies: Dict[str, str] = {}

WS_CLOSE_UNAUTHORIZED = 4401
WS_CLOSE_FORBIDDEN = 4403
WS_CLOSE_NOT_FOUND = 4404


def reconnect_grace_seconds() -> float:
    try:
        return float(os.getenv("LOBBY_RECONNECT_GRACE_SECONDS", "8"))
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
    if not session_id or session_id not in sessions:
        raise HTTPException(status_code=404, detail="Session does not exist.")
    return sessions[session_id]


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
    if lobby.host_session_id and lobby.host_session_id in sessions:
        host_player_id = sessions[lobby.host_session_id].player_id
    match = lobby.match_payload(sessions)
    return {
        "game_id": lobby.id,
        "host_player_id": host_player_id,
        "you": player_payload(viewer, lobby),
        "players": lobby.snapshot_players(sessions),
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
        "scores": lobby.scores_payload(sessions),
        "leaderboard": lobby.leaderboard_payload(sessions),
        "win_mode": lobby.win_mode,
        "target_score": lobby.target_score,
        "time_limit_seconds": lobby.time_limit_seconds,
        "difficulty": lobby.difficulty,
        "finish_reason": lobby.finish_reason,
        "last_winner_player_id": lobby.last_winner_player_id,
        "status": lobby.status,
    }


def require_lobby_membership(session: Session, game_id: str) -> Lobby:
    if game_id not in lobbies:
        raise HTTPException(status_code=404, detail="Lobby does not exist.")
    lobby = lobbies[game_id]
    if session.lobby_id != game_id or not lobby.is_member(session.session_id):
        raise HTTPException(status_code=404, detail="You are not in this lobby.")
    return lobby


def cancel_reconnect_task(session_id: str) -> None:
    disconnect_deadlines.pop(session_id, None)
    disconnect_lobbies.pop(session_id, None)


async def broadcast_lobby(lobby: Lobby, message: dict, exclude: str | None = None) -> None:
    await cm.broadcast(list(lobby.players), message, exclude=exclude)


async def send_lobby_state(session_id: str, lobby: Lobby) -> None:
    session = sessions.get(session_id)
    if session is None:
        return
    await cm.send_json(session_id, lobby_event("lobby_state", lobby_state_payload(lobby, session)))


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
        "scores": lobby.scores_payload(sessions),
    }


async def run_match_timer(game_id: str, match_id: str, duration_seconds: float) -> None:
    try:
        await asyncio.sleep(duration_seconds)
    except asyncio.CancelledError:
        return

    lobby = lobbies.get(game_id)
    if lobby is None:
        return

    finished = None
    async with lobby.lock:
        if lobby.match_id != match_id or lobby.status != MATCH_IN_PROGRESS:
            return
        if lobby.win_mode != "timer":
            return
        lobby.finish_match(FINISH_TIME_UP)
        finished = finished_payload(lobby)

    if finished is not None:
        await broadcast_lobby(lobby, lobby_event("match_finished", finished))
        await broadcast_lobby_state(lobby)


async def run_match_countdown(game_id: str, match_id: str) -> None:
    delay = match_countdown_seconds()
    try:
        if delay > 0:
            await asyncio.sleep(delay)
        else:
            await asyncio.sleep(0)
    except asyncio.CancelledError:
        return

    lobby = lobbies.get(game_id)
    if lobby is None:
        return

    timer_duration = None
    async with lobby.lock:
        if lobby.match_id != match_id or lobby.status != MATCH_COUNTDOWN:
            return
        question = lobby.start_next_question()
        if lobby.win_mode == "timer":
            timer_duration = match_time_limit_seconds(lobby.time_limit_seconds)
            lobby.start_match_timer(timer_duration)
            lobby.timer_task = asyncio.create_task(run_match_timer(lobby.id, match_id, timer_duration))
        payload = {
            **question.public_payload(),
            "scores": lobby.scores_payload(sessions),
            "status": lobby.status,
            "win_mode": lobby.win_mode,
            "target_score": lobby.target_score,
            "time_limit_seconds": lobby.time_limit_seconds,
            "ends_at": lobby.timer_ends_at,
            "remaining_seconds": lobby.remaining_seconds(),
        }

    await broadcast_lobby(lobby, lobby_event("question", payload))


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
    delay = match_countdown_seconds()
    lobby.countdown_seconds = int(delay) if delay >= 1 else (1 if delay > 0 else 0)
    match_id = lobby.match_id
    lobby.countdown_task = asyncio.create_task(run_match_countdown(lobby.id, match_id))
    return None


async def remove_player_from_lobby(session_id: str, *, notify_self: bool = False) -> None:
    session = sessions.get(session_id)
    if session is None or not session.lobby_id:
        return

    game_id = session.lobby_id
    lobby = lobbies.get(game_id)
    cancel_reconnect_task(session_id)

    if lobby is None or not lobby.is_member(session_id):
        session.set_lobby(None)
        return

    leaving_player = player_payload(session, lobby)
    was_host = lobby.host_session_id == session_id
    lobby.remove_player(session_id)
    session.set_lobby(None)

    if notify_self:
        await cm.send_json(session_id, lobby_event("left_lobby", {"game_id": game_id}))

    if not lobby.players:
        lobby.cancel_countdown()
        lobby.cancel_timer()
        lobbies.pop(game_id, None)
        return

    await broadcast_lobby(
        lobby,
        lobby_event("player_left", {
            "player_id": leaving_player["player_id"],
            "name": leaving_player["name"],
            "host_player_id": sessions[lobby.host_session_id].player_id if lobby.host_session_id in sessions else None,
        }),
    )
    if was_host and lobby.host_session_id in sessions:
        new_host = sessions[lobby.host_session_id]
        await broadcast_lobby(
            lobby,
            lobby_event("host_changed", {
                "host_player_id": new_host.player_id,
                "name": new_host.name,
            }),
        )


def schedule_reconnect_grace(session_id: str, game_id: str) -> None:
    disconnect_lobbies[session_id] = game_id
    disconnect_deadlines[session_id] = time.monotonic() + reconnect_grace_seconds()


async def presence_sweeper() -> None:
    while True:
        await asyncio.sleep(0.1)
        now = time.monotonic()
        expired = [
            session_id
            for session_id, deadline in list(disconnect_deadlines.items())
            if now >= deadline
        ]
        for session_id in expired:
            game_id = disconnect_lobbies.get(session_id)
            cancel_reconnect_task(session_id)
            if cm.is_connected(session_id):
                continue
            session = sessions.get(session_id)
            if session is None or (game_id and session.lobby_id != game_id):
                continue
            await remove_player_from_lobby(session_id)


async def leave_current_lobby_if_needed(session: Session, next_game_id: str | None = None) -> None:
    if session.lobby_id and session.lobby_id != next_game_id:
        await remove_player_from_lobby(session.session_id)


@app.get("/api/health")
def health() -> ResponseEnvelope[dict]:
    return ResponseEnvelope(status="ok", data={"healthy": True}, error=None)


@app.get("/api/start_session")
def start_session(
    request: Request,
    response: Response,
    session_id: Annotated[str | None, Cookie()] = None,
) -> ResponseEnvelope[None]:
    # Reuse a valid existing session so name/lobby state is preserved.
    if not session_id or session_id not in sessions:
        session_id = get_random_string(8)
        while session_id in sessions:
            session_id = get_random_string(16)
        sessions[session_id] = Session(session_id)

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
async def create_game(game: CreateGame, session_id: Annotated[str | None, Cookie()] = None) -> ResponseEnvelope[GameIdData]:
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

    # Generate unique id for lobby
    uuid = get_random_string()
    while uuid in lobbies:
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
    lobbies[uuid] = new_lobby

    current_session.set_lobby(uuid)
    current_session.set_name(host_name)

    return ResponseEnvelope(
        status="success",
        data=GameIdData(game_id=uuid),
        error=None,
    )


@app.post("/api/join_game")
async def join_game(game: CreateGame, session_id: Annotated[str | None, Cookie()] = None) -> ResponseEnvelope[GameIdData]:
    current_session = require_session(session_id)
    name = require_player_name(game.player_name)
    game_id = require_game_id(game.game_id)

    if game_id not in lobbies:
        raise HTTPException(status_code=404, detail="Lobby does not exist.")

    lobby = lobbies[game_id]
    if not lobby.is_member(session_id) and not lobby.is_joinable():
        raise HTTPException(status_code=400, detail="Match already in progress.")

    await leave_current_lobby_if_needed(current_session, next_game_id=game_id)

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
def get_lobby(game_id: str, session_id: Annotated[str | None, Cookie()] = None) -> ResponseEnvelope[LobbyStateData]:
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
        await websocket.send_json(lobby_event("error", {"message": "question_id is required."}))
        return

    parsed_answer = parse_answer(payload.get("answer"))
    if parsed_answer is None:
        await websocket.send_json(lobby_event("error", {"message": "answer must be an integer."}))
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
                    "scores": lobby.scores_payload(sessions),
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
                "scores": lobby.scores_payload(sessions),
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
                finished = finished_payload(lobby)
            else:
                next_question = lobby.start_next_question()
                next_question_payload = {
                    **next_question.public_payload(),
                    "scores": lobby.scores_payload(sessions),
                    "status": lobby.status,
                    "win_mode": lobby.win_mode,
                    "target_score": lobby.target_score,
                    "time_limit_seconds": lobby.time_limit_seconds,
                    "ends_at": lobby.timer_ends_at,
                    "remaining_seconds": lobby.remaining_seconds(),
                }

    if stale:
        await websocket.send_json(lobby_event("answer_feedback", {
            "question_id": question_id,
            "correct": False,
            "ignored": True,
            "message": "That question is no longer active.",
        }))
        return

    if feedback is not None:
        await websocket.send_json(lobby_event("answer_feedback", feedback))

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


@app.websocket("/ws/{game_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    game_id: str,
    session_id: Annotated[str | None, Cookie()] = None,
):
    if not session_id or session_id not in sessions:
        await reject_websocket(websocket, "Session does not exist.", WS_CLOSE_UNAUTHORIZED)
        return

    if game_id not in lobbies:
        await reject_websocket(websocket, "Lobby does not exist.", WS_CLOSE_NOT_FOUND)
        return

    current_session = sessions[session_id]
    lobby = lobbies[game_id]
    if current_session.lobby_id != game_id or not lobby.is_member(session_id):
        await reject_websocket(websocket, "Session does not belong to this lobby.", WS_CLOSE_FORBIDDEN)
        return

    await websocket.accept()
    cancel_reconnect_task(session_id)
    cm.register(session_id, websocket)
    lobby.mark_connected(session_id)

    await websocket.send_json(lobby_event("lobby_state", lobby_state_payload(lobby, current_session)))
    # Each remaining member gets a snapshot tailored to them so `you` stays correct.
    for member_id in list(lobby.players):
        if member_id == session_id:
            continue
        await send_lobby_state(member_id, lobby)

    try:
        while True:
            try:
                message = await websocket.receive_json()
            except WebSocketDisconnect:
                raise
            except Exception:
                await websocket.send_json(lobby_event("error", {"message": "Invalid message."}))
                continue

            if not isinstance(message, dict) or "type" not in message:
                await websocket.send_json(lobby_event("error", {"message": "Invalid message."}))
                continue

            event_type = message.get("type")
            payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}

            # Session or lobby may have changed while the socket was open.
            if session_id not in sessions or game_id not in lobbies:
                await websocket.send_json(lobby_event("error", {"message": "Lobby is no longer available."}))
                await websocket.close(code=WS_CLOSE_NOT_FOUND)
                return

            current_session = sessions[session_id]
            lobby = lobbies[game_id]
            if current_session.lobby_id != game_id or not lobby.is_member(session_id):
                await websocket.send_json(lobby_event("error", {"message": "Session does not belong to this lobby."}))
                await websocket.close(code=WS_CLOSE_FORBIDDEN)
                return

            if event_type == "ping":
                await websocket.send_json(lobby_event("pong", {}))
            elif event_type == "sync":
                await websocket.send_json(lobby_event("lobby_state", lobby_state_payload(lobby, current_session)))
            elif event_type == "update_name":
                new_name = payload.get("player_name")
                if not isinstance(new_name, str) or not new_name.strip():
                    await websocket.send_json(lobby_event("error", {"message": "player_name is required."}))
                    continue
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
                await websocket.close()
                return
            elif event_type == "update_settings":
                if lobby.host_session_id != session_id:
                    await websocket.send_json(lobby_event("error", {"message": "Only the host can change match settings."}))
                    continue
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
                        await websocket.send_json(lobby_event("error", {"message": str(exc)}))
                        continue
                await broadcast_lobby_state(lobby)
            elif event_type == "start_match":
                async with lobby.lock:
                    error = await start_match_for_lobby(lobby, current_session, payload)
                    started = countdown_payload(lobby) if error is None else None
                if error:
                    await websocket.send_json(lobby_event("error", {"message": error}))
                    continue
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
                    await websocket.send_json(lobby_event("error", {"message": error}))
                    continue
                await broadcast_lobby(lobby, lobby_event("match_countdown", started))
            elif event_type == "submit_answer":
                await handle_submit_answer(websocket, lobby, current_session, payload)
            elif event_type == "return_to_lobby":
                if lobby.host_session_id != session_id:
                    await websocket.send_json(lobby_event("error", {"message": "Only the host can return the lobby to waiting."}))
                    continue
                async with lobby.lock:
                    if lobby.status not in (MATCH_FINISHED, MATCH_WAITING):
                        await websocket.send_json(lobby_event("error", {"message": "The match is still in progress."}))
                        continue
                    lobby.reset_match()
                await broadcast_lobby(lobby, lobby_event("returned_to_lobby", {"game_id": game_id, "status": MATCH_WAITING}))
                await broadcast_lobby_state(lobby)
            else:
                await websocket.send_json(lobby_event("error", {"message": "Unknown event type."}))
    except WebSocketDisconnect:
        pass
    finally:
        cm.disconnect(session_id, websocket)
        current_lobby = lobbies.get(game_id)
        current_session = sessions.get(session_id)
        if (
            current_lobby is not None
            and current_session is not None
            and current_session.lobby_id == game_id
            and current_lobby.is_member(session_id)
            and not cm.is_connected(session_id)
        ):
            current_lobby.mark_disconnected(session_id)
            for member_id in list(current_lobby.players):
                await send_lobby_state(member_id, current_lobby)
            schedule_reconnect_grace(session_id, game_id)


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
        "workers": 1,
    }
    if use_ssl:
        print(f"Loading SSL key from: {ssl_key_abs}")
        run_kwargs["ssl_keyfile"] = str(ssl_key_abs)
        run_kwargs["ssl_certfile"] = str(ssl_cert_abs)

    uvicorn.run(**run_kwargs)
