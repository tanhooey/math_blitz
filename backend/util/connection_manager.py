"""Process-local sockets, with optional Redis fan-out and expiring socket leases."""

import asyncio
import json
import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from uuid import uuid4

from fastapi import WebSocket

log = logging.getLogger(__name__)
LEASE_SECONDS = 15


@dataclass
class _Socket:
    session_id: str
    game_id: str
    websocket: WebSocket
    token: str = field(default_factory=lambda: uuid4().hex)
    outgoing: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=128))
    ready: bool = False
    sender: asyncio.Task | None = None
    closed: asyncio.Event = field(default_factory=asyncio.Event)


class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[str, list[WebSocket]] = {}
        self._sockets: dict[WebSocket, _Socket] = {}
        self._tokens: dict[str, _Socket] = {}
        self._events = ContextVar("pending_events", default=None)
        self._redis = None
        self._tasks = []

    async def start(self, redis_client, channel: str):
        self._redis = redis_client
        self._channel = channel
        self._ready = asyncio.Event()
        self._lease_lock = asyncio.Lock()
        # A subscription command alone does not guarantee it is active yet.
        pubsub = await self._subscribe()
        self._tasks = [
            asyncio.create_task(self._listen(pubsub)),
            asyncio.create_task(self._heartbeat()),
        ]

    async def stop(self):
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        await self._reset_sockets()
        self._redis = None

    async def _subscribe(self):
        pubsub = self._redis.pubsub()
        try:
            await pubsub.subscribe(self._channel)
            ack = await pubsub.get_message(timeout=5)
            if not ack or ack["type"] != "subscribe":
                raise ConnectionError("Redis subscription timed out")
            self._ready.set()
            return pubsub
        except BaseException:
            await pubsub.aclose()
            raise

    async def _listen(self, pubsub):
        try:
            while True:
                try:
                    if pubsub is None:
                        pubsub = await self._subscribe()
                    async for item in pubsub.listen():
                        if item["type"] == "subscribe":
                            # redis-py reconnected automatically. Pub/Sub cannot replay.
                            raise ConnectionError("Redis subscription interrupted")
                        if item["type"] == "message":
                            self._dispatch(json.loads(item["data"]))
                    raise ConnectionError("Redis subscription ended")
                except Exception:
                    self._ready.clear()
                    log.exception("Reconnecting live feeds after subscription loss")
                    await self._reset_sockets()
                    if pubsub is not None:
                        await pubsub.aclose()
                        pubsub = None
                    await asyncio.sleep(1)
        finally:
            if pubsub is not None:
                await pubsub.aclose()

    async def _reset_sockets(self):
        async def reset(sock):
            if sock.sender:
                sock.sender.cancel()
            await self._drop(sock)

        await asyncio.gather(*(reset(s) for s in list(self._sockets.values())), return_exceptions=True)

    def _key(self, session_id, game_id):
        return f"{self._channel}:presence:{game_id}:{session_id}"

    def _renew(self, pipe, sock):
        key = self._key(sock.session_id, sock.game_id)
        now = time.time()
        pipe.zremrangebyscore(key, "-inf", now)
        pipe.zadd(key, {sock.token: now + LEASE_SECONDS})
        pipe.expire(key, LEASE_SECONDS)

    async def _heartbeat(self):
        while True:
            await asyncio.sleep(LEASE_SECONDS / 3)
            try:
                async with self._lease_lock:
                    async with self._redis.pipeline(transaction=False) as pipe:
                        for sock in self._sockets.values():
                            self._renew(pipe, sock)
                        await pipe.execute()
            except Exception:
                log.exception("WebSocket lease renewal failed")

    async def register_socket(self, session_id, websocket, game_id):
        sock = _Socket(session_id, game_id, websocket)
        if self._redis is not None:
            await asyncio.wait_for(self._ready.wait(), timeout=5)
            async with self._redis.pipeline() as pipe:
                self._renew(pipe, sock)
                await pipe.execute()
            if not self._ready.is_set():
                raise ConnectionError("Redis subscription unavailable")
            sock.sender = asyncio.create_task(self._send_loop(sock))
        self._sockets[websocket] = sock
        self._tokens[sock.token] = sock
        self.register(session_id, websocket)

    async def unregister_socket(self, session_id, websocket):
        sock = self._sockets.pop(websocket, None)
        self.disconnect(session_id, websocket)
        if sock:
            self._tokens.pop(sock.token, None)
        if sock and sock.sender:
            sock.closed.set()
            if sock.sender != asyncio.current_task():
                sock.sender.cancel()
                await asyncio.gather(sock.sender, return_exceptions=True)
            # Do not race a heartbeat that still has our token in its pipeline.
            try:
                async with asyncio.timeout(2):
                    async with self._lease_lock:
                        await self._redis.zrem(self._key(session_id, sock.game_id), sock.token)
            except Exception:
                log.warning("Could not release WebSocket lease, waiting for expiry", exc_info=True)

    async def missing_by_game(self, lobbies):
        pairs = [(lobby.id, sid) for lobby in lobbies for sid in lobby.connected]
        absent = {}
        for game_id, sid in await self._missing_pairs(pairs):
            absent.setdefault(game_id, set()).add(sid)
        return absent

    async def missing(self, session_ids, game_id) -> set[str]:
        pairs = [(game_id, sid) for sid in session_ids]
        return {sid for _, sid in await self._missing_pairs(pairs)}

    async def _missing_pairs(self, pairs):
        if self._redis is None:
            return [(gid, sid) for gid, sid in pairs if not self.is_connected(sid)]
        if not pairs:
            return []
        async with self._redis.pipeline(transaction=False) as pipe:
            now = time.time()
            for gid, sid in pairs:
                pipe.zcount(self._key(sid, gid), now, "+inf")
            counts = await pipe.execute()
        return [pair for pair, count in zip(pairs, counts) if not count]

    async def present(self, session_id, game_id) -> bool:
        return not await self.missing([session_id], game_id)

    @contextmanager
    def batch(self):
        """Only the winning state transaction publishes its ordered messages."""
        events = []
        token = self._events.set(events)
        try:
            yield events
        finally:
            self._events.reset(token)

    async def reply(self, websocket, message):
        events = self._events.get()
        if events is None:
            await websocket.send_json(message)
        else:
            events.append({"socket": self._sockets[websocket].token, "message": message})

    async def close_socket(self, websocket, code=1000):
        events = self._events.get()
        if events is None:
            await websocket.close(code=code)
        else:
            events.append({"socket": self._sockets[websocket].token, "close": code})

    async def wait_closed(self, websocket):
        sock = self._sockets.get(websocket)
        if sock and sock.sender:
            try:
                await asyncio.wait_for(sock.closed.wait(), timeout=3)
            except asyncio.TimeoutError:
                await websocket.close(code=1012)

    def _dispatch(self, event):
        if "socket" in event:
            sock = self._tokens.get(event["socket"])
            if sock:
                # First direct reply is the connecting player's initial snapshot.
                sock.ready = True
                self._enqueue(sock, event)
            return
        for sid in event["sessions"]:
            for ws in self.active_connections.get(sid, []):
                sock = self._sockets[ws]
                if sock.ready and event.get("game_id") in (None, sock.game_id):
                    self._enqueue(sock, event)

    def _enqueue(self, sock, event):
        if sock.closed.is_set():
            return
        if sock.outgoing.full():
            # A lagging connection must resync, never silently skip scores.
            sock.closed.set()
            sock.sender.cancel()
            sock.sender = asyncio.create_task(self._drop(sock))
        else:
            sock.outgoing.put_nowait(event)

    async def _drop(self, sock):
        try:
            await asyncio.wait_for(sock.websocket.close(code=1012), timeout=2)
        except Exception:
            log.debug("WebSocket already closed", exc_info=True)
        finally:
            await self.unregister_socket(sock.session_id, sock.websocket)

    async def _send_loop(self, sock):
        try:
            while True:
                event = await sock.outgoing.get()
                if "close" in event:
                    await sock.websocket.close(code=event["close"])
                    return
                await asyncio.wait_for(sock.websocket.send_json(event["message"]), timeout=5)
        except Exception:
            await self._drop(sock)
        finally:
            sock.closed.set()

    def register(self, session_id: str, websocket: WebSocket):
        self.active_connections.setdefault(session_id, []).append(websocket)

    def disconnect(self, session_id: str, websocket: WebSocket):
        connections = self.active_connections.get(session_id)
        if not connections:
            return
        if websocket in connections:
            connections.remove(websocket)
        if not connections:
            del self.active_connections[session_id]

    def is_connected(self, session_id: str) -> bool:
        return bool(self.active_connections.get(session_id))

    async def send_json(self, session_id: str, message: dict, game_id=None):
        await self.broadcast([session_id], message, game_id=game_id)

    async def broadcast(self, session_ids, message: dict, exclude=None, game_id=None):
        ids = [sid for sid in session_ids if sid != exclude]
        events = self._events.get()
        if events is not None:
            events.append({"sessions": ids, "game_id": game_id, "message": message})
            return
        for sid in ids:
            for ws in list(self.active_connections.get(sid, [])):
                sock = self._sockets.get(ws)
                if sock and game_id and game_id != sock.game_id:
                    continue
                try:
                    await ws.send_json(message)
                except Exception:
                    await self.unregister_socket(sid, ws)
