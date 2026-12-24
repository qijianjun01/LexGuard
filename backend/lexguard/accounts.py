"""Email accounts and revocable, device-scoped bearer sessions."""

import hashlib
import hmac
import os
import re
import secrets
import smtplib
import ssl
from datetime import timezone
from email.message import EmailMessage
from typing import Annotated, Literal
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPBearer
from psycopg.errors import LockNotAvailable, UniqueViolation
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .db import lock_task, remove

router = APIRouter(prefix="/auth", tags=["accounts"])
Password = Annotated[str, Field(min_length=10, max_length=128)]
Nickname = Annotated[str, Field(min_length=1, max_length=32)]
Device = Annotated[str, Field(min_length=1, max_length=80)]
Code = Annotated[str, Field(pattern=r"^[0-9]{6}$")]
Auth = HTTPBearer(auto_error=False)
REFRESH_COOKIE = "lexguard_refresh"


def normalize_email(value: str) -> str:
    value = value.strip().lower()
    if (
        not re.fullmatch(
            r"[a-z0-9_+%-]+(?:\.[a-z0-9_+%-]+)*@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",
            value,
        )
        or len(value) > 254
        or len(value.split("@")[0]) > 64
    ):
        raise HTTPException(422, "请输入有效邮箱")
    return value


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("*", mode="before")
    @classmethod
    def clean(cls, value, info):
        if isinstance(value, str):
            if re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", value):
                raise ValueError("invalid characters")
            if info.field_name == "email":
                return normalize_email(value)
            if info.field_name in ("nickname", "device"):
                return value.strip()
            if info.field_name in ("password", "new_password") and not value.strip():
                raise ValueError("empty password")
        return value


class SendCode(Input):
    email: str
    purpose: Literal["register", "reset"]


class Login(Input):
    email: str
    password: Password
    device: Device = "Android"


class Register(Login):
    nickname: Nickname
    code: Code


class Reset(Input):
    email: str
    code: Code
    new_password: Password


