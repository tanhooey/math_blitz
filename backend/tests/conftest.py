import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture(autouse=True)
def reset_app_state(monkeypatch):
    monkeypatch.setenv("LOBBY_RECONNECT_GRACE_SECONDS", "0.25")
    monkeypatch.setenv("MATCH_COUNTDOWN_SECONDS", "0")
    for lobby in list(main.lobbies.values()):
        lobby.cancel_countdown()
    main.lobbies.clear()
    main.sessions.clear()
    main.cm.active_connections.clear()
    main.disconnect_deadlines.clear()
    main.disconnect_lobbies.clear()
    yield
    for lobby in list(main.lobbies.values()):
        lobby.cancel_countdown()
    main.lobbies.clear()
    main.sessions.clear()
    main.cm.active_connections.clear()
    main.disconnect_deadlines.clear()
    main.disconnect_lobbies.clear()


@pytest.fixture
def client():
    with TestClient(main.app, base_url="https://testserver") as test_client:
        yield test_client


def start_session(client: TestClient) -> None:
    response = client.get("/api/start_session")
    assert response.status_code == 200
    assert response.json()["status"] == "success"


def create_lobby(client: TestClient, player_name: str = "Host", **settings) -> str:
    start_session(client)
    payload = {"player_name": player_name, **settings}
    response = client.post("/api/create_game", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "success"
    return body["data"]["game_id"]


def join_lobby(client: TestClient, game_id: str, player_name: str = "Guest") -> None:
    start_session(client)
    response = client.post("/api/join_game", json={"player_name": player_name, "game_id": game_id})
    assert response.status_code == 200
    assert response.json()["data"]["game_id"] == game_id


def session_cookie(client: TestClient) -> str | None:
    for stored in client.cookies.jar:
        if stored.name == "session_id":
            return stored.value
    return None


def lobby_websocket(client: TestClient, game_id: str):
    cookie = session_cookie(client)
    cookies = {"session_id": cookie} if cookie else None
    return client.websocket_connect(f"/ws/{game_id}", cookies=cookies)


def receive_until(ws, event_type: str, timeout_messages: int = 12) -> dict:
    for _ in range(timeout_messages):
        message = ws.receive_json()
        if message.get("type") == event_type:
            return message
    raise AssertionError(f"Did not receive event type {event_type}")


def solve_question(question: dict) -> int:
    from util.problem_generator import evaluate_expression

    operands = question["operands"]
    operators = question["operators"]
    assert len(operands) == len(operators) + 1
    return evaluate_expression(operands, operators)


def submit_correct(ws, question: dict) -> None:
    ws.send_json({
        "type": "submit_answer",
        "payload": {"question_id": question["question_id"], "answer": solve_question(question)},
    })


def win_questions(ws, first_question: dict, count: int) -> dict:
    question = first_question
    for index in range(count):
        submit_correct(ws, question)
        receive_until(ws, "round_won")
        if index < count - 1:
            question = receive_until(ws, "question")["payload"]
    return question
