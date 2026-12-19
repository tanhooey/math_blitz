from pydantic import BaseModel
from typing import Generic, TypeVar, Optional

class CreateGame(BaseModel):
    player_name: str
    game_id: Optional[str] = None

class GameIdData(BaseModel):
    game_id: str

DataT = TypeVar('DataT')

class ResponseEnvelope(BaseModel, Generic[DataT]):
    status: str = "success"
    data: Optional[DataT] = None
    error: Optional[str] = None