class Refresh(Input):
    refresh_token: str = Field(min_length=32, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class ChangePassword(Input):
    password: Password
    new_password: Password


class Profile(Input):
    nickname: Nickname
    avatar: Literal["shield", "book", "leaf", "star", "work", "home"]


class DeleteAccount(Input):
    password: Password
    confirm: Literal["注销账号"]


def password_hash(password):
    return Argon2id(
        salt=secrets.token_bytes(16), length=32, iterations=2, lanes=1, memory_cost=19456
    ).derive_phc_encoded(password.encode())


_DUMMY = password_hash(secrets.token_urlsafe(32))


def _matches(stored, password):
    try:
        Argon2id.verify_phc_encoded(password.encode(), stored or _DUMMY)
        return bool(stored)
    except (InvalidKey, ValueError):
        return False


def _digest(token):
    return hashlib.sha256(token.encode()).digest()


def _key(db, *parts):
    return hmac.digest(db.auth_key, "\0".join(parts).encode(), "sha256")


def _limit(db, key, maximum, seconds):
    # Independent commit: unsuccessful attempts also count, including concurrent requests.
    with db.connect() as conn:
        count = conn.execute(
            """INSERT INTO account_limits(bucket,counter,until_at)
            VALUES (%s,1,now()+%s*interval '1 second')
            ON CONFLICT(bucket) DO UPDATE SET
            counter=CASE WHEN account_limits.until_at<=now() THEN 1 ELSE account_limits.counter+1 END,
            until_at=CASE WHEN account_limits.until_at<=now() THEN excluded.until_at ELSE account_limits.until_at END
            RETURNING counter""",
            (key, seconds),
        ).fetchone()["counter"]
    if count > maximum:
        raise HTTPException(429, "请求过于频繁，请稍后重试")


def _throttle(request, action, identity, limit=10, seconds=900):
    db = request.app.state.db
    host = request.client.host if request.client else "unknown"
    _limit(db, _key(db, "ip", action, host), 60, 60)
    _limit(db, _key(db, "subject", action, identity), limit, seconds)


def _record(conn, db, email, action):
    conn.execute(
        "INSERT INTO login_logs(subject,action) VALUES (%s,%s)", (_key(db, "log", email), action)
    )


def _send_mail(email, purpose, code):
    message = EmailMessage()
    message["Subject"] = "契盾 LexGuard 邮箱验证码"
    message["From"] = os.environ["LEXGUARD_SMTP_FROM"]
    message["To"] = email
    operation = "注册账号" if purpose == "register" else "重置密码"
    message.set_content(
        f"您正在{operation}，验证码为 {code}，10 分钟内有效。请勿转发。如非本人操作，请忽略。"
    )
    with smtplib.SMTP_SSL(
        os.environ["LEXGUARD_SMTP_HOST"],
        int(os.getenv("LEXGUARD_SMTP_PORT", "465")),
        context=ssl.create_default_context(),
        timeout=10,
    ) as smtp:
        smtp.login(os.environ["LEXGUARD_SMTP_USER"], os.environ["LEXGUARD_SMTP_PASSWORD"])
        smtp.send_message(message)


def _simulation(request, email):
    db = request.app.state.db
    return (
        db.dev_codes
        and not db.production
        and not os.getenv("LEXGUARD_SMTP_HOST")
        and request.client
        and request.client.host in {"127.0.0.1", "::1"}
        and email.endswith(".test")
    )


@router.post("/code")
def send_code(body: SendCode, request: Request):
    db = request.app.state.db
    email, purpose = body.email, body.purpose
    simulated = _simulation(request, email)
    if not simulated and (not os.getenv("LEXGUARD_SMTP_HOST") or email.endswith(".test")):
        raise HTTPException(503, "邮件服务未配置或测试地址不可用")
    _throttle(request, "code", email, 6, 3600)
    _limit(db, _key(db, "cooldown", email, purpose), 1, 60)
    code = f"{secrets.randbelow(1000000):06d}"
    digest = _key(db, email, purpose, code)
    with db.connect() as conn:
        conn.execute("DELETE FROM verification_codes WHERE expires_at<=now()")
        conn.execute(
            """INSERT INTO verification_codes(email,purpose,code_hash,expires_at)
            VALUES (%s,%s,%s,now()+interval '10 minutes')
            ON CONFLICT(email,purpose) DO UPDATE SET code_hash=excluded.code_hash,issued_at=now(),
            expires_at=excluded.expires_at,attempts=0""",
            (email, purpose, digest),
        )
    if simulated:
        return {"sent": True, "dev_code": code}
    try:
        _send_mail(email, purpose, code)
    except (KeyError, ValueError, OSError, smtplib.SMTPException):
        with db.connect() as conn:
            conn.execute(
                "DELETE FROM verification_codes WHERE email=%s AND purpose=%s AND code_hash=%s",
                (email, purpose, digest),
            )
        raise HTTPException(503, "验证码发送失败，请稍后重试") from None
    return {"sent": True}


def _consume(conn, db, email, purpose, code):
    entry = conn.execute(
        """SELECT code_hash FROM verification_codes WHERE email=%s AND purpose=%s
        AND attempts<5 AND expires_at>now() FOR UPDATE""",
        (email, purpose),
    ).fetchone()
    if not entry:
        return False
    if not hmac.compare_digest(entry["code_hash"], _key(db, email, purpose, code)):
        conn.execute(
            "UPDATE verification_codes SET attempts=attempts+1 WHERE email=%s AND purpose=%s",
            (email, purpose),
        )
        return False
    conn.execute("DELETE FROM verification_codes WHERE email=%s AND purpose=%s", (email, purpose))
    return True


def _public(user):
    return {k: user[k] for k in ("id", "nickname", "email", "avatar")}


def _web_client(request: Request):
    # Cookie operations require a non-simple header. Never allow a foreign Origin.
    if request.headers.get("x-lexguard-web") != "1":
        return False
    origin = request.headers.get("origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(403, "仅允许同源会话请求")
    return True


def _cookie_options(db):
    return {
        "path": "/auth",
        "httponly": True,
        "samesite": "lax",
        "secure": db.production or os.getenv("LEXGUARD_COOKIE_SECURE", "1").lower() not in ("0", "false"),
    }


def _cookie_session(request):
    token = request.cookies.get(REFRESH_COOKIE, "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
        raise _inactive()
    return token, request.headers.get("x-lexguard-session")


def _tokens(user, session, access, refresh, db, response):
    result = {"access_token": access, "expires_in": 900, "user": _public(user)}
    if response is None:
        return result | {"refresh_token": refresh}
    response.set_cookie(
        REFRESH_COOKIE, refresh, expires=session["expires_at"].astimezone(timezone.utc),
        **_cookie_options(db),
    )
    return result | {"session_id": session["session_id"]}


def _session(conn, user, device, db, response):
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    session = conn.execute(
        """INSERT INTO user_sessions(id,user_id,device,access_hash,refresh_hash,access_until,expires_at)
        VALUES(%s,%s,%s,%s,%s,now()+interval '15 minutes',now()+interval '30 days')
        RETURNING id AS session_id,expires_at""",
        (uuid4(), user["id"], device, _digest(access), _digest(refresh)),
    ).fetchone()
    return _tokens(user, session, access, refresh, db, response)


def _inactive():
    return HTTPException(401, "会话已失效，请重新登录")


def _read_session(db, token):
    if not token or not token.isascii() or len(token) > 128:
        return None
    with db.connect() as conn:
        return conn.execute(
            """WITH active AS (
            SELECT s.id,s.user_id,s.last_seen_at FROM user_sessions s JOIN users u ON s.user_id=u.id
            WHERE s.access_hash=%s AND s.access_until>now() AND s.expires_at>now()
            AND u.deleted_at IS NULL AND (NOT %s OR u.email NOT LIKE '%%.test')
            ), seen AS (
            UPDATE user_sessions s SET last_seen_at=now() FROM active a
            WHERE s.id=a.id AND s.last_seen_at<now()-interval '1 minute'
            ) SELECT id,user_id FROM active""",
            (_digest(token), db.production),
        ).fetchone()


def current_user(request: Request, bearer=Depends(Auth)):
    session = _read_session(request.app.state.db, bearer.credentials if bearer else None)
    if not session:
        raise _inactive()
    request.state.session_id = session["id"]
    request.state.access_hash = _digest(bearer.credentials)
    return session["user_id"]


def legacy_user(db, token):
    if db.production or not token or not token.isascii():
        return None
    for key, owner in db.tokens.items():
        if hmac.compare_digest(key, token):
            with db.connect() as conn:
                if not conn.execute("SELECT 1 FROM users WHERE id=%s", (owner,)).fetchone():
                    return owner
    return None


def task_user(request: Request, bearer=Depends(Auth)):
    user = legacy_user(request.app.state.db, bearer.credentials if bearer else None)
    if user:
        return user
    return current_user(request, bearer)


@router.post("/register", status_code=201)
def register(body: Register, request: Request, response: Response, web=Depends(_web_client)):
    db = request.app.state.db
    _throttle(request, "register", body.email)
    with db.connect() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (body.email,))
        if _consume(conn, db, body.email, "register", body.code):
            if body.email.endswith(".test") and not _simulation(request, body.email):
                raise HTTPException(403, "仅支持调试邮箱")
            binding = conn.execute(
                "SELECT owner FROM legacy_bindings WHERE email=%s FOR UPDATE", (body.email,)
            ).fetchone()
            uid = binding["owner"] if binding else "u_" + uuid4().hex
            try:
                user = conn.execute(
                    """INSERT INTO users(id,email,nickname,password_hash) VALUES (%s,%s,%s,%s)
                    RETURNING id,email,nickname,avatar""",
                    (uid, body.email, body.nickname, password_hash(body.password)),
                ).fetchone()
            except UniqueViolation:
                raise HTTPException(409, "账号已注册，请登录") from None
            conn.execute("DELETE FROM legacy_bindings WHERE email=%s", (body.email,))
            conn.execute(
                "DELETE FROM verification_codes WHERE email=%s AND purpose='reset'", (body.email,)
            )
            _record(conn, db, body.email, "register")
            return _session(conn, user, body.device, db, response if web else None)
    raise HTTPException(400, "验证码无效或已过期")


@router.post("/login")
def login(body: Login, request: Request, response: Response, web=Depends(_web_client)):
    db = request.app.state.db
    _throttle(request, "login", body.email)
    with db.connect() as conn, conn.transaction():
        user = conn.execute(
            "SELECT * FROM users WHERE email=%s AND deleted_at IS NULL FOR UPDATE", (body.email,)
        ).fetchone()
        if _matches(user and user["password_hash"], body.password) and (
            not body.email.endswith(".test") or _simulation(request, body.email)
        ):
            _record(conn, db, body.email, "login")
            return _session(conn, user, body.device, db, response if web else None)
        _record(conn, db, body.email, "login_failed")
    raise HTTPException(401, "邮箱或密码错误")


@router.post("/refresh")
def refresh(
    request: Request, response: Response, body: Refresh | Input | None = None, web=Depends(_web_client)
):
    if isinstance(body, Refresh):
        if web:
            raise HTTPException(422, "请勿混用两种刷新凭据")
        token, session_id = body.refresh_token, None
    elif web:
        token, session_id = _cookie_session(request)
    elif REFRESH_COOKIE in request.cookies:
        raise HTTPException(403, "缺少同源会话请求头")
    else:
        raise HTTPException(422, "缺少刷新凭据")
    access, refresh_token = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    db = request.app.state.db
    with db.connect() as conn:
        row = conn.execute(
            """UPDATE user_sessions s SET access_hash=%s,refresh_hash=%s,
            access_until=now()+interval '15 minutes',last_seen_at=now()
            FROM users u WHERE s.user_id=u.id AND s.refresh_hash=%s AND s.expires_at>now()
            AND s.id::text=COALESCE(%s,s.id::text)
            AND u.deleted_at IS NULL AND (NOT %s OR u.email NOT LIKE '%%.test')
            RETURNING u.id,u.email,u.nickname,u.avatar,s.id AS session_id,s.expires_at""",
            (_digest(access), _digest(refresh_token), _digest(token), session_id, db.production),
        ).fetchone()
        if not row:
            raise _inactive()
        return _tokens(row, row, access, refresh_token, db, response if web else None)


@router.post("/reset")
def reset_password(body: Reset, request: Request):
    db = request.app.state.db
    _throttle(request, "reset", body.email)
    with db.connect() as conn, conn.transaction():
        if _consume(conn, db, body.email, "reset", body.code):
            if body.email.endswith(".test") and not _simulation(request, body.email):
                raise _inactive()
            user = conn.execute(
                """UPDATE users SET password_hash=%s WHERE email=%s AND deleted_at IS NULL RETURNING id""",
                (password_hash(body.new_password), body.email),
            ).fetchone()
            if user:
                conn.execute("DELETE FROM user_sessions WHERE user_id=%s", (user["id"],))
                _record(conn, db, body.email, "reset")
                return {"ok": True}
    raise HTTPException(400, "验证码无效或已过期")


@router.get("/me")
def me(request: Request, user=Depends(current_user)):
    with request.app.state.db.connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id=%s AND deleted_at IS NULL", (user,)).fetchone()
        if not row:
            raise _inactive()
        return _public(row)


@router.post("/profile")
def profile(body: Profile, request: Request, user=Depends(current_user)):
    with request.app.state.db.connect() as conn:
        row = conn.execute(
            """UPDATE users SET nickname=%s,avatar=%s WHERE id=%s AND deleted_at IS NULL RETURNING *""",
            (body.nickname, body.avatar, user),
        ).fetchone()
        if not row:
            raise _inactive()
        return _public(row)


@router.get("/sessions")
def sessions(request: Request, user=Depends(current_user)):
    with request.app.state.db.connect() as conn:
        data = conn.execute(
            """SELECT id,device,created_at,last_seen_at,expires_at,id=%s AS current
            FROM user_sessions WHERE user_id=%s AND expires_at>now() ORDER BY created_at DESC""",
            (request.state.session_id, user),
        ).fetchall()
        return {"sessions": data}


@router.delete("/sessions/{session_id}", status_code=204)
def revoke(session_id: UUID, request: Request, user=Depends(current_user)):
    if session_id == request.state.session_id:
        raise HTTPException(409, "请从本机退出登录")
    with request.app.state.db.connect() as conn:
        if not conn.execute(
            "DELETE FROM user_sessions WHERE id=%s AND user_id=%s", (session_id, user)
        ).rowcount:
            raise HTTPException(404, "登录设备不存在")
    return Response(status_code=204)


@router.post("/logout")
def logout(request: Request, response: Response, bearer=Depends(Auth), web=Depends(_web_client)):
    db = request.app.state.db
    if web:
        token, session_id = _cookie_session(request)
        with db.connect() as conn:
            if not conn.execute(
                """DELETE FROM user_sessions WHERE refresh_hash=%s
                AND id::text=COALESCE(%s,id::text) AND expires_at>now()""",
                (_digest(token), session_id),
            ).rowcount:
                raise _inactive()
        response.delete_cookie(REFRESH_COOKIE, **_cookie_options(db))
        return {"ok": True}
    if REFRESH_COOKIE in request.cookies and (not bearer or "origin" in request.headers):
        raise HTTPException(403, "缺少同源会话请求头")
    user = current_user(request, bearer)
    with db.connect() as conn:
        conn.execute(
            "DELETE FROM user_sessions WHERE id=%s AND user_id=%s", (request.state.session_id, user)
        )
    return {"ok": True}


def _reauth(conn, user, password):
    row = conn.execute(
        "SELECT * FROM users WHERE id=%s AND deleted_at IS NULL FOR UPDATE", (user,)
    ).fetchone()
    if not row or not _matches(row["password_hash"], password):
        raise HTTPException(400, "当前密码错误")
    return row


@router.post("/password")
def change_password(body: ChangePassword, request: Request, user=Depends(current_user)):
    db = request.app.state.db
    _throttle(request, "security", user)
    with db.connect() as conn, conn.transaction():
        row = _reauth(conn, user, body.password)
        if body.new_password == body.password:
            raise HTTPException(400, "请设置与当前密码不同的新密码")
        conn.execute(
            "UPDATE users SET password_hash=%s WHERE id=%s", (password_hash(body.new_password), user)
        )
        conn.execute("DELETE FROM user_sessions WHERE user_id=%s", (user,))
        conn.execute("DELETE FROM verification_codes WHERE email=%s", (row["email"],))
        _record(conn, db, row["email"], "password_changed")
    return {"ok": True}


@router.post("/delete")
def delete_account(body: DeleteAccount, request: Request, user=Depends(current_user)):
    from . import teams

    db = request.app.state.db
    _throttle(request, "security", user)
    with db.connect() as conn, conn.transaction():
        row = _reauth(conn, user, body.password)
        try:
            affected = conn.execute(
                """SELECT id,owner FROM tasks WHERE owner=%s
                OR EXISTS (SELECT 1 FROM task_members m WHERE m.task_id=tasks.id AND m.member=%s)
                OR EXISTS (SELECT 1 FROM task_assignments a WHERE a.task_id=tasks.id AND a.assignee=%s)
                ORDER BY id FOR UPDATE NOWAIT""",
                (user, user, user),
            ).fetchall()
        except LockNotAvailable:
            raise HTTPException(409, "合同正在处理，请稍后重试") from None
        for task in affected:
            if task["owner"] != user:
                continue
            if not lock_task(conn, task["id"]):
                raise HTTPException(409, "合同正在审查，请稍后重试")
            remove(conn, task["id"])
        from . import contract_library

        contract_library.cleanup_user(conn, user)
        teams.delete_account(conn, user, row["email"])
        conn.execute("DELETE FROM knowledge_favorites WHERE user_id=%s", (user,))
        conn.execute("DELETE FROM knowledge_items WHERE owner_id=%s AND team_id IS NULL", (user,))
        conn.execute("DELETE FROM calendar_entries WHERE owner=%s AND task_id IS NULL", (user,))
        conn.execute("DELETE FROM calendar_requests WHERE owner=%s", (user,))
        conn.execute(
            """UPDATE task_assignments a SET assignee=t.owner,status='open',
            updated_by=t.owner,updated_at=now()
            FROM tasks t WHERE t.id=a.task_id AND a.assignee=%s
            AND a.status<>'approved' AND t.status<>'confirmed'""",
            (user,),
        )
        conn.execute("DELETE FROM task_members WHERE member=%s", (user,))
        conn.execute("DELETE FROM user_sessions WHERE user_id=%s", (user,))
        conn.execute("DELETE FROM verification_codes WHERE email=%s", (row["email"],))
        conn.execute("DELETE FROM login_logs WHERE subject=%s", (_key(db, "log", row["email"]),))
        conn.execute(
            """UPDATE users SET email=NULL,password_hash=NULL,nickname='已注销用户',avatar='shield',
            deleted_at=now() WHERE id=%s""",
            (user,),
        )
    return {"ok": True}
