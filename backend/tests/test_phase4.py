import time

from fastapi.testclient import TestClient

import main
from tests.conftest import (
    create_lobby,
    join_lobby,
    lobby_websocket,
    receive_until,
    solve_question,
    start_session,
    win_questions,
)


def start_match(ws, **payload):
    ws.send_json({"type": "start_match", "payload": payload})
    return receive_until(ws, "question")


def submit_wrong(ws, question, offset=1):
    ws.send_json({
        "type": "submit_answer",
        "payload": {"question_id": question["question_id"], "answer": solve_question(question) + offset},
    })
    return receive_until(ws, "answer_feedback")


def test_create_game_accepts_target_score_and_difficulty(client):
    start_session(client)
    created = client.post("/api/create_game", json={
        "player_name": "Ada",
        "target_score": 30,
        "difficulty": "hard",
    })
    assert created.status_code == 201
    game_id = created.json()["data"]["game_id"]
    lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
    assert lobby["win_mode"] == "target_score"
    assert lobby["target_score"] == 30
    assert lobby["difficulty"] == "hard"


def test_create_game_defaults_and_rejects_invalid_settings(client):
    start_session(client)
    created = client.post("/api/create_game", json={"player_name": "Ada"})
    assert created.status_code == 201
    game_id = created.json()["data"]["game_id"]
    lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
    assert lobby["target_score"] == 15
    assert lobby["operators"] == ["+", "-", "*", "/"]
    assert lobby["difficulty"] == "medium"
    assert lobby["win_mode"] == "target_score"
    assert lobby["time_limit_seconds"] == 60

    for payload in (
        {"player_name": "Ada", "target_score": 10},
        {"player_name": "Ada", "target_score": 20},
        {"player_name": "Ada", "difficulty": "extreme"},
        {"player_name": "Ada", "operators": []},
        {"player_name": "Ada", "operators": ["+", "+"]},
        {"player_name": "Ada", "operators": ["sqrt"]},
        {"player_name": "Ada", "operators": "mod"},
        {"player_name": "Ada", "win_mode": "rounds"},
        {"player_name": "Ada", "win_mode": "timer", "time_limit_seconds": 90},
        {"player_name": "Ada", "time_limit_seconds": 45},
    ):
        start_session(client)
        response = client.post("/api/create_game", json=payload)
        assert response.status_code == 400
        assert response.json()["status"] == "error"
        assert response.json()["data"] is None


def test_create_game_accepts_timer_mode(client):
    start_session(client)
    created = client.post("/api/create_game", json={
        "player_name": "Ada",
        "win_mode": "timer",
        "time_limit_seconds": 120,
        "difficulty": "easy",
    })
    assert created.status_code == 201
    game_id = created.json()["data"]["game_id"]
    lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
    assert lobby["win_mode"] == "timer"
    assert lobby["time_limit_seconds"] == 120
    assert lobby["difficulty"] == "easy"


