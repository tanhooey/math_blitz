"""Advance persisted matches without relying on a particular server's tasks."""

from typing import Literal

from .lobby import FINISH_TIME_UP, MATCH_COUNTDOWN, Lobby
from .session import Session


def advance_match(lobby: Lobby) -> Literal["question", "match_finished"] | None:
    """Run inside the state transaction. Only publish events from a committed tick."""
    if lobby.timer_expired():
        lobby.finish_match(FINISH_TIME_UP)
        return "match_finished"

    if (
        lobby.status == MATCH_COUNTDOWN
        and lobby.countdown_ends_at is not None
        and lobby.countdown_seconds == 0
    ):
        lobby.start_next_question()
        # A timer starts upon first question issue, even after a delayed countdown.
        if lobby.win_mode == "timer":
            lobby.start_match_timer(lobby.timer_duration or lobby.time_limit_seconds)
        return "question"

    return None


def question_payload(lobby: Lobby, sessions: dict[str, Session], session_id: str | None = None) -> dict:
    """Use the same public question fields for both initial and subsequent rounds."""
    return {
        **lobby.question_for(session_id).public_payload(),
        "scores": lobby.scores_payload(sessions),
        "status": lobby.status,
        "win_mode": lobby.win_mode,
        "target_score": lobby.target_score,
        "time_limit_seconds": lobby.time_limit_seconds,
        "ends_at": lobby.timer_ends_at,
        "remaining_seconds": lobby.remaining_seconds(),
    }
