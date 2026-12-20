import asyncio
from unittest.mock import AsyncMock, patch

import main
from util.lobby import FINISH_TIME_UP, MATCH_FINISHED, MATCH_IN_PROGRESS, Lobby
from util.recovery import advance_match, question_payload
from util.session import Session
from util.store import Snapshot


def test_delayed_countdown_issues_first_question_once_and_starts_timer():
    lobby = Lobby("game", win_mode="timer")
    player = Session("player")
    lobby.add_player(player.session_id)
    lobby.begin_match()
    with patch("util.lobby.time.time", return_value=100) as clock:
        lobby.schedule_countdown(3, 60)
        clock.return_value = 102.5
        assert lobby.match_payload({})["countdown_seconds"] == 1
        assert advance_match(lobby) is None

        saved = Snapshot(lobbies={lobby.id: lobby}, sessions={player.session_id: player}).dumps()
        lobby = Snapshot.loads("v1", saved).lobbies[lobby.id]
        # If no worker was running at 103, the timer starts on actual issue.
        clock.return_value = 120
        assert advance_match(lobby) == "question"
        assert lobby.status == MATCH_IN_PROGRESS
        assert lobby.question_issued_at == 120
        assert lobby.timer_ends_at == 180
        assert lobby.countdown_ends_at is None
        payload = question_payload(lobby, {player.session_id: player})
        assert payload["remaining_seconds"] == 60
        assert "answer" not in payload

        clock.return_value = 121.5
        assert advance_match(lobby) is None
        assert lobby.question.question_id == payload["question_id"]
        lobby.record_correct_win(player.session_id)
        assert lobby.stats[player.session_id].fastest_correct_ms == 1500
        lobby.start_next_question()
        assert lobby.timer_ends_at == 180


def test_late_answer_rejected_even_before_timer_sweep():
    lobby = Lobby("game", win_mode="timer")
    player = Session("player")
    lobby.add_player(player.session_id)
    lobby.begin_match()
    with patch("util.lobby.time.time", return_value=100) as clock:
        lobby.schedule_countdown(0, 60)
        assert advance_match(lobby) == "question"
        answer = {"question_id": lobby.question.question_id, "answer": lobby.question.answer}

        clock.return_value = 160
        socket = AsyncMock()
        asyncio.run(main.handle_submit_answer(socket, lobby, player, answer))
        assert socket.send_json.await_args.args[0]["payload"]["ignored"] is True
        assert lobby.stats[player.session_id].attempts == 0
        assert lobby.scores[player.session_id] == 0

        clock.return_value = 300
        assert advance_match(lobby) == "match_finished"
        assert lobby.status == MATCH_FINISHED
        assert lobby.finish_reason == FINISH_TIME_UP
        assert lobby.question is None
        assert advance_match(lobby) is None

        lobby.begin_match(win_mode="target_score")
        lobby.schedule_countdown(0, 60)
        assert advance_match(lobby) == "question"
        assert lobby.timer_ends_at is None
        clock.return_value = 500
        assert advance_match(lobby) is None
