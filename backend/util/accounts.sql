CREATE TABLE IF NOT EXISTS accounts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username text NOT NULL,
    password_hash text NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS accounts_username ON accounts (lower(username));

CREATE TABLE IF NOT EXISTS account_sessions (
    token_hash bytea PRIMARY KEY,
    account_id bigint NOT NULL REFERENCES accounts ON DELETE CASCADE,
    expires_at timestamptz NOT NULL DEFAULT now() + interval '30 days'
);
CREATE INDEX IF NOT EXISTS account_sessions_expiry ON account_sessions (expires_at);

CREATE TABLE IF NOT EXISTS auth_limits (
    bucket bytea PRIMARY KEY,
    attempts integer NOT NULL,
    expires_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS match_results (
    match_id text NOT NULL,
    account_id bigint NOT NULL REFERENCES accounts ON DELETE CASCADE,
    played_at timestamptz NOT NULL,
    difficulty text NOT NULL,
    win_mode text NOT NULL,
    score integer NOT NULL,
    rank integer NOT NULL CHECK (rank > 0),
    attempts integer NOT NULL,
    correct integer NOT NULL,
    fastest_ms integer,
    PRIMARY KEY (match_id, account_id)
);
CREATE INDEX IF NOT EXISTS account_history ON match_results (account_id, played_at DESC);
