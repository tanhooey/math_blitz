import asyncio
from typing import Dict, List, Optional

from .helper_functions import get_random_string
from .problem_generator import (
    DEFAULT_DIFFICULTY,
    DEFAULT_ROUND_COUNT,
    Problem,
    generate_problem,
    normalize_difficulty,
    normalize_round_count,
)


MATCH_WAITING = "WAITING"
MATCH_COUNTDOWN = "COUNTDOWN"
MATCH_IN_PROGRESS = "IN_PROGRESS"
MATCH_FINISHED = "FINISHED"


class Lobby:
    def __init__(self, id: str):
        self.id = id
        # Session ids in join order. The first remaining player is host.
        self.players: List[str] = []
        self.host_session_id: Optional[str] = None
        self.connected: set[str] = set()
        self.lock = asyncio.Lock()
        self.reset_match()

    def reset_match(self) -> None:
        self.status = MATCH_WAITING
        self.round_count = DEFAULT_ROUND_COUNT
        self.difficulty = DEFAULT_DIFFICULTY
        self.current_round = 0
        self.question: Optional[Problem] = None
        self.scores: Dict[str, int] = {session_id: 0 for session_id in self.players}
        self.match_id: Optional[str] = None
        self.claimed_question_ids: set[str] = set()
        self.countdown_task: Optional[asyncio.Task] = None
        self.countdown_seconds = 0
        self.last_winner_player_id: Optional[str] = None

    def add_player(self, player_id: str) -> bool:
        """Add a session to the lobby. Returns True when the player is new."""
        if player_id in self.players:
            return False
        self.players.append(player_id)
        self.scores[player_id] = 0
        if self.host_session_id is None:
            self.host_session_id = player_id
        return True

    def remove_player(self, player_id: str) -> None:
        if player_id in self.players:
            self.players.remove(player_id)
        self.connected.discard(player_id)
        self.scores.pop(player_id, None)
        if self.host_session_id == player_id:
            self.host_session_id = self.players[0] if self.players else None

    def mark_connected(self, player_id: str) -> None:
        if player_id in self.players:
            self.connected.add(player_id)

    def mark_disconnected(self, player_id: str) -> None:
        self.connected.discard(player_id)

    def is_member(self, player_id: str) -> bool:
        return player_id in self.players

    def is_joinable(self) -> bool:
        return self.status == MATCH_WAITING

    def cancel_countdown(self) -> None:
        task = self.countdown_task
        self.countdown_task = None
        if task is not None and not task.done():
            task.cancel()

    def begin_match(self, round_count: Optional[int] = None, difficulty: Optional[str] = None) -> None:
        if self.status not in (MATCH_WAITING, MATCH_FINISHED):
            raise ValueError("A match is already in progress.")
        if not self.players:
            raise ValueError("At least one player is required to start a match.")
        self.cancel_countdown()
        self.round_count = normalize_round_count(round_count)
        self.difficulty = normalize_difficulty(difficulty)
        self.current_round = 0
        self.question = None
        self.scores = {session_id: 0 for session_id in self.players}
        self.match_id = get_random_string(10)
        self.claimed_question_ids = set()
        self.last_winner_player_id = None
        self.status = MATCH_COUNTDOWN

    def start_next_question(self) -> Problem:
        self.current_round += 1
        question_id = f"{self.match_id}-{self.current_round}-{get_random_string(6)}"
        self.question = generate_problem(
            question_id=question_id,
            round_number=self.current_round,
            total_rounds=self.round_count,
            difficulty=self.difficulty,
        )
        self.status = MATCH_IN_PROGRESS
        return self.question

    def scores_payload(self, sessions: Dict[str, object]) -> List[dict]:
        payload = []
        for session_id in self.players:
            session = sessions.get(session_id)
            if session is None:
                continue
            payload.append({
                "player_id": session.player_id,
                "name": session.name,
                "score": self.scores.get(session_id, 0),
            })
        return payload

    def match_payload(self, sessions: Dict[str, object]) -> dict:
        return {
            "status": self.status,
            "round_count": self.round_count,
            "difficulty": self.difficulty,
            "current_round": self.current_round,
            "countdown_seconds": self.countdown_seconds if self.status == MATCH_COUNTDOWN else 0,
            "question": self.question.public_payload() if self.question and self.status == MATCH_IN_PROGRESS else None,
            "scores": self.scores_payload(sessions),
            "last_winner_player_id": self.last_winner_player_id,
        }

    def snapshot_players(self, sessions: Dict[str, object]) -> List[dict]:
        roster = []
        for session_id in self.players:
            session = sessions.get(session_id)
            if session is None:
                continue
            roster.append({
                "player_id": session.player_id,
                "name": session.name,
                "is_host": session_id == self.host_session_id,
                "connected": session_id in self.connected,
                "score": self.scores.get(session_id, 0),
            })
        return roster
