import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import main


@pytest.fixture(autouse=True)
def reset_state(monkeypatch):
    monkeypatch.setenv("LOBBY_RECONNECT_GRACE_SECONDS", "0.25")
    main.lobbies.clear()
    main.sessions.clear()
    main.cm.active_connections.clear()
    main.disconnect_deadlines.clear()
    main.disconnect_lobbies.clear()
    yield
    main.lobbies.clear()
    main.sessions.clear()
    main.cm.active_connections.clear()
    main.disconnect_deadlines.clear()
    main.disconnect_lobbies.clear()


@pytest.fixture
def client():
    # HTTPS base URL is required so the Secure session cookie is stored and sent.
    with TestClient(main.app, base_url="https://testserver") as test_client:
        yield test_client


def start_session(client: TestClient) -> None:
    response = client.get("/api/start_session")
    assert response.status_code == 200
    assert response.json()["status"] == "success"


def create_lobby(client: TestClient, player_name: str = "Host") -> str:
    start_session(client)
    response = client.post("/api/create_game", json={"player_name": player_name})
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "success"
    return body["data"]["game_id"]


def join_lobby(client: TestClient, game_id: str, player_name: str = "Guest") -> None:
    start_session(client)
    response = client.post("/api/join_game", json={"player_name": player_name, "game_id": game_id})
    assert response.status_code == 200
    assert response.json()["data"]["game_id"] == game_id


def receive_until(ws, event_type: str, timeout_messages: int = 8) -> dict:
    for _ in range(timeout_messages):
        message = ws.receive_json()
        if message.get("type") == event_type:
            return message
    raise AssertionError(f"Did not receive event type {event_type}")


def lobby_websocket(client: TestClient, game_id: str):
    # Starlette's TestClient does not forward cookies on websocket_connect.
    cookie = None
    for stored in client.cookies.jar:
        if stored.name == "session_id":
            cookie = stored.value
            break
    cookies = {"session_id": cookie} if cookie else None
    return client.websocket_connect(f"/ws/{game_id}", cookies=cookies)


def test_websocket_rejects_unknown_session(client):
    game_id = create_lobby(client)
    stranger = TestClient(main.app, base_url="https://testserver")
    with stranger.websocket_connect(f"/ws/{game_id}") as ws:
        message = ws.receive_json()
        assert message["type"] == "error"
        assert message["payload"]["message"] == "Session does not exist."
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_websocket_rejects_missing_lobby(client):
    start_session(client)
    with lobby_websocket(client, "ZZZZ") as ws:
        message = ws.receive_json()
        assert message["type"] == "error"
        assert message["payload"]["message"] == "Lobby does not exist."
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_websocket_rejects_mismatched_lobby(client):
    host_lobby = create_lobby(client, "HostA")
    other = TestClient(main.app, base_url="https://testserver")
    other_lobby = create_lobby(other, "HostB")
    assert host_lobby != other_lobby

    with lobby_websocket(client, other_lobby) as ws:
        message = ws.receive_json()
        assert message["type"] == "error"
        assert message["payload"]["message"] == "Session does not belong to this lobby."
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_connect_sends_lobby_snapshot(client):
    game_id = create_lobby(client, "Ada")
    with lobby_websocket(client, game_id) as ws:
        message = ws.receive_json()
        assert message["type"] == "lobby_state"
        payload = message["payload"]
        assert payload["game_id"] == game_id
        assert payload["you"]["name"] == "Ada"
        assert payload["you"]["is_host"] is True
        assert payload["you"]["connected"] is True
        assert len(payload["players"]) == 1
        assert payload["players"][0]["name"] == "Ada"


