"""Shared MathBlitz state. A transaction reads one consistent game snapshot.

All workers may attempt the same mutation. Only the winner of the version
check writes state and publishes its events. Callers must retry from a fresh
snapshot on conflict and never perform external side effects before commit.
"""

import json
import time
from dataclasses import asdict, dataclass, field
from uuid import uuid4

from redis.asyncio import Redis

from .lobby import Lobby, PlayerMatchStats
from .problem_generator import Problem
from .session import Session


# New random versions prevent a stale writer matching a newly recreated key
# after an expiry. Redis runs the entire script without interleaving commands.
_COMMIT = """
local version = redis.call('HGET', KEYS[1], 'version') or ''
if version ~= ARGV[1] then return 0 end
redis.call('HSET', KEYS[1], 'version', ARGV[2], 'state', ARGV[3])
if ARGV[4] == '0' then
    redis.call('PERSIST', KEYS[1])
else
    redis.call('EXPIRE', KEYS[1], ARGV[4])
end
for i = 6, #ARGV do
    redis.call('PUBLISH', ARGV[5], ARGV[i])
end
return 1
"""


def _encode_lobby(lobby: Lobby) -> dict:
    local = {"lock", "broadcast_lock", "timer_task", "countdown_task"}
    data = {k: v for k, v in vars(lobby).items() if k not in local}
    data["connected"] = sorted(lobby.connected)
    data["claimed_question_ids"] = sorted(lobby.claimed_question_ids)
    data["stats"] = {sid: asdict(stats) for sid, stats in lobby.stats.items()}
    data["timed_sequence"] = [asdict(q) for q in lobby.timed_sequence]
    data["question"] = asdict(lobby.question) if lobby.question else None
    return data


def _decode_problem(data: dict) -> Problem:
    return Problem(**{**data, "operands": tuple(data["operands"]), "operators": tuple(data["operators"])})


def _decode_lobby(data: dict) -> Lobby:
    lobby = Lobby(data["id"])
    data["connected"] = set(data["connected"])
    data["claimed_question_ids"] = set(data["claimed_question_ids"])
    data["stats"] = {sid: PlayerMatchStats(**s) for sid, s in data["stats"].items()}
    if data["question"]:
        data["question"] = _decode_problem(data["question"])
    data["timed_sequence"] = [_decode_problem(q) for q in data.get("timed_sequence", [])]
    vars(lobby).update(data)
    return lobby


@dataclass
class Snapshot:
    version: str | None = None
    sessions: dict[str, Session] = field(default_factory=dict)
    lobbies: dict[str, Lobby] = field(default_factory=dict)
    disconnect_deadlines: dict[str, float] = field(default_factory=dict)
    disconnect_lobbies: dict[str, str] = field(default_factory=dict)
    extra: dict = field(default_factory=dict)
    last_seen: dict[str, float] = field(default_factory=dict)

    def touch(self, session_id: str) -> None:
        if session_id in self.sessions:
            self.last_seen[session_id] = time.time()

    def expire(self, ttl: int) -> None:
        """Expire idle players even while unrelated games keep the key alive."""
        cutoff = time.time() - ttl
        for sid, seen in list(self.last_seen.items()):
            if seen > cutoff:
                continue
            del self.last_seen[sid]
            self.disconnect_deadlines.pop(sid, None)
            self.disconnect_lobbies.pop(sid, None)
            session = self.sessions.pop(sid, None)
            if session and session.lobby_id in self.lobbies:
                lobby = self.lobbies[session.lobby_id]
                lobby.remove_player(sid)
                if not lobby.players:
                    del self.lobbies[lobby.id]

    def dumps(self) -> str:
        now = time.time()
        self.last_seen = {sid: self.last_seen.get(sid, now) for sid in self.sessions}
        return json.dumps({
            "sessions": {sid: vars(s) for sid, s in self.sessions.items()},
            "lobbies": {gid: _encode_lobby(lobby) for gid, lobby in self.lobbies.items()},
            "disconnect_deadlines": self.disconnect_deadlines,
            "disconnect_lobbies": self.disconnect_lobbies,
            "last_seen": self.last_seen,
            "extra": self.extra,
        }, separators=(",", ":"), allow_nan=False)

    @classmethod
    def loads(cls, version: str, raw: str) -> "Snapshot":
        data = json.loads(raw)
        for sid, fields in data["sessions"].items():
            session = Session(sid)
            vars(session).update(fields)
            data["sessions"][sid] = session
        data["lobbies"] = {gid: _decode_lobby(lobby) for gid, lobby in data["lobbies"].items()}
        return cls(version=version, **data)


class RedisStore:
    """Use a Redis client configured with decode_responses=True."""

    def __init__(self, redis: Redis, prefix: str = "math_blitz", ttl: int = 3600):
        if not isinstance(ttl, int) or ttl <= 0:
            raise ValueError("Session TTL must be a positive number of seconds.")
        self.redis = redis
        self.key = f"{prefix}:state:v1"
        self.channel = f"{prefix}:events:v1"
        self.ttl = ttl

    async def load(self) -> Snapshot:
        version, raw = await self.redis.hmget(self.key, "version", "state")
        if version is None and raw is None:
            return Snapshot()
        state = Snapshot.loads(version, raw)
        state.expire(self.ttl)
        return state

    async def commit(self, snapshot: Snapshot, events: list[dict]) -> bool:
        version = uuid4().hex
        # Never discard pending match results during a database outage.
        ttl = 0 if snapshot.extra.get("outbox") else self.ttl
        saved = await self.redis.eval(
            _COMMIT, 1, self.key, snapshot.version or "", version,
            snapshot.dumps(), ttl, self.channel,
            *(json.dumps(event, allow_nan=False) for event in events),
        )
        if saved:
            snapshot.version = version
        return bool(saved)
