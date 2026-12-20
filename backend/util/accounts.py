"""Optional PostgreSQL accounts and match history. Guests need no database."""
import hashlib
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path

import anyio
import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, SecretStr

from .lobby import Lobby, MATCH_FINISHED
from .session import Session

COOKIE = "__Host-mathblitz"
PASSWORDS = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
HASH_LIMIT = anyio.CapacityLimiter(2)


class Credentials(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9_]{3,24}$")
    password: SecretStr = Field(min_length=12, max_length=128)


def enabled() -> bool:
    return bool(os.getenv("DATABASE_URL"))


async def connect():
    return await psycopg.AsyncConnection.connect(
        os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=5,
    )


async def initialize() -> None:
    if enabled():
        async with await connect() as db:
            # Serialize schema creation across workers on first deploy.
            await db.execute("SELECT pg_advisory_xact_lock(672135412)")
            await db.execute(Path(__file__).with_suffix(".sql").read_text())


def token_hash(request: Request) -> bytes:
    return hashlib.sha256(request.cookies.get(COOKIE, "").encode()).digest()


async def lookup(db, request: Request):
    query = """
        SELECT a.id, a.username FROM account_sessions s
        JOIN accounts a ON a.id = s.account_id
        WHERE token_hash = %s AND expires_at > now()
    """
    return await (await db.execute(query, (token_hash(request),))).fetchone()


async def account_id(request: Request) -> int | None:
    """Bind the authenticated identity at lobby entry, never from a submitted name."""
    if enabled() and request.cookies.get(COOKIE):
        async with await connect() as db:
            account = await lookup(db, request)
            if account:
                return account["id"]
    return None


