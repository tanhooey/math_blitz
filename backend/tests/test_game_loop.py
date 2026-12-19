from fastapi.testclient import TestClient

import main
from tests.conftest import (
    create_lobby,
    join_lobby,
    lobby_websocket,
    receive_until,
    solve_question,
    start_session,
)


def start_match(ws, **payload):
    ws.send_json({"type": "start_match", "payload": payload})
    return receive_until(ws, "question")


def test_host_can_start_solo_match(client):
    game_id = create_lobby(client, "Ada")
    with lobby_websocket(client, game_id) as ws:
        snapshot = ws.receive_json()
        assert snapshot["payload"]["status"] == "WAITING"
        question_event = start_match(ws, round_count=3, difficulty="easy")
        question = question_event["payload"]
        assert question["round"] == 1
        assert question["total_rounds"] == 3
        assert question["question_id"]
        assert "answer" not in question
        lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
        assert lobby["status"] == "IN_PROGRESS"
        assert lobby["question"]["question_id"] == question["question_id"]


def test_non_host_cannot_start_match(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            guest_ws.send_json({"type": "start_match", "payload": {}})
            error = receive_until(guest_ws, "error")
            assert error["payload"]["message"] == "Only the host can start the match."
            lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
            assert lobby["status"] == "WAITING"


def test_start_match_rejected_when_already_in_progress(client):
    game_id = create_lobby(client, "Ada")
    with lobby_websocket(client, game_id) as ws:
        ws.receive_json()
        start_match(ws, round_count=2)
        ws.send_json({"type": "start_match", "payload": {}})
        error = receive_until(ws, "error")
        assert error["payload"]["message"] == "A match is already in progress."


def test_players_receive_the_same_question(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            host_ws.send_json({"type": "start_match", "payload": {"round_count": 4}})
            host_question = receive_until(host_ws, "question")["payload"]
            guest_question = receive_until(guest_ws, "question")["payload"]
            assert host_question["question_id"] == guest_question["question_id"]
            assert host_question["prompt"] == guest_question["prompt"]
            assert host_question["round"] == guest_question["round"] == 1
            assert host_question["left"] == guest_question["left"]
            assert host_question["right"] == guest_question["right"]
            assert host_question["operator"] == guest_question["operator"]


def test_wrong_answer_gives_feedback_without_advancing(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            host_ws.send_json({"type": "start_match", "payload": {"round_count": 3}})
            question = receive_until(host_ws, "question")["payload"]
            receive_until(guest_ws, "question")

            guest_ws.send_json({
                "type": "submit_answer",
                "payload": {"question_id": question["question_id"], "answer": solve_question(question) + 1},
            })
            feedback = receive_until(guest_ws, "answer_feedback")
            assert feedback["payload"]["correct"] is False
            assert feedback["payload"]["question_id"] == question["question_id"]

            lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
            assert lobby["status"] == "IN_PROGRESS"
            assert lobby["question"]["question_id"] == question["question_id"]
            assert all(entry["score"] == 0 for entry in lobby["scores"])


def test_first_correct_answer_wins_and_advances_for_everyone(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            host_ws.send_json({"type": "start_match", "payload": {"round_count": 3}})
            first = receive_until(host_ws, "question")["payload"]
            receive_until(guest_ws, "question")

            guest_ws.send_json({
                "type": "submit_answer",
                "payload": {"question_id": first["question_id"], "answer": solve_question(first)},
            })
            guest_feedback = receive_until(guest_ws, "answer_feedback")
            assert guest_feedback["payload"]["correct"] is True

            host_win = receive_until(host_ws, "round_won")["payload"]
            guest_win = receive_until(guest_ws, "round_won")["payload"]
            assert host_win["question_id"] == first["question_id"]
            assert host_win["winner_name"] == "Bea"
            assert guest_win["winner_player_id"] == host_win["winner_player_id"]
            guest_score = next(entry["score"] for entry in host_win["scores"] if entry["name"] == "Bea")
            host_score = next(entry["score"] for entry in host_win["scores"] if entry["name"] == "Ada")
            assert guest_score == 1
            assert host_score == 0

            host_next = receive_until(host_ws, "question")["payload"]
            guest_next = receive_until(guest_ws, "question")["payload"]
            assert host_next["question_id"] == guest_next["question_id"]
            assert host_next["question_id"] != first["question_id"]
            assert host_next["round"] == 2

            host_ws.send_json({
                "type": "submit_answer",
                "payload": {"question_id": first["question_id"], "answer": solve_question(first)},
            })
            stale = receive_until(host_ws, "answer_feedback")
            assert stale["payload"]["ignored"] is True

            lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
            scores = {entry["name"]: entry["score"] for entry in lobby["scores"]}
            assert scores["Bea"] == 1
            assert scores["Ada"] == 0
            assert lobby["question"]["question_id"] == host_next["question_id"]


def test_duplicate_correct_answers_do_not_award_two_points(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            host_ws.send_json({"type": "start_match", "payload": {"round_count": 2}})
            question = receive_until(host_ws, "question")["payload"]
            receive_until(guest_ws, "question")
            answer = solve_question(question)

            host_ws.send_json({
                "type": "submit_answer",
                "payload": {"question_id": question["question_id"], "answer": answer},
            })
            receive_until(host_ws, "round_won")
            guest_ws.send_json({
                "type": "submit_answer",
                "payload": {"question_id": question["question_id"], "answer": answer},
            })
            ignored = receive_until(guest_ws, "answer_feedback")
            assert ignored["payload"]["ignored"] is True

            lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
            scores = {entry["name"]: entry["score"] for entry in lobby["scores"]}
            assert scores["Ada"] == 1
            assert scores["Bea"] == 0


def test_match_completes_after_final_round(client):
    game_id = create_lobby(client, "Ada")
    with lobby_websocket(client, game_id) as ws:
        ws.receive_json()
        question = start_match(ws, round_count=2, difficulty="easy")["payload"]
        ws.send_json({
            "type": "submit_answer",
            "payload": {"question_id": question["question_id"], "answer": solve_question(question)},
        })
        receive_until(ws, "round_won")
        second = receive_until(ws, "question")["payload"]
        assert second["round"] == 2
        ws.send_json({
            "type": "submit_answer",
            "payload": {"question_id": second["question_id"], "answer": solve_question(second)},
        })
        finished = receive_until(ws, "match_finished")["payload"]
        assert finished["scores"][0]["score"] == 2
        lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
        assert lobby["status"] == "FINISHED"
        assert lobby["question"] is None


def test_reconnect_restores_active_match_state(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            host_ws.send_json({"type": "start_match", "payload": {"round_count": 3}})
            question = receive_until(host_ws, "question")["payload"]
            receive_until(guest_ws, "question")
            guest_ws.send_json({
                "type": "submit_answer",
                "payload": {"question_id": question["question_id"], "answer": solve_question(question)},
            })
            receive_until(host_ws, "question")
            next_question = receive_until(guest_ws, "question")["payload"]

    with lobby_websocket(guest, game_id) as guest_ws:
        restored = guest_ws.receive_json()
        assert restored["type"] == "lobby_state"
        payload = restored["payload"]
        assert payload["status"] == "IN_PROGRESS"
        assert payload["question"]["question_id"] == next_question["question_id"]
        assert payload["current_round"] == 2
        scores = {entry["name"]: entry["score"] for entry in payload["scores"]}
        assert scores["Bea"] == 1
        assert scores["Ada"] == 0


def test_join_rejected_while_match_in_progress(client):
    game_id = create_lobby(client, "Ada")
    with lobby_websocket(client, game_id) as ws:
        ws.receive_json()
        start_match(ws, round_count=2)
        outsider = TestClient(main.app, base_url="https://testserver")
        start_session(outsider)
        response = outsider.post("/api/join_game", json={"player_name": "Cara", "game_id": game_id})
        assert response.status_code == 400
        assert response.json()["error"] == "Match already in progress."


def test_host_can_return_to_lobby_after_finish(client):
    game_id = create_lobby(client, "Ada")
    with lobby_websocket(client, game_id) as ws:
        ws.receive_json()
        question = start_match(ws, round_count=1)["payload"]
        ws.send_json({
            "type": "submit_answer",
            "payload": {"question_id": question["question_id"], "answer": solve_question(question)},
        })
        receive_until(ws, "match_finished")
        ws.send_json({"type": "return_to_lobby", "payload": {}})
        returned = receive_until(ws, "returned_to_lobby")
        assert returned["payload"]["status"] == "WAITING"
        snapshot = receive_until(ws, "lobby_state")
        assert snapshot["payload"]["status"] == "WAITING"
        assert snapshot["payload"]["question"] is None
        assert snapshot["payload"]["scores"][0]["score"] == 0
