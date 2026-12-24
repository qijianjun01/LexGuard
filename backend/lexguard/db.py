"""PostgreSQL persistence. Every payload is bound to its task and purpose."""

import hmac
import json
import os
import time
from pathlib import Path

import psycopg
from cryptography.fernet import Fernet, InvalidToken
from dotenv import load_dotenv
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row


class Database:
    def __init__(self):
        load_dotenv(Path(__file__).resolve().parents[2] / ".env", interpolate=False)
        self.url = os.environ["LEXGUARD_DATABASE_URL"]
        self.cipher = Fernet(os.environ["LEXGUARD_KEY"].encode())
        self.auth_key = hmac.digest(
            os.environ["LEXGUARD_KEY"].encode(), b"LexGuard account codes v1", "sha256"
        )
        environment = os.getenv("LEXGUARD_ENV", "development")
        if environment not in ("development", "production"):
            raise ValueError("LEXGUARD_ENV 必须为 development 或 production")
        self.production = environment == "production"
        self.dev_codes = not self.production and os.getenv("LEXGUARD_DEV_CODES") == "1"
        self.tokens = {}
        tokens = "" if self.production else os.getenv("LEXGUARD_TOKENS", "")
        for pair in tokens.split(",") if tokens else ():
            name, token = pair.strip().split(":", 1)
            if not name or len(token) < 32 or not token.isascii() or token in self.tokens:
                raise ValueError("请配置唯一且长度不低于 32 的访问令牌")
            self.tokens[token] = name
        self.days = int(os.getenv("LEXGUARD_RETENTION_DAYS", "30"))
        if not 1 <= self.days <= 3650:
            raise ValueError("保留期应在 1 到 3650 天之间")

    def connect(self):
        return psycopg.connect(
            self.url, autocommit=True, row_factory=dict_row, prepare_threshold=None, connect_timeout=5
        )

    def migrate(self):
        with self.connect() as conn:
            # A blocking SELECT holds a transaction snapshot that can deadlock
            # the lock holder's CREATE INDEX CONCURRENTLY in PostgresSaver.
            while not conn.execute("SELECT pg_try_advisory_lock(1963315892) AS locked").fetchone()[
                "locked"
            ]:
                time.sleep(0.1)
            conn.execute("CREATE TABLE IF NOT EXISTS migrations (name text PRIMARY KEY)")
            for script in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
                with conn.transaction():
                    if not conn.execute(
                        "SELECT 1 FROM migrations WHERE name=%s", (script.name,)
                    ).fetchone():
                        conn.execute(script.read_text(encoding="utf-8"))
                        conn.execute("INSERT INTO migrations VALUES (%s)", (script.name,))
            PostgresSaver(conn).setup()

    def seal(self, task_id, field, value):
        data = (
            value
            if isinstance(value, bytes)
            else json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        )
        return self.cipher.encrypt(f"{task_id}/{field}:".encode() + data)

    def read(self, task_id, field, blob):
        data = self.cipher.decrypt(blob)
        prefix = f"{task_id}/{field}:".encode()
        if not hmac.compare_digest(data[: len(prefix)], prefix):
            raise InvalidToken
        data = data[len(prefix) :]
        return data if field in ("source", "exported") else json.loads(data)

    def unpack(self, task, field):
        return self.read(task["id"], field, task[field])


def lock_task(conn, task_id):
    # All destructive writes coordinate with the worker's session lock.
    return conn.execute(
        "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0)) AS ok", (str(task_id),)
    ).fetchone()["ok"]


def remove(conn, task_id):
    PostgresSaver(conn).delete_thread(str(task_id))
    conn.execute("DELETE FROM tasks WHERE id=%s", (task_id,))


def purge_expired(db):
    with db.connect() as conn:
        conn.execute("DELETE FROM calendar_requests WHERE expires_at<=now()")
        conn.execute("DELETE FROM user_sessions WHERE expires_at<=now()")
        conn.execute("DELETE FROM verification_codes WHERE expires_at<=now()")
        conn.execute("DELETE FROM account_limits WHERE until_at<=now()")
        conn.execute("DELETE FROM login_logs WHERE created_at<now()-interval '30 days'")
        for row in conn.execute("SELECT id FROM tasks WHERE expires_at<=now() LIMIT 100").fetchall():
            with conn.transaction():
                if lock_task(conn, row["id"]):
                    remove(conn, row["id"])
