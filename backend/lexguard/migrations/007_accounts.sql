-- Keep task owner/member keys immutable. A verified mailbox is never an owner key.
CREATE TABLE users (
    id text PRIMARY KEY,
    email text UNIQUE,
    nickname text NOT NULL,
    avatar text NOT NULL DEFAULT 'shield',
    password_hash text,
    created_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz,
    CHECK ((email IS NOT NULL AND password_hash IS NOT NULL) OR deleted_at IS NOT NULL)
);
CREATE TABLE legacy_bindings (
    owner text PRIMARY KEY,
    email text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE user_sessions (
    id uuid PRIMARY KEY,
    user_id text NOT NULL REFERENCES users(id),
    device text NOT NULL,
    access_hash bytea UNIQUE NOT NULL,
    refresh_hash bytea UNIQUE NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    access_until timestamptz NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE INDEX sessions_by_user ON user_sessions(user_id, expires_at);
CREATE TABLE verification_codes (
    email text NOT NULL,
    purpose text NOT NULL CHECK (purpose IN ('register','reset')),
    code_hash bytea NOT NULL,
    attempts smallint NOT NULL DEFAULT 0,
    issued_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (email, purpose)
);
CREATE TABLE login_logs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subject bytea NOT NULL,
    action text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX login_log_time ON login_logs(created_at);
CREATE INDEX login_log_subject ON login_logs(subject,action,created_at);
CREATE TABLE account_limits (
    bucket bytea PRIMARY KEY,
    counter integer NOT NULL,
    until_at timestamptz NOT NULL
);
