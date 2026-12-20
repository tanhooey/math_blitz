import asyncio
import os
import time
from uuid import uuid4

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from tests.conftest import create_lobby, lobby_websocket, receive_until, start_session, win_questions
from util import accounts, Lobby, Session
from util.lobby import FINISH_TIME_UP


@pytest.fixture
def account_client():
    app = FastAPI()
    app.include_router(accounts.router)
    with TestClient(app, base_url="https://testserver") as client:
        yield client


@pytest.fixture
def database(monkeypatch):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to exercise PostgreSQL")
    schema = f"test_{uuid4().hex}"
    with psycopg.connect(url, autocommit=True) as db:
        db.execute(f"CREATE SCHEMA {schema}")
        try:
            monkeypatch.setenv("DATABASE_URL", make_conninfo(url, options=f"-csearch_path={schema}"))
            asyncio.run(accounts.initialize())
            yield
        finally:
            db.execute(f"DROP SCHEMA {schema} CASCADE")


def test_guest_mode(account_client, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert account_client.get("/api/account").json()["data"]["enabled"] is False
    assert account_client.post("/api/account/logout").status_code == 503


def test_freeze_results_includes_guest_ranks_without_storing_guests(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "unused")
    sessions = {sid: Session(sid) for sid in ["guest", "a", "b"]}
    sessions["a"].account_id = 1
    sessions["b"].account_id = 2
    lobby = Lobby("ABCD", win_mode="timer")
    for sid in sessions:
        lobby.add_player(sid)
    lobby.begin_match()
    assert accounts.result(lobby, sessions) is None
    lobby.record_correct_win("guest")
    lobby.finish_match(FINISH_TIME_UP)
    payload = accounts.result(lobby, sessions)
    lobby.reset_match()
    assert [(p["account_id"], p["rank"]) for p in payload["players"]] == [(1, 2), (2, 2)]


def test_accounts_and_retried_history(database, account_client):
    client = account_client
    credentials = {"username": "Player_1", "password": "a test passphrase"}
    assert client.post("/api/account/register", json=credentials).status_code == 403
    client.headers["X-MathBlitz"] = "1"
    response = client.post("/api/account/register", json=credentials)
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"] and "Secure" in response.headers["set-cookie"]
    old_token = client.cookies[accounts.COOKIE]
    credentials["username"] = "player_1"
    assert client.post("/api/account/register", json=credentials).status_code == 409
    assert client.post("/api/account/logout").status_code == 200
    client.cookies.set(accounts.COOKIE, old_token)
    assert client.get("/api/account").json()["data"]["username"] is None
    client.cookies.clear()
    wrong = {**credentials, "password": "different passphrase"}
    assert client.post("/api/account/login", json=wrong).status_code == 401
    assert client.post("/api/account/login", json=credentials).status_code == 200
    assert client.cookies[accounts.COOKIE] != old_token
    session = Session("example")
    session.account_id = 1
    lobby = Lobby("ABCD", win_mode="timer")
    lobby.add_player("example")
    lobby.begin_match()
    lobby.record_correct_win("example")
    lobby.finish_match(FINISH_TIME_UP)
    result = accounts.result(lobby, {"example": session})

    async def write_twice():
        await asyncio.gather(accounts.record_result(result), accounts.record_result(result))

    asyncio.run(write_twice())
    profile = client.get("/api/account").json()["data"]
    assert profile["username"] == "Player_1"
    assert profile["stats"] == dict(matches=1, wins=1, best_score=1, attempts=1, correct=1, fastest_ms=0)
    assert profile["history"][0]["match_id"] == lobby.match_id
    assert profile["rankings"] == [dict(username="Player_1", matches=1, wins=1, rank=1)]


@pytest.fixture
def game_backend(database, monkeypatch):
    if url := os.getenv("TEST_REDIS_URL"):
        monkeypatch.setenv("REDIS_URL", url)
        monkeypatch.setenv("REDIS_PREFIX", f"account_test:{uuid4().hex}")


def test_match_credits_identity_at_entry(game_backend, client):
    headers = {"X-MathBlitz": "1"}
    credentials = {"username": "Daria", "password": "a test passphrase"}
    assert client.post("/api/account/register", headers=headers, json=credentials).is_success
    game_id = create_lobby(client)
    # Simulate two browsers on the same app lifespan and Redis event loop.
    host_cookies = client.cookies
    client.cookies = {}
    start_session(client)
    assert client.post("/api/account/login", headers=headers, json=credentials).is_success
    response = client.post("/api/join_game", json={"player_name": "Other", "game_id": game_id})
    assert response.status_code == 409
    second_cookies = client.cookies
    client.cookies = {}
    client.cookies.update(host_cookies)

    with lobby_websocket(client, game_id) as ws:
        ws.send_json({"type": "start_match", "payload": {}})
        first = receive_until(ws, "question")["payload"]
        other = {**credentials, "username": "Other"}
        assert client.post("/api/account/register", headers=headers, json=other).is_success
        win_questions(ws, first, 15)
        receive_until(ws, "match_finished")
    assert client.get("/api/account").json()["data"]["history"] == []
    client.cookies.clear()
    client.cookies.update(second_cookies)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        profile = client.get("/api/account").json()["data"]
        if profile["stats"]["matches"]:
            break
        time.sleep(0.1)
    assert profile["stats"]["wins"] == 1
    assert profile["history"][0]["score"] == 15
