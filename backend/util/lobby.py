from typing import Dict, List, Optional


class Lobby:
    def __init__(self, id: str):
        self.id = id
        # Session ids in join order. The first remaining player is host.
        self.players: List[str] = []
        self.host_session_id: Optional[str] = None
        self.connected: set[str] = set()

    def add_player(self, player_id: str) -> bool:
        """Add a session to the lobby. Returns True when the player is new."""
        if player_id in self.players:
            return False
        self.players.append(player_id)
        if self.host_session_id is None:
            self.host_session_id = player_id
        return True

    def remove_player(self, player_id: str) -> None:
        if player_id in self.players:
            self.players.remove(player_id)
        self.connected.discard(player_id)
        if self.host_session_id == player_id:
            self.host_session_id = self.players[0] if self.players else None

    def mark_connected(self, player_id: str) -> None:
        if player_id in self.players:
            self.connected.add(player_id)

    def mark_disconnected(self, player_id: str) -> None:
        self.connected.discard(player_id)

    def is_member(self, player_id: str) -> bool:
        return player_id in self.players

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
            })
        return roster
