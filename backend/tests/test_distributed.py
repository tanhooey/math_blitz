"""Opt-in end-to-end test against a disposable TEST_REDIS_URL on Unix."""

import asyncio
import json
import os
import socket
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from websockets.asyncio.client import connect

from tests.conftest import solve_question


@asynccontextmanager
async def worker(env):
    # Pass the bound socket to avoid racing another test for the same port.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "uvicorn", "main:app", "--fd", str(listener.fileno()),
            "--log-level", "warning",
            cwd=Path(__file__).resolve().parents[1], env=env, pass_fds=(listener.fileno(),),
        )
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
            for _ in range(100):
                assert process.returncode is None, "uvicorn exited during startup"
                try:
                    (await client.get("/api/health")).raise_for_status()
                    break
                except httpx.ConnectError:
                    await asyncio.sleep(0.1)
            else:
                pytest.fail("uvicorn did not become ready")
            yield client, process
    finally:
        if process.returncode is None:
            process.kill()
        await process.wait()


def ws(client, game_id, session):
    return connect(
        f"ws://127.0.0.1:{client.base_url.port}/ws/{game_id}",
        additional_headers={"Cookie": f"session_id={session}"}, proxy=None,
    )


async def receive(connection, expected):
    for _ in range(12):
        event = json.loads(await asyncio.wait_for(connection.recv(), timeout=5))
        assert event["type"] != "error", event
        if event["type"] == expected:
            return event["payload"]
    pytest.fail(f"missing {expected}")


async def round_events(connection):
    # Winner receives private feedback before the broadcast. Loser gets it
    # afterwards, when the stale submission is retried against current state.
    messages = [json.loads(await asyncio.wait_for(connection.recv(), timeout=5)) for _ in range(3)]
    public = [message for message in messages if message["type"] != "answer_feedback"]
    assert [message["type"] for message in public] == ["round_won", "question"]
    feedback = next(message["payload"] for message in messages if message["type"] == "answer_feedback")
    return public, feedback


async def race_and_restart(mode):
    env = dict(
        os.environ,
        REDIS_URL=os.environ["TEST_REDIS_URL"],
        REDIS_PREFIX=f"test:{uuid4().hex}",
        DATABASE_URL="",
        LOBBY_RECONNECT_GRACE_SECONDS="30",
        MATCH_COUNTDOWN_SECONDS="0.1",
        MATCH_TIME_LIMIT_OVERRIDE_SECONDS="",
    )
    async with worker(env) as (host, host_proc), worker(env) as (guest, guest_proc):
        for client in (host, guest):
            (await client.get("/api/start_session")).raise_for_status()
        host_session = host.cookies["session_id"]
        game = await host.post("/api/create_game", json={"player_name": "Ada", "win_mode": mode})
        game_id = game.raise_for_status().json()["data"]["game_id"]
        join = await guest.post("/api/join_game", json={"player_name": "Bea", "game_id": game_id})
        join.raise_for_status()

        async with ws(host, game_id, host_session) as a, ws(guest, game_id, guest.cookies["session_id"]) as b:
            await receive(a, "lobby_state")
            await receive(b, "lobby_state")
            await a.send(json.dumps({"type": "start_match"}))
            first = await receive(a, "question")
            assert first == await receive(b, "question")
            answer = json.dumps({
                "type": "submit_answer",
                "payload": {"question_id": first["question_id"], "answer": solve_question(first)},
            })
            if mode == "timer":
                await a.send(answer)
                second = await receive(a, "question")
                assert json.loads(await b.recv())["type"] == "scores_updated"
                await b.send(json.dumps({"type": "sync"}))
                snapshot = await receive(b, "lobby_state")
                assert snapshot["question"]["question_id"] == first["question_id"]
                assert snapshot["current_round"] == 1
            else:
                await asyncio.gather(a.send(answer), b.send(answer))
                (public_a, reply_a), (public_b, reply_b) = await asyncio.gather(round_events(a), round_events(b))
                assert public_a == public_b
                assert {reply_a["correct"], reply_b["correct"]} == {True, False}
                assert (reply_a if reply_b["correct"] else reply_b)["ignored"]
                second = public_a[1]["payload"]
            assert second["round"] == 2
            assert sorted(score["score"] for score in second["scores"]) == [0, 1]

            # Lose both servers, including the one that initiated the timer.
            host_proc.kill()
            guest_proc.kill()
            await asyncio.gather(host_proc.wait(), guest_proc.wait())

    async with worker(env) as (replacement, _):
        async with ws(replacement, game_id, host_session) as reconnected:
            state = await receive(reconnected, "lobby_state")
            assert state["you"]["is_host"]
            assert state["question"]["question_id"] == second["question_id"]
            assert state["scores"] == second["scores"]
            assert state["ends_at"] == first["ends_at"]
            if mode == "timer":
                async with ws(replacement, game_id, guest.cookies["session_id"]) as late:
                    snapshot = await receive(late, "lobby_state")
                    assert snapshot["question"]["question_id"] == first["question_id"]
                    await late.send(answer)
                    caught_up = await receive(late, "question")
                    assert caught_up["question_id"] == second["question_id"]
                    assert [p["score"] for p in caught_up["scores"]] == [1, 1]


@pytest.mark.skipif(
    os.name != "posix" or not os.getenv("TEST_REDIS_URL"),
    reason="requires Unix socket inheritance and a dedicated TEST_REDIS_URL",
)
@pytest.mark.parametrize("mode", ["target_score", "timer"])
def test_two_workers_share_answers_and_recover_after_restart(mode):
    asyncio.run(race_and_restart(mode))
