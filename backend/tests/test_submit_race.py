import asyncio

from fastapi.testclient import TestClient

import main
from tests.conftest import (
    create_lobby,
    join_lobby,
    lobby_websocket,
    receive_until,
    solve_question,
)
from util.lobby import MATCH_IN_PROGRESS
from util.session import Session


def start_match(ws, **payload):
    ws.send_json({"type": "start_match", "payload": payload})
    return receive_until(ws, "question")


def test_late_submit_for_previous_question_is_ignored_without_penalty(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            host_ws.send_json({"type": "start_match", "payload": {}})
            first = receive_until(host_ws, "question")["payload"]
            receive_until(guest_ws, "question")

            host_ws.send_json({
                "type": "submit_answer",
                "payload": {"question_id": first["question_id"], "answer": solve_question(first)},
            })
            receive_until(host_ws, "round_won")
            next_question = receive_until(host_ws, "question")["payload"]
            receive_until(guest_ws, "question")

            guest_ws.send_json({
                "type": "submit_answer",
                "payload": {
                    "question_id": first["question_id"],
                    "answer": solve_question(first) + 7,
                },
            })
            stale = receive_until(guest_ws, "answer_feedback")
            assert stale["payload"]["ignored"] is True
            assert stale["payload"]["question_id"] == first["question_id"]
            assert stale["payload"].get("penalty", 0) == 0

            lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
            scores = {entry["name"]: entry["score"] for entry in lobby["scores"]}
            assert scores["Ada"] == 1
            assert scores["Bea"] == 0
            assert lobby["question"]["question_id"] == next_question["question_id"]
            assert lobby["status"] == "IN_PROGRESS"

            guest_ws.send_json({
                "type": "submit_answer",
                "payload": {
                    "question_id": next_question["question_id"],
                    "answer": solve_question(next_question) + 1,
                },
            })
            feedback = receive_until(guest_ws, "answer_feedback")
            assert feedback["payload"].get("ignored") is not True
            assert feedback["payload"]["correct"] is False
            assert feedback["payload"]["question_id"] == next_question["question_id"]
            assert feedback["payload"]["penalty"] == 0

            lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
            scores = {entry["name"]: entry["score"] for entry in lobby["scores"]}
            assert scores["Bea"] == 0
            assert lobby["question"]["question_id"] == next_question["question_id"]


class RecordingSocket:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, message: dict) -> None:
        self.sent.append(message)


def _session(name: str) -> Session:
    session = Session(f"sess-{name.lower()}")
    session.set_name(name)
    return session


def test_round_won_and_question_broadcasts_are_serialized():
    host = _session("Ada")
    guest = _session("Bea")
    lobby = main.Lobby(id="race1", win_mode="target_score", target_score=15, difficulty="easy")
    lobby.add_player(host.session_id)
    lobby.add_player(guest.session_id)
    host.set_lobby(lobby.id)
    guest.set_lobby(lobby.id)
    lobby.begin_match()
    first = lobby.start_next_question()
    assert lobby.status == MATCH_IN_PROGRESS

    main.sessions[host.session_id] = host
    main.sessions[guest.session_id] = guest
    main.lobbies[lobby.id] = lobby

    host_ws = RecordingSocket()
    guest_ws = RecordingSocket()
    main.cm.active_connections[host.session_id] = [host_ws]
    main.cm.active_connections[guest.session_id] = [guest_ws]

    order: list[tuple[str, str, str | None]] = []
    first_round_started = asyncio.Event()
    release_first_round = asyncio.Event()
    original_broadcast = main.broadcast_lobby

    async def tracking_broadcast(target_lobby, message, exclude=None):
        payload = message.get("payload") or {}
        marker = payload.get("question_id")
        order.append(("start", message["type"], marker))
        if message["type"] == "round_won" and marker == first.question_id:
            first_round_started.set()
            await release_first_round.wait()
        await original_broadcast(target_lobby, message, exclude=exclude)
        order.append(("end", message["type"], marker))

    async def scenario() -> None:
        main.broadcast_lobby = tracking_broadcast
        try:
            first_task = asyncio.create_task(main.handle_submit_answer(
                host_ws,
                lobby,
                host,
                {"question_id": first.question_id, "answer": first.answer},
            ))
            await first_round_started.wait()
            second = lobby.question
            assert second is not None
            assert second.question_id != first.question_id

            second_task = asyncio.create_task(main.handle_submit_answer(
                guest_ws,
                lobby,
                guest,
                {"question_id": second.question_id, "answer": second.answer},
            ))
            await asyncio.sleep(0.05)
            in_flight_starts = [item for item in order if item[0] == "start"]
            assert ("start", "round_won", first.question_id) in in_flight_starts
            assert ("start", "round_won", second.question_id) not in in_flight_starts

            release_first_round.set()
            await asyncio.gather(first_task, second_task)
        finally:
            main.broadcast_lobby = original_broadcast

    asyncio.run(scenario())

    completed = [(event_type, question_id) for phase, event_type, question_id in order if phase == "end"]
    round_events = [item for item in completed if item[0] in {"round_won", "question"}]
    assert round_events[0] == ("round_won", first.question_id)
    assert round_events[1][0] == "question"
    second_question_id = round_events[1][1]
    assert second_question_id != first.question_id
    assert round_events[2] == ("round_won", second_question_id)
    assert round_events[3][0] == "question"
    assert round_events[3][1] != second_question_id

    lobby_after = client_lobby_snapshot(lobby, host)
    assert lobby_after["scores"][host.session_id] == 1
    assert lobby_after["scores"][guest.session_id] == 1
    assert lobby.question is not None
    assert lobby.question.question_id == round_events[3][1]


def client_lobby_snapshot(lobby, _viewer):
    return {
        "scores": dict(lobby.scores),
        "question_id": lobby.question.question_id if lobby.question else None,
    }