def test_join_broadcasts_to_existing_players(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        join_lobby(guest, game_id, "Bea")
        joined = receive_until(host_ws, "player_joined")
        assert joined["payload"]["player"]["name"] == "Bea"
        assert joined["payload"]["player"]["is_host"] is False

        with lobby_websocket(guest, game_id) as guest_ws:
            snapshot = guest_ws.receive_json()
            assert snapshot["type"] == "lobby_state"
            names = [player["name"] for player in snapshot["payload"]["players"]]
            assert names == ["Ada", "Bea"]
            host_snapshot = receive_until(host_ws, "lobby_state")
            assert len(host_snapshot["payload"]["players"]) == 2


def test_name_update_broadcasts_to_lobby(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")

            guest_ws.send_json({"type": "update_name", "payload": {"player_name": "Beatrice"}})
            host_update = receive_until(host_ws, "player_name_updated")
            guest_update = receive_until(guest_ws, "player_name_updated")
            assert host_update["payload"]["name"] == "Beatrice"
            assert guest_update["payload"]["name"] == "Beatrice"


def test_intentional_leave_removes_player_and_promotes_host(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(guest, game_id) as guest_ws:
        guest_ws.receive_json()
        with lobby_websocket(client, game_id) as host_ws:
            host_ws.receive_json()
            receive_until(guest_ws, "lobby_state")

            host_ws.send_json({"type": "leave_lobby", "payload": {}})
            left_ack = receive_until(host_ws, "left_lobby")
            assert left_ack["payload"]["game_id"] == game_id

            left = receive_until(guest_ws, "player_left")
            assert left["payload"]["name"] == "Ada"
            host_changed = receive_until(guest_ws, "host_changed")
            assert host_changed["payload"]["name"] == "Bea"

    lobby_response = guest.get(f"/api/lobby/{game_id}")
    assert lobby_response.status_code == 200
    data = lobby_response.json()["data"]
    assert data["you"]["is_host"] is True
    assert [player["name"] for player in data["players"]] == ["Bea"]


def test_reconnect_with_valid_session_restores_player(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        first = host_ws.receive_json()
        host_player_id = first["payload"]["you"]["player_id"]

    # Brief disconnect should keep the player during the grace period.
    lobby_during_grace = client.get(f"/api/lobby/{game_id}")
    assert lobby_during_grace.status_code == 200
    names = [player["name"] for player in lobby_during_grace.json()["data"]["players"]]
    assert names == ["Ada", "Bea"]

    with lobby_websocket(client, game_id) as host_ws:
        restored = host_ws.receive_json()
        assert restored["type"] == "lobby_state"
        assert restored["payload"]["you"]["player_id"] == host_player_id
        assert restored["payload"]["you"]["name"] == "Ada"
        assert restored["payload"]["you"]["is_host"] is True
        assert len(restored["payload"]["players"]) == 2


def test_expired_disconnect_removes_player(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(guest, game_id) as guest_ws:
        guest_ws.receive_json()
        with lobby_websocket(client, game_id) as host_ws:
            host_ws.receive_json()
            receive_until(guest_ws, "lobby_state")

        # Host socket closed; wait past the short test grace period.
        time.sleep(0.6)
        left = receive_until(guest_ws, "player_left")
        assert left["payload"]["name"] == "Ada"

    lobby_response = guest.get(f"/api/lobby/{game_id}")
    assert lobby_response.status_code == 200
    data = lobby_response.json()["data"]
    assert [player["name"] for player in data["players"]] == ["Bea"]
    assert data["you"]["is_host"] is True


def test_get_lobby_requires_membership(client):
    game_id = create_lobby(client, "Ada")
    outsider = TestClient(main.app, base_url="https://testserver")
    start_session(outsider)

    missing = client.get("/api/lobby/NOPE")
    assert missing.status_code == 404
    assert missing.json() == {"status": "error", "data": None, "error": "Lobby does not exist."}

    forbidden = outsider.get(f"/api/lobby/{game_id}")
    assert forbidden.status_code == 404
    assert forbidden.json()["error"] == "You are not in this lobby."

    ok = client.get(f"/api/lobby/{game_id}")
    assert ok.status_code == 200
    assert ok.json()["status"] == "success"
    assert ok.json()["data"]["game_id"] == game_id


def test_websocket_ping_returns_pong(client):
    game_id = create_lobby(client, "Ada")
    with lobby_websocket(client, game_id) as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "lobby_state"
        ws.send_json({"type": "ping", "payload": {}})
        pong = ws.receive_json()
        assert pong == {"type": "pong", "payload": {}}


def test_leave_game_rest_endpoint(client):
    game_id = create_lobby(client, "Ada")
    response = client.post("/api/leave_game")
    assert response.status_code == 200
    assert response.json()["status"] == "success"

    missing = client.get(f"/api/lobby/{game_id}")
    assert missing.status_code == 404
