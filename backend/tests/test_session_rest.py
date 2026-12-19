from fastapi.testclient import TestClient

import main
from tests.conftest import create_lobby, start_session


def test_health_returns_ok_envelope_without_creating_session(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "data": {"healthy": True}, "error": None}
    assert "session_id" not in response.cookies
    assert main.sessions == {}


def test_start_session_mints_cookie_and_success_envelope(client):
    response = client.get("/api/start_session")
    assert response.status_code == 200
    body = response.json()
    assert body == {"status": "success", "data": None, "error": None}
    assert "session_id" in response.cookies
    assert response.cookies["session_id"] in main.sessions


def test_start_session_is_idempotent_and_preserves_name_and_lobby(client):
    game_id = create_lobby(client, "Ada")
    first_cookie = client.cookies.get("session_id")
    session = main.sessions[first_cookie]
    assert session.name == "Ada"
    assert session.lobby_id == game_id

    second = client.get("/api/start_session")
    assert second.status_code == 200
    assert second.json()["status"] == "success"
    assert client.cookies.get("session_id") == first_cookie
    reused = main.sessions[first_cookie]
    assert reused.name == "Ada"
    assert reused.lobby_id == game_id
    assert reused.player_id == session.player_id

    lobby = client.get(f"/api/lobby/{game_id}")
    assert lobby.status_code == 200
    assert lobby.json()["data"]["you"]["name"] == "Ada"


def test_create_game_returns_201_and_game_id(client):
    start_session(client)
    response = client.post("/api/create_game", json={"player_name": "Ada"})
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "success"
    assert body["error"] is None
    assert isinstance(body["data"]["game_id"], str)
    assert body["data"]["game_id"]
    assert body["data"]["game_id"] in main.lobbies
    lobby = main.lobbies[body["data"]["game_id"]]
    assert lobby.target_score == 15
    assert lobby.difficulty == "medium"
    assert lobby.win_mode == "target_score"


def test_create_game_requires_session_and_player_name(client):
    missing_session = client.post("/api/create_game", json={"player_name": "Ada"})
    assert missing_session.status_code == 404
    assert missing_session.json() == {
        "status": "error",
        "data": None,
        "error": "Session does not exist.",
    }

    start_session(client)
    empty_name = client.post("/api/create_game", json={"player_name": "   "})
    assert empty_name.status_code == 400
    assert empty_name.json()["status"] == "error"
    assert empty_name.json()["data"] is None
    assert "player_name" in empty_name.json()["error"]

    missing_name = client.post("/api/create_game", json={})
    assert missing_name.status_code == 400
    assert missing_name.json()["status"] == "error"


def test_join_game_valid_missing_and_invalid_cases(client):
    game_id = create_lobby(client, "Ada")

    guest = TestClient(main.app, base_url="https://testserver")
    start_session(guest)
    joined = guest.post("/api/join_game", json={"player_name": "Bea", "game_id": game_id})
    assert joined.status_code == 200
    assert joined.json() == {
        "status": "success",
        "data": {"game_id": game_id},
        "error": None,
    }

    missing_id = guest.post("/api/join_game", json={"player_name": "Bea"})
    assert missing_id.status_code == 400
    assert missing_id.json()["status"] == "error"
    assert "game_id" in missing_id.json()["error"]

    empty_id = guest.post("/api/join_game", json={"player_name": "Bea", "game_id": "  "})
    assert empty_id.status_code == 400
    assert empty_id.json()["error"] == "game_id is required."

    unknown = guest.post("/api/join_game", json={"player_name": "Bea", "game_id": "NOPE"})
    assert unknown.status_code == 404
    assert unknown.json() == {
        "status": "error",
        "data": None,
        "error": "Lobby does not exist.",
    }

    no_session = TestClient(main.app, base_url="https://testserver")
    missing_session = no_session.post("/api/join_game", json={"player_name": "Cara", "game_id": game_id})
    assert missing_session.status_code == 404
    assert missing_session.json()["error"] == "Session does not exist."

    empty_name = guest.post("/api/join_game", json={"player_name": "", "game_id": game_id})
    assert empty_name.status_code == 400
    assert "player_name" in empty_name.json()["error"]
