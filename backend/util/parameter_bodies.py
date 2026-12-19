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

class LobbyStateData(BaseModel):
    game_id: str
    host_player_id: Optional[str] = None
    you: LobbyPlayer
    players: List[LobbyPlayer]

DataT = TypeVar('DataT')

class ResponseEnvelope(BaseModel, Generic[DataT]):
    status: str = "success"
    data: Optional[DataT] = None
    error: Optional[str] = None
