from .helper_functions import get_random_string


class Session():
    def __init__(self, session_id):
        self.session_id = session_id
        self.player_id = get_random_string(12)
        self.name = None
        self.lobby_id = None
        self.account_id: int | None = None

    def set_name(self, name: str):
        self.name = name

    def set_lobby(self, lobby_id):
        self.lobby_id = lobby_id
