import asyncio
import math
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

from .helper_functions import get_random_string
from .problem_generator import (
    DEFAULT_DIFFICULTY,
    DEFAULT_TARGET_SCORE,
    DEFAULT_TIME_LIMIT_SECONDS,
    DEFAULT_WIN_MODE,
    Problem,
    generate_problem,
    normalize_difficulty,
    normalize_operators,
    normalize_target_score,
    normalize_time_limit_seconds,
    normalize_win_mode,
)


MATCH_WAITING = "WAITING"
MATCH_COUNTDOWN = "COUNTDOWN"
MATCH_IN_PROGRESS = "IN_PROGRESS"
MATCH_FINISHED = "FINISHED"

FINISH_TARGET_SCORE = "target_score"
FINISH_TIME_UP = "time_up"


@dataclass
class PlayerMatchStats:
    attempts: int = 0
    correct_answers: int = 0
    fastest_correct_ms: Optional[int] = None

    def accuracy(self) -> Optional[float]:
        """Return accuracy as a percentage, or None when the player has 0 attempts."""
        if self.attempts <= 0:
            return None
        return round((self.correct_answers / self.attempts) * 100, 1)

    def reset(self) -> None:
        self.attempts = 0
        self.correct_answers = 0
        self.fastest_correct_ms = None