async def protect(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if request.method == "POST":
        if not enabled():
            raise HTTPException(503, "Accounts are unavailable.")
        if request.headers.get("x-mathblitz") != "1":
            raise HTTPException(403, "Missing account request header.")


router = APIRouter(prefix="/api/account", dependencies=[Depends(protect)])


async def throttle(request: Request, username: str) -> None:
    """Persist attempt counts independently from failed credential transactions."""
    client = request.client.host if request.client else "unknown"
    async with await connect() as db:
        await db.execute("DELETE FROM auth_limits WHERE expires_at <= now()")
        for label, limit in [(f"ip:{client}", 60), (f"user:{username.lower()}", 10)]:
            cursor = await db.execute("""
                INSERT INTO auth_limits VALUES (%s, 1, now() + interval '5 minutes')
                ON CONFLICT (bucket) DO UPDATE SET attempts = auth_limits.attempts + 1
                RETURNING attempts
            """, (hashlib.sha256(label.encode()).digest(),))
            if (await cursor.fetchone())["attempts"] > limit:
                raise HTTPException(429, "Please try again in five minutes.")


async def issue_cookie(db, request: Request, response: Response, user_id: int):
    token = secrets.token_urlsafe(32)
    await db.execute(
        "DELETE FROM account_sessions WHERE token_hash = %s OR expires_at <= now()",
        (token_hash(request),),
    )
    await db.execute(
        "INSERT INTO account_sessions (token_hash, account_id) VALUES (%s, %s)",
        (hashlib.sha256(token.encode()).digest(), user_id),
    )
    response.set_cookie(COOKIE, token, max_age=30 * 86400, secure=True, httponly=True, samesite="lax")


def success(data=None):
    return {"status": "success", "data": data, "error": None}


@router.post("/register")
async def register(body: Credentials, request: Request, response: Response):
    await throttle(request, body.username)
    encoded = await anyio.to_thread.run_sync(
        PASSWORDS.hash, body.password.get_secret_value(), limiter=HASH_LIMIT,
    )
    async with await connect() as db:
        cursor = await db.execute("""
            INSERT INTO accounts (username, password_hash) VALUES (%s, %s)
            ON CONFLICT DO NOTHING RETURNING id
        """, (body.username, encoded))
        user = await cursor.fetchone()
        if not user:
            raise HTTPException(409, "That username is taken.")
        await issue_cookie(db, request, response, user["id"])
    return success()


@router.post("/login")
async def login(body: Credentials, request: Request, response: Response):
    await throttle(request, body.username)
    async with await connect() as db:
        cursor = await db.execute(
            "SELECT id, password_hash FROM accounts WHERE lower(username) = lower(%s)",
            (body.username,),
        )
        user = await cursor.fetchone()
    password = body.password.get_secret_value()
    if user:
        try:
            await anyio.to_thread.run_sync(
                PASSWORDS.verify, user["password_hash"], password, limiter=HASH_LIMIT,
            )
        except VerifyMismatchError:
            user = None
    else:
        await anyio.to_thread.run_sync(PASSWORDS.hash, password, limiter=HASH_LIMIT)
    if not user:
        raise HTTPException(401, "Invalid username or password.")
    async with await connect() as db:
        await issue_cookie(db, request, response, user["id"])
    return success()


@router.post("/logout")
async def logout(request: Request, response: Response):
    async with await connect() as db:
        await db.execute("DELETE FROM account_sessions WHERE token_hash = %s", (token_hash(request),))
    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax")
    return success()


@router.get("")
async def profile(request: Request):
    data = dict(enabled=enabled(), username=None, stats=None, history=[], rankings=[])
    if not enabled():
        return success(data)
    async with await connect() as db:
        cursor = await db.execute("""
            WITH totals AS (
                SELECT account_id, count(*) AS matches, count(*) FILTER (WHERE rank = 1) AS wins
                FROM match_results GROUP BY account_id
            )
            SELECT username, matches, wins, rank() OVER (ORDER BY wins DESC) AS rank
            FROM totals JOIN accounts ON accounts.id = totals.account_id
            ORDER BY wins DESC, lower(username) LIMIT 50
        """)
        data["rankings"] = await cursor.fetchall()
        user = await lookup(db, request)
        if user:
            data["username"] = user["username"]
            cursor = await db.execute("""
                SELECT count(*) AS matches, count(*) FILTER (WHERE rank = 1) AS wins,
                       max(score) AS best_score, min(fastest_ms) AS fastest_ms,
                       coalesce(sum(attempts), 0) AS attempts, coalesce(sum(correct), 0) AS correct
                FROM match_results WHERE account_id = %s
            """, (user["id"],))
            data["stats"] = await cursor.fetchone()
            cursor = await db.execute("""
                SELECT match_id, played_at, score, rank, difficulty, win_mode
                FROM match_results WHERE account_id = %s ORDER BY played_at DESC LIMIT 20
            """, (user["id"],))
            data["history"] = await cursor.fetchall()
    return success(data)


def result(lobby: Lobby, sessions: dict[str, Session]) -> dict | None:
    """Freeze a JSON-safe result at the finish transition, before anyone leaves."""
    if not enabled() or lobby.status != MATCH_FINISHED or not lobby.match_id:
        return None
    players = []
    for sid in lobby.players:
        user_id = sessions[sid].account_id
        if user_id is None:
            continue
        stats = lobby.stats[sid]
        score = lobby.scores[sid]
        players.append(dict(
            account_id=user_id, score=score,
            rank=1 + sum(other > score for other in lobby.scores.values()),
            attempts=stats.attempts, correct=stats.correct_answers,
            fastest_ms=stats.fastest_correct_ms,
        ))
    if not players:
        return None
    return dict(
        match_id=lobby.match_id, played_at=datetime.now(timezone.utc).isoformat(),
        difficulty=lobby.difficulty, win_mode=lobby.win_mode, players=players,
    )


async def record_result(payload: dict) -> None:
    """One transaction per match, safe for concurrent delivery and retries."""
    async with await connect() as db:
        async with db.cursor() as cursor:
            await cursor.executemany("""
                INSERT INTO match_results (
                    match_id, played_at, difficulty, win_mode, account_id,
                    score, rank, attempts, correct, fastest_ms
                ) VALUES (
                    %(match_id)s, %(played_at)s, %(difficulty)s, %(win_mode)s, %(account_id)s,
                    %(score)s, %(rank)s, %(attempts)s, %(correct)s, %(fastest_ms)s
                ) ON CONFLICT (match_id, account_id) DO NOTHING
            """, [{**payload, **player} for player in payload["players"]])
