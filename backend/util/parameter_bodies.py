from pydantic import BaseModel
from typing import Generic, TypeVar, Optional, List

class CreateGame(BaseModel):
    player_name: str
    game_id: Optional[str] = None
    win_mode: Optional[str] = None
    target_score: Optional[int] = None
    time_limit_seconds: Optional[int] = None
    difficulty: Optional[str] = None
    operators: Optional[List[str]] = None

class GameIdData(BaseModel):
    game_id: str

class LobbyPlayer(BaseModel):
    player_id: str
    name: Optional[str] = None
    is_host: bool
    connected: bool
    score: int = 0

class QuestionData(BaseModel):
    question_id: str
    round: int
    prompt: str
    operands: List[int]
    operators: List[str]

class ScoreEntry(BaseModel):
    player_id: str
    name: Optional[str] = None
    score: int

class LeaderboardEntry(BaseModel):
    rank: int
    player_id: str
    name: Optional[str] = None
    score: int
    accuracy: Optional[float] = None
    fastest_correct_ms: Optional[int] = None
    correct_answers: int = 0
    total_attempts: int = 0

class LobbyStateData(BaseModel):
    game_id: str
    host_player_id: Optional[str] = None
    you: LobbyPlayer
    players: List[LobbyPlayer]
    status: str = "WAITING"
    win_mode: str = "target_score"
    target_score: int = 15
    time_limit_seconds: int = 60
    difficulty: str = "medium"
    operators: List[str]
    current_round: int = 0
    countdown_seconds: int = 0
    ends_at: Optional[float] = None
    remaining_seconds: int = 0
    question: Optional[QuestionData] = None
    scores: List[ScoreEntry] = []
    leaderboard: List[LeaderboardEntry] = []
    last_winner_player_id: Optional[str] = None
    finish_reason: Optional[str] = None

DataT = TypeVar('DataT')

class ResponseEnvelope(BaseModel, Generic[DataT]):
    status: str = "success"
    data: Optional[DataT] = None
    error: Optional[str] = None
