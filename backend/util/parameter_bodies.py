from pydantic import BaseModel
from typing import Generic, TypeVar, Optional, List

class CreateGame(BaseModel):
    player_name: str
    game_id: Optional[str] = None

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
    total_rounds: int
    prompt: str
    operands: List[int]
    operators: List[str]

class ScoreEntry(BaseModel):
    player_id: str
    name: Optional[str] = None
    score: int

class LobbyStateData(BaseModel):
    game_id: str
    host_player_id: Optional[str] = None
    you: LobbyPlayer
    players: List[LobbyPlayer]
    status: str = "WAITING"
    round_count: int = 10
    difficulty: str = "medium"
    current_round: int = 0
    countdown_seconds: int = 0
    question: Optional[QuestionData] = None
    scores: List[ScoreEntry] = []
    last_winner_player_id: Optional[str] = None

DataT = TypeVar('DataT')

class ResponseEnvelope(BaseModel, Generic[DataT]):
    status: str = "success"
    data: Optional[DataT] = None
    error: Optional[str] = None