class Lobby:
    def __init__(
        self,
        id: str,
        win_mode: Optional[str] = None,
        target_score: Optional[int] = None,
        time_limit_seconds: Optional[int] = None,
        difficulty: Optional[str] = None,
        operators: Optional[List[str]] = None,
    ):
        self.id = id
        # Session ids in join order. The first remaining player is host.
        self.players: List[str] = []
        self.host_session_id: Optional[str] = None
        self.connected: set[str] = set()
        self.lock = asyncio.Lock()
        self.broadcast_lock = asyncio.Lock()
        self.win_mode = normalize_win_mode(win_mode)
        self.target_score = normalize_target_score(target_score)
        self.time_limit_seconds = normalize_time_limit_seconds(time_limit_seconds)
        self.difficulty = normalize_difficulty(difficulty)
        self.operators = normalize_operators(operators)
        self.reset_match()

    def reset_match(self) -> None:
        """Clear per-match state while keeping lobby settings."""
        self.status = MATCH_WAITING
        self.current_round = 0
        self.question: Optional[Problem] = None
        self.question_issued_at: Optional[float] = None
        # Timed matches share a sequence, but each player advances independently.
        self.timed_sequence: list[Problem] = []
        self.timed_positions: dict[str, int] = {}
        self.timed_started: dict[str, float] = {}
        self.scores: Dict[str, int] = {session_id: 0 for session_id in self.players}
        self.stats: Dict[str, PlayerMatchStats] = {
            session_id: PlayerMatchStats() for session_id in self.players
        }
        self.wrong_guesses: Dict[str, int] = {}
        self.match_id: Optional[str] = None
        self.claimed_question_ids: set[str] = set()
        self.countdown_ends_at: Optional[float] = None
        self.timer_duration: Optional[float] = None
        self.last_winner_player_id: Optional[str] = None
        self.timer_ends_at: Optional[float] = None
        self.finish_reason: Optional[str] = None

    def add_player(self, player_id: str) -> bool:
        """Add a session to the lobby. Returns True when the player is new."""
        if player_id in self.players:
            return False
        self.players.append(player_id)
        self.scores[player_id] = 0
        self.stats[player_id] = PlayerMatchStats()
        if self.host_session_id is None:
            self.host_session_id = player_id
        return True

    def remove_player(self, player_id: str) -> None:
        if player_id in self.players:
            self.players.remove(player_id)
        self.connected.discard(player_id)
        self.scores.pop(player_id, None)
        self.stats.pop(player_id, None)
        self.timed_positions.pop(player_id, None)
        self.timed_started.pop(player_id, None)
        self.wrong_guesses.pop(player_id, None)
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

    def apply_settings(
        self,
        win_mode: Optional[str] = None,
        target_score: Optional[int] = None,
        time_limit_seconds: Optional[int] = None,
        difficulty: Optional[str] = None,
        operators: Optional[List[str]] = None,
    ) -> None:
        if self.status not in (MATCH_WAITING, MATCH_FINISHED):
            raise ValueError("Match settings can only be changed before a match starts.")
        if win_mode is not None:
            self.win_mode = normalize_win_mode(win_mode)
        if target_score is not None:
            self.target_score = normalize_target_score(target_score)
        if time_limit_seconds is not None:
            self.time_limit_seconds = normalize_time_limit_seconds(time_limit_seconds)
        if difficulty is not None:
            self.difficulty = normalize_difficulty(difficulty)
        if operators is not None:
            self.operators = normalize_operators(operators)

    def begin_match(
        self,
        win_mode: Optional[str] = None,
        target_score: Optional[int] = None,
        time_limit_seconds: Optional[int] = None,
        difficulty: Optional[str] = None,
        operators: Optional[List[str]] = None,
    ) -> None:
        if self.status not in (MATCH_WAITING, MATCH_FINISHED):
            raise ValueError("A match is already in progress.")
        if not self.players:
            raise ValueError("At least one player is required to start a match.")
        self.apply_settings(win_mode, target_score, time_limit_seconds, difficulty, operators)
        self.reset_match()
        self.match_id = get_random_string(10)
        self.status = MATCH_COUNTDOWN

    def schedule_countdown(self, delay: float, timer_duration: float) -> None:
        self.countdown_ends_at = time.time() + max(0.0, delay)
        if self.win_mode == "timer":
            self.timer_duration = timer_duration

    @property
    def countdown_seconds(self) -> int:
        if self.countdown_ends_at is None:
            return 0
        return max(0, math.ceil(self.countdown_ends_at - time.time()))

    def timer_expired(self) -> bool:
        return (
            self.status == MATCH_IN_PROGRESS
            and self.win_mode == "timer"
            and self.timer_ends_at is not None
            and time.time() >= self.timer_ends_at
        )

    def _new_problem(self, number: int) -> Problem:
        return generate_problem(
            question_id=f"{self.match_id}-{number}-{get_random_string(6)}",
            round_number=number,
            difficulty=self.difficulty,
            operators=self.operators,
        )

    def question_for(self, session_id: str | None) -> Problem | None:
        if self.timed_sequence and session_id is not None:
            return self.timed_sequence[self.timed_positions.get(session_id, 0)]
        return self.question

    def advance_timed_player(self, session_id: str) -> None:
        # Keep question 1 as the shared starting point, including for a match
        # restored from a snapshot written before individual progress existed.
        if not self.timed_sequence:
            self.timed_sequence.append(self.question)
        position = self.timed_positions.get(session_id, 0) + 1
        if position == len(self.timed_sequence):
            self.timed_sequence.append(self._new_problem(self.current_round + position))
        self.timed_positions[session_id] = position
        self.timed_started[session_id] = time.time()
        self.wrong_guesses.pop(session_id, None)

    def start_next_question(self) -> Problem:
        self.countdown_ends_at = None
        self.current_round += 1
        self.wrong_guesses = {}
        self.question = self._new_problem(self.current_round)
        self.question_issued_at = time.time()
        self.status = MATCH_IN_PROGRESS
        return self.question

    def start_match_timer(self, duration_seconds: float) -> None:
        self.timer_ends_at = time.time() + max(0.0, float(duration_seconds))

    def remaining_seconds(self) -> int:
        if self.win_mode != "timer" or self.timer_ends_at is None:
            return 0
        if self.status != MATCH_IN_PROGRESS:
            return 0
        return max(0, int(math.ceil(self.timer_ends_at - time.time())))

    def _stats_for(self, session_id: str) -> PlayerMatchStats:
        stats = self.stats.get(session_id)
        if stats is None:
            stats = PlayerMatchStats()
            self.stats[session_id] = stats
        return stats

    def record_attempt(self, session_id: str) -> None:
        self._stats_for(session_id).attempts += 1

    def record_wrong_guess(self, session_id: str) -> int:
        """Record a wrong guess on the active question.

        The first wrong guess by a player on a question is free. Each later
        wrong guess on that same question deducts 1 point. Returns the
        penalty applied (0 or 1). Scores may become negative.
        """
        self.record_attempt(session_id)
        count = self.wrong_guesses.get(session_id, 0) + 1
        self.wrong_guesses[session_id] = count
        if count <= 1:
            return 0
        self.scores[session_id] = self.scores.get(session_id, 0) - 1
        return 1

    def record_correct_win(self, session_id: str) -> int:
        """Award +1 for the first correct answer and update fastest-win timing."""
        self.record_attempt(session_id)
        self.scores[session_id] = self.scores.get(session_id, 0) + 1
        stats = self._stats_for(session_id)
        stats.correct_answers += 1
        elapsed_ms = 0
        issued_at = self.timed_started.get(session_id, self.question_issued_at)
        if issued_at is not None:
            elapsed_ms = max(0, int(round((time.time() - issued_at) * 1000)))
        if stats.fastest_correct_ms is None or elapsed_ms < stats.fastest_correct_ms:
            stats.fastest_correct_ms = elapsed_ms
        return self.scores[session_id]

    def player_reached_target(self, session_id: str) -> bool:
        return (
            self.win_mode == "target_score"
            and self.scores.get(session_id, 0) >= self.target_score
        )

    def finish_match(self, reason: str) -> None:
        self.status = MATCH_FINISHED
        self.question = None
        self.timed_sequence.clear()
        self.timed_positions.clear()
        self.timed_started.clear()
        self.question_issued_at = None
        self.wrong_guesses = {}
        self.finish_reason = reason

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

    def leaderboard_payload(self, sessions: Dict[str, object]) -> List[dict]:
        """Ranked leaderboard using standard competition ranking (1, 1, 3).

        Sort is score descending, then fastest correct answer (missing last),
        then join order. Tied scores share a rank.
        """
        entries = []
        for join_index, session_id in enumerate(self.players):
            session = sessions.get(session_id)
            if session is None:
                continue
            stats = self.stats.get(session_id) or PlayerMatchStats()
            fastest = stats.fastest_correct_ms if stats.correct_answers > 0 else None
            entries.append({
                "player_id": session.player_id,
                "name": session.name,
                "score": self.scores.get(session_id, 0),
                "accuracy": stats.accuracy(),
                "fastest_correct_ms": fastest,
                "correct_answers": stats.correct_answers,
                "total_attempts": stats.attempts,
                "_join_index": join_index,
                "_fastest_sort": fastest if fastest is not None else float("inf"),
            })

        entries.sort(key=lambda entry: (-entry["score"], entry["_fastest_sort"], entry["_join_index"]))

        ranked = []
        previous_score = None
        current_rank = 0
        for index, entry in enumerate(entries):
            if previous_score is None or entry["score"] != previous_score:
                current_rank = index + 1
                previous_score = entry["score"]
            ranked.append({
                "rank": current_rank,
                "player_id": entry["player_id"],
                "name": entry["name"],
                "score": entry["score"],
                "accuracy": entry["accuracy"],
                "fastest_correct_ms": entry["fastest_correct_ms"],
                "correct_answers": entry["correct_answers"],
                "total_attempts": entry["total_attempts"],
            })
        return ranked

    def match_payload(self, sessions: Dict[str, object], session_id: str | None = None) -> dict:
        question = self.question_for(session_id)
        leaderboard = self.leaderboard_payload(sessions) if self.status == MATCH_FINISHED else []
        return {
            "status": self.status,
            "win_mode": self.win_mode,
            "target_score": self.target_score,
            "time_limit_seconds": self.time_limit_seconds,
            "difficulty": self.difficulty,
            "operators": self.operators,
            "current_round": question.round_number if question else self.current_round,
            "countdown_seconds": self.countdown_seconds if self.status == MATCH_COUNTDOWN else 0,
            "ends_at": self.timer_ends_at if self.win_mode == "timer" else None,
            "remaining_seconds": self.remaining_seconds(),
            "question": question.public_payload() if question and self.status == MATCH_IN_PROGRESS else None,
            "scores": self.scores_payload(sessions),
            "leaderboard": leaderboard,
            "last_winner_player_id": self.last_winner_player_id,
            "finish_reason": self.finish_reason,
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