def test_host_can_update_lobby_settings(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            host_ws.send_json({
                "type": "update_settings",
                "payload": {
                    "win_mode": "timer",
                    "time_limit_seconds": 120,
                    "difficulty": "hard",
                    "operators": ["mod", "percent"],
                },
            })
            host_state = receive_until(host_ws, "lobby_state")["payload"]
            guest_state = receive_until(guest_ws, "lobby_state")["payload"]
            assert host_state["win_mode"] == "timer"
            assert host_state["time_limit_seconds"] == 120
            assert guest_state["difficulty"] == "hard"
            assert guest_state["operators"] == host_state["operators"] == ["mod", "percent"]

            guest_ws.send_json({"type": "update_settings", "payload": {"target_score": 30}})
            error = receive_until(guest_ws, "error")
            assert "host" in error["payload"]["message"].lower()

            host_ws.send_json({"type": "update_settings", "payload": {"target_score": 12}})
            invalid = receive_until(host_ws, "error")
            assert invalid["payload"]["message"] == "target_score must be 15 or 30."


def test_operator_filter_survives_invalid_change_and_rematch(client):
    game_id = create_lobby(client, "Ada", operators=["mod"], difficulty="easy")
    with lobby_websocket(client, game_id) as ws:
        assert receive_until(ws, "lobby_state")["payload"]["operators"] == ["mod"]
        ws.send_json({"type": "update_settings", "payload": {"difficulty": "hard", "operators": []}})
        receive_until(ws, "error")
        ws.send_json({"type": "start_match", "payload": {"operators": [{}]}})
        receive_until(ws, "error")
        lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
        assert lobby["operators"] == ["mod"]
        assert lobby["difficulty"] == "easy"
        question = start_match(ws)["payload"]
        assert question["operators"] == ["mod"]
        win_questions(ws, question, 15)
        assert receive_until(ws, "match_finished")["payload"]["operators"] == ["mod"]
        ws.send_json({"type": "play_again", "payload": {"operators": ["percent"]}})
        assert receive_until(ws, "match_countdown")["payload"]["operators"] == ["percent"]
        assert receive_until(ws, "question")["payload"]["operators"] == ["percent"]
        lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
        assert lobby["operators"] == ["percent"]
        assert lobby["question"]["operators"] == ["percent"]


def test_target_score_ends_match_immediately(client):
    game_id = create_lobby(client, "Ada", target_score=15)
    with lobby_websocket(client, game_id) as ws:
        ws.receive_json()
        question = start_match(ws, difficulty="easy")["payload"]
        win_questions(ws, question, 14)
        lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
        assert lobby["status"] == "IN_PROGRESS"
        next_question = lobby["question"]
        ws.send_json({
            "type": "submit_answer",
            "payload": {"question_id": next_question["question_id"], "answer": solve_question(next_question)},
        })
        finished = receive_until(ws, "match_finished")["payload"]
        assert finished["finish_reason"] == "target_score"
        assert finished["scores"][0]["score"] == 15
        lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
        assert lobby["status"] == "FINISHED"
        assert lobby["question"] is None
        assert lobby["leaderboard"][0]["score"] == 15


def test_target_score_thirty_requires_thirty_points(client):
    game_id = create_lobby(client, "Ada", target_score=30)
    with lobby_websocket(client, game_id) as ws:
        ws.receive_json()
        question = start_match(ws)["payload"]
        win_questions(ws, question, 15)
        lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
        assert lobby["status"] == "IN_PROGRESS"
        assert lobby["scores"][0]["score"] == 15


def test_first_wrong_guess_is_free_and_repeats_penalize(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            host_ws.send_json({"type": "start_match", "payload": {}})
            question = receive_until(host_ws, "question")["payload"]
            receive_until(guest_ws, "question")

            first = submit_wrong(guest_ws, question)
            assert first["payload"]["penalty"] == 0
            assert first["payload"]["score"] == 0

            second = submit_wrong(guest_ws, question, offset=2)
            assert second["payload"]["penalty"] == 1
            assert second["payload"]["score"] == -1
            updated = receive_until(host_ws, "scores_updated")["payload"]
            bea_score = next(entry["score"] for entry in updated["scores"] if entry["name"] == "Bea")
            assert bea_score == -1

            third = submit_wrong(guest_ws, question, offset=3)
            assert third["payload"]["penalty"] == 1
            assert third["payload"]["score"] == -2

            guest_ws.send_json({
                "type": "submit_answer",
                "payload": {"question_id": question["question_id"], "answer": solve_question(question)},
            })
            receive_until(guest_ws, "round_won")
            next_question = receive_until(guest_ws, "question")["payload"]
            receive_until(host_ws, "question")

            reset_wrong = submit_wrong(guest_ws, next_question)
            assert reset_wrong["payload"]["penalty"] == 0
            lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
            scores = {entry["name"]: entry["score"] for entry in lobby["scores"]}
            assert scores["Bea"] == -1


def test_ranked_leaderboard_shares_tied_ranks(client):
    game_id = create_lobby(client, "Ada", target_score=15)
    guest = TestClient(main.app, base_url="https://testserver")
    third = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")
    join_lobby(third, game_id, "Cara")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            with lobby_websocket(third, game_id) as third_ws:
                third_ws.receive_json()
                receive_until(host_ws, "lobby_state")
                receive_until(guest_ws, "lobby_state")
                host_ws.send_json({"type": "start_match", "payload": {}})
                question = receive_until(host_ws, "question")["payload"]
                receive_until(guest_ws, "question")
                receive_until(third_ws, "question")

                # Bea and Cara each score once so they tie for second.
                guest_ws.send_json({
                    "type": "submit_answer",
                    "payload": {"question_id": question["question_id"], "answer": solve_question(question)},
                })
                receive_until(host_ws, "round_won")
                question = receive_until(host_ws, "question")["payload"]
                receive_until(guest_ws, "question")
                receive_until(third_ws, "question")
                third_ws.send_json({
                    "type": "submit_answer",
                    "payload": {"question_id": question["question_id"], "answer": solve_question(question)},
                })
                receive_until(host_ws, "round_won")
                question = receive_until(host_ws, "question")["payload"]

                win_questions(host_ws, question, 15)
                finished = receive_until(host_ws, "match_finished")["payload"]
                ranks = {entry["name"]: entry["rank"] for entry in finished["leaderboard"]}
                scores = {entry["name"]: entry["score"] for entry in finished["leaderboard"]}
                assert scores["Ada"] == 15
                assert scores["Bea"] == 1
                assert scores["Cara"] == 1
                assert ranks["Ada"] == 1
                assert ranks["Bea"] == 2
                assert ranks["Cara"] == 2
                lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
                assert lobby["leaderboard"][1]["rank"] == lobby["leaderboard"][2]["rank"] == 2


def test_accuracy_and_fastest_correct_answer(client):
    game_id = create_lobby(client, "Ada")
    guest = TestClient(main.app, base_url="https://testserver")
    idle = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")
    join_lobby(idle, game_id, "Cara")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            with lobby_websocket(idle, game_id) as idle_ws:
                idle_ws.receive_json()
                receive_until(host_ws, "lobby_state")
                receive_until(guest_ws, "lobby_state")
                host_ws.send_json({"type": "start_match", "payload": {}})
                question = receive_until(host_ws, "question")["payload"]
                receive_until(guest_ws, "question")
                receive_until(idle_ws, "question")

                submit_wrong(guest_ws, question)
                host_ws.send_json({
                    "type": "submit_answer",
                    "payload": {"question_id": question["question_id"], "answer": solve_question(question)},
                })
                receive_until(host_ws, "round_won")
                question = receive_until(host_ws, "question")["payload"]
                win_questions(host_ws, question, 14)
                finished = receive_until(host_ws, "match_finished")["payload"]
                by_name = {entry["name"]: entry for entry in finished["leaderboard"]}
                assert by_name["Ada"]["accuracy"] == 100.0
                assert by_name["Ada"]["fastest_correct_ms"] is not None
                assert by_name["Ada"]["fastest_correct_ms"] >= 0
                assert by_name["Bea"]["accuracy"] == 0.0
                assert by_name["Bea"]["fastest_correct_ms"] is None
                assert by_name["Cara"]["accuracy"] is None
                assert by_name["Cara"]["total_attempts"] == 0
                assert by_name["Cara"]["fastest_correct_ms"] is None


def test_play_again_resets_stats_and_scores(client):
    game_id = create_lobby(client, "Ada")
    with lobby_websocket(client, game_id) as ws:
        ws.receive_json()
        question = start_match(ws)["payload"]
        win_questions(ws, question, 15)
        receive_until(ws, "match_finished")
        ws.send_json({"type": "play_again", "payload": {"target_score": 15, "difficulty": "easy"}})
        countdown = receive_until(ws, "match_countdown")["payload"]
        assert countdown["scores"][0]["score"] == 0
        next_question = receive_until(ws, "question")["payload"]
        assert next_question["round"] == 1
        lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
        assert lobby["status"] == "IN_PROGRESS"
        assert lobby["scores"][0]["score"] == 0
        assert lobby["leaderboard"] == []


def test_return_to_home_leaves_finished_lobby(client):
    game_id = create_lobby(client, "Ada")
    with lobby_websocket(client, game_id) as ws:
        ws.receive_json()
        question = start_match(ws)["payload"]
        win_questions(ws, question, 15)
        receive_until(ws, "match_finished")
        left = client.post("/api/leave_game")
        assert left.status_code == 200
        missing = client.get(f"/api/lobby/{game_id}")
        assert missing.status_code == 404


def test_timer_mode_expires_and_highest_score_wins(client, monkeypatch):
    monkeypatch.setenv("MATCH_TIME_LIMIT_OVERRIDE_SECONDS", "0.4")
    game_id = create_lobby(client, "Ada", win_mode="timer", time_limit_seconds=60)
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            host_ws.send_json({"type": "start_match", "payload": {"win_mode": "timer", "time_limit_seconds": 60}})
            question = receive_until(host_ws, "question")["payload"]
            receive_until(guest_ws, "question")
            snapshot = client.get(f"/api/lobby/{game_id}").json()["data"]
            assert snapshot["win_mode"] == "timer"
            assert snapshot["ends_at"] is not None
            assert snapshot["remaining_seconds"] >= 0

            host_ws.send_json({
                "type": "submit_answer",
                "payload": {"question_id": question["question_id"], "answer": solve_question(question)},
            })
            receive_until(host_ws, "round_won")
            receive_until(host_ws, "question")

            # TestClient can stall websocket receives for background timer broadcasts,
            # so assert the server-authoritative REST snapshot after the deadline.
            time.sleep(0.8)
            lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
            assert lobby["status"] == "FINISHED"
            assert lobby["finish_reason"] == "time_up"
            assert lobby["question"] is None
            assert lobby["leaderboard"][0]["name"] == "Ada"
            assert lobby["leaderboard"][0]["score"] == 1
            host_ws.send_json({"type": "sync", "payload": {}})
            snapshot = receive_until(host_ws, "lobby_state")["payload"]
            assert snapshot["status"] == "FINISHED"
            assert snapshot["finish_reason"] == "time_up"


def test_timer_mode_tie_shares_first_place(client, monkeypatch):
    monkeypatch.setenv("MATCH_TIME_LIMIT_OVERRIDE_SECONDS", "0.35")
    game_id = create_lobby(client, "Ada", win_mode="timer", time_limit_seconds=120)
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")

    with lobby_websocket(client, game_id) as host_ws:
        host_ws.receive_json()
        with lobby_websocket(guest, game_id) as guest_ws:
            guest_ws.receive_json()
            receive_until(host_ws, "lobby_state")
            host_ws.send_json({"type": "start_match", "payload": {}})
            receive_until(host_ws, "question")
            receive_until(guest_ws, "question")
            time.sleep(0.8)
            lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
            assert lobby["status"] == "FINISHED"
            assert lobby["finish_reason"] == "time_up"
            ranks = [entry["rank"] for entry in lobby["leaderboard"]]
            scores = [entry["score"] for entry in lobby["leaderboard"]]
            assert scores == [0, 0]
            assert ranks == [1, 1]


def test_invalid_start_settings_are_rejected(client):
    game_id = create_lobby(client, "Ada")
    with lobby_websocket(client, game_id) as ws:
        ws.receive_json()
        ws.send_json({"type": "start_match", "payload": {"target_score": 25}})
        error = receive_until(ws, "error")
        assert error["payload"]["message"] == "target_score must be 15 or 30."
        ws.send_json({"type": "start_match", "payload": {"win_mode": "timer", "time_limit_seconds": 30}})
        error = receive_until(ws, "error")
        assert error["payload"]["message"] == "time_limit_seconds must be 60 or 120."
        lobby = client.get(f"/api/lobby/{game_id}").json()["data"]
        assert lobby["status"] == "WAITING"


def test_timed_players_advance_independently(client):
    game_id = create_lobby(client, "Ada", win_mode="timer")
    guest = TestClient(main.app, base_url="https://testserver")
    join_lobby(guest, game_id, "Bea")
    with lobby_websocket(client, game_id) as host, lobby_websocket(guest, game_id) as peer:
        first = start_match(host)["payload"]
        assert receive_until(peer, "question")["payload"] == first
        assert submit_wrong(peer, first)["payload"]["penalty"] == 0
        win_questions(host, first, 1)
        second = receive_until(host, "question")["payload"]
        assert peer.receive_json()["type"] == "scores_updated"
        assert submit_wrong(peer, first)["payload"]["penalty"] == 1
        assert submit_wrong(host, first)["payload"]["ignored"]
        win_questions(host, second, 1)
        third = receive_until(host, "question")["payload"]
        win_questions(peer, first, 1)
        assert receive_until(peer, "question")["payload"]["question_id"] == second["question_id"]
        assert submit_wrong(peer, second)["payload"]["penalty"] == 0
        win_questions(peer, second, 1)
        assert receive_until(peer, "question")["payload"]["question_id"] == third["question_id"]
