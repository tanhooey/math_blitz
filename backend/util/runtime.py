"""Each Redis operation works with its own snapshot, including on CAS retry."""
import asyncio
import logging
import os
import random
from contextlib import asynccontextmanager
from contextvars import ContextVar
from functools import wraps

from fastapi import HTTPException
from redis.asyncio import Redis

from . import accounts
from .connection_manager import ConnectionManager
from .store import RedisStore, Snapshot

log = logging.getLogger(__name__)
local = Snapshot()
_current = ContextVar("game_state", default=local)
state = _current.get
cm = ConnectionManager()
store: RedisStore | None = None


@asynccontextmanager
async def shared_state():
    global store
    url = os.getenv("REDIS_URL")
    if not url:
        yield
        return

    async with Redis.from_url(url, decode_responses=True, socket_connect_timeout=5) as redis:
        store = RedisStore(redis, prefix=os.getenv("REDIS_PREFIX", "math_blitz"))
        try:
            await cm.start(redis, store.channel)
            yield
        finally:
            await cm.stop()
            store = None


async def transact(operation, *args, session_id=None, readonly=False, **kwargs):
    if store is None:
        return await operation(*args, **kwargs)

    for attempt in range(16):
        snapshot = await store.load()
        token = _current.set(snapshot)
        try:
            if session_id:
                snapshot.touch(session_id)
            with cm.batch() as events:
                result = await operation(*args, **kwargs)
            if readonly or (result is UNCHANGED and not events):
                return result
            if await store.commit(snapshot, events):
                return result
        finally:
            _current.reset(token)
        await asyncio.sleep(random.uniform(0, min(0.1, 0.002 * 2**attempt)))
    raise HTTPException(status_code=503, detail="Game state is busy. Please retry.")


UNCHANGED = object()


def transactional(handler):
    @wraps(handler)
    async def wrapped(**kwargs):
        return await transact(lambda: handler(**kwargs), session_id=kwargs.get("session_id"))
    return wrapped


def queue_result(lobby):
    result = accounts.result(lobby, state().sessions)
    if result is not None:
        state().extra.setdefault("outbox", {})[lobby.match_id] = result


async def _pending():
    pending = list(state().extra.get("outbox", {}).items())
    return random.sample(pending, 25) if len(pending) > 25 else pending


async def _ack(match_id):
    if state().extra.get("outbox", {}).pop(match_id, None) is None:
        return UNCHANGED


async def deliver_results():
    """Only committed results reach SQL. Multiple workers can safely retry a match."""
    while True:
        try:
            for match_id, result in await transact(_pending, readonly=True):
                try:
                    await accounts.record_result(result)
                    await transact(_ack, match_id)
                except Exception:
                    log.exception("Could not deliver match %s, retrying", match_id)
            await asyncio.sleep(1)
        except Exception:
            log.exception("Match history delivery failed, retrying")
            await asyncio.sleep(5)
