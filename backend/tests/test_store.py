import asyncio
import json
import os
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from util.lobby import Lobby
from util.session import Session
from util.store import RedisStore, Snapshot


def active_game() -> Snapshot:
    state = Snapshot()
    lobby = Lobby("ABCD", operators=["mod", "percent"])
    state.lobbies[lobby.id] = lobby
    for sid in ("host", "guest"):
        session = Session(sid)
        session.set_name(sid)
        session.set_lobby(lobby.id)
        state.sessions[sid] = session
        lobby.add_player(sid)
        lobby.mark_connected(sid)
    lobby.begin_match(win_mode="timer")
    lobby.start_next_question()
    lobby.start_match_timer(60)
    lobby.record_wrong_guess("host")
    lobby.record_correct_win("guest")
    lobby.claimed_question_ids.add(lobby.question.question_id)
    return state


def test_snapshot_round_trip():
    state = active_game()
    state.extra["outbox"] = [{"match_id": "pending"}]
    state.disconnect_deadlines["host"] = 1234
    state.disconnect_lobbies["host"] = "ABCD"
    raw = state.dumps()
    saved = Snapshot.loads("v1", raw)
    assert saved.dumps() == raw
    assert saved.version == "v1"
    original = state.lobbies["ABCD"]
    restored = saved.lobbies["ABCD"]
    assert restored.question == original.question
    assert restored.operators == ["mod", "percent"]
    assert restored.stats["guest"].accuracy() == 100
    assert restored.lock is not original.lock
    assert restored.broadcast_lock is not original.broadcast_lock
    restored.remove_player("guest")
    assert original.is_member("guest")


def test_individual_expiry_while_other_games_are_active(monkeypatch):
    state = active_game()
    state.disconnect_deadlines["host"] = 1234
    state.disconnect_lobbies["host"] = "ABCD"
    state.sessions["other"] = Session("other")
    now = 100
    monkeypatch.setattr("util.store.time.time", lambda: now)
    state.dumps()
    now += 5
    state.touch("guest")
    now += 5
    state.touch("other")
    state.expire(10)
    assert not state.disconnect_deadlines
    assert not state.disconnect_lobbies
    assert state.lobbies["ABCD"].host_session_id == "guest"
    assert state.lobbies["ABCD"].connected == {"guest"}
    now += 5
    state.expire(10)
    assert set(state.sessions) == {"other"}
    assert not state.lobbies


def test_redis_atomic_commit():
    url = os.getenv("TEST_REDIS_URL")
    if not url:
        pytest.skip("Provide TEST_REDIS_URL to run Redis integration tests")

    async def exercise():
        async with Redis.from_url(url, decode_responses=True) as redis:
            store = RedisStore(redis, prefix=f"test:{uuid4().hex}", ttl=60)
            try:
                assert await store.commit(active_game(), [])
                assert 0 < await redis.ttl(store.key) <= 60
                first, second = await asyncio.gather(store.load(), store.load())
                async with redis.pubsub() as bus:
                    await bus.subscribe(store.channel)
                    assert (await bus.get_message(timeout=2))["type"] == "subscribe"
                    for state, sid in ((first, "host"), (second, "guest")):
                        state.lobbies["ABCD"].record_correct_win(sid)
                    results = await asyncio.gather(
                        store.commit(first, [{"winner": "host"}, {"next": True}]),
                        store.commit(second, [{"winner": "guest"}, {"next": True}]),
                    )
                    assert results.count(True) == 1
                    winner = "host" if results[0] else "guest"
                    assert json.loads((await bus.get_message(timeout=2))["data"]) == {"winner": winner}
                    assert json.loads((await bus.get_message(timeout=2))["data"]) == {"next": True}
                    assert await bus.get_message(timeout=0.1) is None
                current = await store.load()
                assert current.lobbies["ABCD"].scores == (first if results[0] else second).lobbies["ABCD"].scores
                current.extra["outbox"] = [{"match_id": "pending"}]
                assert await store.commit(current, [])
                assert await redis.ttl(store.key) == -1
                current.extra["outbox"].clear()
                assert await store.commit(current, [])
                assert 0 < await redis.ttl(store.key) <= 60
            finally:
                await redis.delete(store.key)

    asyncio.run(exercise())
