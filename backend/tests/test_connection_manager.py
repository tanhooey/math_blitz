import asyncio
import os
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from util.connection_manager import ConnectionManager
from util.store import RedisStore

TEST_REDIS_URL = os.getenv("TEST_REDIS_URL")


class Socket:
    def __init__(self):
        self.messages = asyncio.Queue()
        self.code = None

    async def send_json(self, message):
        await self.messages.put(message)

    async def receive(self):
        return await asyncio.wait_for(self.messages.get(), timeout=1)

    async def close(self, code):
        self.code = code


@pytest.mark.parametrize("url", [None, TEST_REDIS_URL] if TEST_REDIS_URL else [None])
def test_distributed_delivery_and_presence(url):
    async def scenario():
        if url:
            redis = Redis.from_url(url, decode_responses=True)
        else:
            redis = pytest.importorskip("fakeredis").FakeAsyncRedis(decode_responses=True)
        store = RedisStore(redis, prefix=f"test:{uuid4().hex}")
        first, second = ConnectionManager(), ConnectionManager()
        a, b = Socket(), Socket()
        await first.start(redis, store.channel)
        await second.start(redis, store.channel)
        try:
            await first.register_socket("host", a, "game")
            await second.register_socket("guest", b, "game")
            assert not await first.missing(["host", "guest"], "game")
            assert not await second.present("host", "other")
            state = await store.load()
            stale = await store.load()
            with first.batch() as initial:
                await first.broadcast(["guest"], {"before": True})
                await first.reply(a, {"first": True})
            with second.batch() as guest:
                await second.reply(b, {"second": True})
            assert await store.commit(state, initial + guest)
            assert await a.receive() == {"first": True}
            assert await b.receive() == {"second": True}

            with first.batch() as lost:
                await first.broadcast(["host", "guest"], {"stale": True})
            assert not await store.commit(stale, lost)
            with first.batch() as events:
                await first.broadcast(["host", "guest"], {"skip": True}, game_id="other")
                await first.broadcast(["host", "guest"], {"round": 1}, exclude="host")
                await first.broadcast(["host", "guest"], {"round": 2}, game_id="game")
            assert await store.commit(await store.load(), events)
            assert await a.receive() == {"round": 2}
            assert await b.receive() == {"round": 1}
            assert await b.receive() == {"round": 2}

            replacement = Socket()
            await first.register_socket("guest", replacement, "game")
            with second.batch() as closing:
                await second.close_socket(b)
            assert await store.commit(await store.load(), closing)
            await second.wait_closed(b)
            assert b.code == 1000
            await second.unregister_socket("guest", b)
            assert await second.present("guest", "game")
            await first.unregister_socket("guest", replacement)
            assert not await second.present("guest", "game")
        finally:
            await first.stop()
            await second.stop()
            await redis.delete(store.key)
            await redis.aclose()

    asyncio.run(scenario())


def test_slow_client_does_not_block_others():
    class SlowSocket(Socket):
        async def send_json(self, message):
            await asyncio.Event().wait()

    async def scenario():
        redis = pytest.importorskip("fakeredis").FakeAsyncRedis(decode_responses=True)
        store = RedisStore(redis)
        manager = ConnectionManager()
        slow, fast = SlowSocket(), Socket()
        await manager.start(redis, store.channel)
        try:
            await manager.register_socket("slow", slow, "game")
            await manager.register_socket("fast", fast, "game")
            with manager.batch() as events:
                await manager.reply(slow, {"snapshot": True})
                await manager.reply(fast, {"snapshot": True})
                await manager.broadcast(["slow", "fast"], {"next": True})
            assert await store.commit(await store.load(), events)
            assert await fast.receive() == {"snapshot": True}
            assert await fast.receive() == {"next": True}
        finally:
            await manager.stop()
            await redis.aclose()

    asyncio.run(scenario())


def test_subscription_reset_closes_clients_even_if_redis_is_down(monkeypatch):
    async def scenario():
        redis = pytest.importorskip("fakeredis").FakeAsyncRedis(decode_responses=True)
        manager = ConnectionManager()
        socket = Socket()
        await manager.start(redis, "feed")

        async def unavailable(*args):
            raise ConnectionError("Offline")

        try:
            await manager.register_socket("guest", socket, "game")
            monkeypatch.setattr(redis, "zrem", unavailable)
            await manager._reset_sockets()
            assert socket.code == 1012
            assert not manager.is_connected("guest")
        finally:
            await manager.stop()
            await redis.aclose()

    asyncio.run(scenario())
