import uvicorn
import os
from typing import Annotated
from fastapi import FastAPI, WebSocket, Response, Cookie, HTTPException, WebSocketDisconnect, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from util import Lobby, Session
from util import get_random_string
from util import CreateGame, GameIdData, ResponseEnvelope, ConnectionManager
from typing import Dict
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from dotenv import load_dotenv

# Get the base directory of your project
BASE_DIR = Path(__file__).resolve().parent

# Load the .env file from the root
load_dotenv(BASE_DIR.parent / ".env")


origins = [
    "http://localhost:5173",
]

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

cm = ConnectionManager()

lobbies: Dict[str, Lobby] = {}
sessions: Dict[str, Session] = {}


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


@app.get("/api/start_session")
def start_session(response: Response, session_id: Annotated[str | None, Cookie()] = None) -> ResponseEnvelope[None]:
    # Reuse a valid existing session so name/lobby state is preserved.
    if not session_id or session_id not in sessions:
        session_id = get_random_string(8)
        while session_id in sessions:
            session_id = get_random_string(16)
        sessions[session_id] = Session(session_id)

    response.set_cookie(
        key="session_id",
        value=session_id,
        # SECURITY CRITICAL SETTINGS:
        httponly=True,  # Prevents JavaScript from reading this (stops XSS)
        secure=True,    # Only sends cookie over HTTPS
        samesite="none",  # Protects against CSRF attacks
        max_age=3600    # Cookie expires in 1 hour (persistence)
    )

    return ResponseEnvelope(status="success", data=None, error=None)


@app.post("/api/create_game", status_code=201)
def create_game(game: CreateGame, session_id: Annotated[str | None, Cookie()] = None) -> ResponseEnvelope[GameIdData]:
    current_session = require_session(session_id)
    host_name = require_player_name(game.player_name)

    # Generate unique id for lobby
    uuid = get_random_string()
    while uuid in lobbies:
        uuid = get_random_string()

    # Create player and add host
    new_lobby = Lobby(uuid)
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
def join_game(game: CreateGame, session_id: Annotated[str | None, Cookie()] = None) -> ResponseEnvelope[GameIdData]:
    current_session = require_session(session_id)
    name = require_player_name(game.player_name)
    game_id = require_game_id(game.game_id)

    if game_id not in lobbies:
        raise HTTPException(status_code=404, detail="Lobby does not exist.")

    lobbies[game_id].add_player(session_id)
    current_session.set_lobby(game_id)
    current_session.set_name(name)

    return ResponseEnvelope(
        status="success",
        data=GameIdData(game_id=game_id),
        error=None,
    )


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, session_id: Annotated[str | None, Cookie()] = None):
    if not session_id:
        raise HTTPException(
            status_code=403, detail="Session does not exist or not found.")
    await cm.connect(session_id, websocket)
    try:
        while True:
            data = await websocket.receive_text()
            # Find which lobby this session is in
            if session_id not in sessions:
                # Shouldn't happen because we validated above, but guard anyway
                raise HTTPException(status_code=403, detail="Session missing")

            current_session = sessions[session_id]
            game_id = getattr(current_session, 'lobby_id', None)
            if not game_id or game_id not in lobbies:
                # No lobby associated with this session
                await websocket.send_text("You are not in a game/lobby")
                continue

            current_game = lobbies[game_id]
            # Broadcast to all sessions in the lobby
            for session in current_game.players:
                await cm.send_to_session(session, data)
    except WebSocketDisconnect:
        cm.disconnect(session_id, websocket)

if __name__ == "__main__":
    # Get the relative path from .env (e.g., "certs/localhost-key.pem")
    key_rel_path = os.getenv("SSL_KEY_FILE")
    cert_rel_path = os.getenv("SSL_CERT_FILE")

    # Combine with Base Dir to get an Absolute Path
    # This is safer than simple relative strings because it works
    # no matter where you run the command from.
    ssl_key_abs = BASE_DIR.parent / key_rel_path
    ssl_cert_abs = BASE_DIR.parent / cert_rel_path

    print(f"🔒 Loading SSL Key from: {ssl_key_abs}")

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        ssl_keyfile=str(ssl_key_abs),   # Convert Path object to string
        ssl_certfile=str(ssl_cert_abs)
    )
