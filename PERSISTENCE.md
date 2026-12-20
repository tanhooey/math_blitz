# Shared game state and accounts

The Docker image runs in guest mode with one worker and in-memory state by default. The Render blueprint does not provision any databases. Set secrets only on the backend. Never put credentials into Vite variables.

| Backend setting | Effect |
| --- | --- |
| `REDIS_URL` | Enables shared games. Use a private, persistent Redis instance with Pub/Sub, Lua scripting and a no-eviction policy. Use TLS for remote connections. |
| `REDIS_PREFIX` | Defaults to `math_blitz`. Use a distinct prefix for each environment, including staging. Redis Pub/Sub crosses logical database boundaries. |
| `DATABASE_URL` | PostgreSQL connection string. Enables account registration, login, history and rankings. Use a dedicated database or schema. Startup creates missing tables and indexes from `backend/util/accounts.sql` under a transaction lock. |
| `WEB_CONCURRENCY` | Worker count for `python main.py`. Defaults to 1. Without Redis the launcher always uses 1. |
| `LOBBY_RECONNECT_GRACE_SECONDS` | Defaults to 90 with Redis and 8 in memory. With Redis, newly joined players also have this long to open their first socket. |

## Rollout

1. Test with separate staging resources and the built SPA served over same-origin HTTPS. Set the same Redis URL, prefix, PostgreSQL URL and game settings across replicas. Keep clocks synchronized. Restrict network access to trusted proxies and backend services.
2. Start with one worker. Switching from memory to Redis starts with empty lobbies, so wait for active games to finish. Verify registration, guest play, and a completed game appearing in history.
3. Add a second worker or web instance. Play across both, restart a worker mid-game and reconnect before the grace period expires. No sticky sessions are required. The health endpoint checks the web process only. Monitor database availability, Redis memory, history delivery errors and transaction retries separately.
4. To roll back, drain games and let pending results reach PostgreSQL first. Restore the earlier image and single-worker settings. Keep the databases intact. A build without shared storage cannot resume Redis games.

## Consistency and limits

Each command loads a versioned JSON snapshot. A Redis script checks its version, writes the new snapshot and publishes ordered messages. Losing writers retry from current state. This prevents duplicate scoring and competing countdowns. A subscription interruption closes affected sockets for a fresh snapshot. Socket leases expire after 15 seconds. Match deadlines continue during downtime. A countdown starts the match timer when the first question is issued.

Sessions expire after an hour of inactivity. The game cookie lasts an hour from the last session start. Recovery requires a valid cookie and surviving Redis data. Redis persistence and backups determine recovery after loss of the Redis server itself.

All lobbies share a snapshot. Even unrelated writes can conflict, and each worker polls deadlines every 100 ms. This supports multiple workers for modest traffic. Load test before increasing traffic significantly. Partition state by lobby if contention or transfer size becomes limiting.

Accounts use an independent secure, HTTP-only, same-site cookie lasting 30 days. The account at lobby entry receives results. Guest scores count for placement but are omitted from permanent history. The top 50 ranks use total wins, including solo wins and shared first place. Profiles include the latest 20 matches. History delivery is asynchronous. The pending queue is part of the Redis commit and prevents snapshot expiry until acknowledged. PostgreSQL deduplicates by match and account. With PostgreSQL alone, pending results are lost on process restart.

## Verification

Use Python 3.12+, Node 24 and disposable test databases. The PostgreSQL test role needs permission to create temporary schemas. The multi-process test uses Unix socket inheritance. Tests requiring missing services skip automatically.

```sh
python -m pip install -r requirements.txt pytest 'fakeredis[lua]'
# Export TEST_DATABASE_URL and TEST_REDIS_URL in this shell for integration coverage.
(cd backend && python -m pytest -q)
(cd math_blitz && npm ci && npm run lint && npm test && npm run build)
```
