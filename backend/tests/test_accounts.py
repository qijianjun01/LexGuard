"""Regression coverage for email accounts and device sessions."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from conftest import sample


def call(api, token, method, path, **kwargs):
    return getattr(api, method)(path, headers={"Authorization": "Bearer " + token}, **kwargs)


def code_for(api, email, purpose="register"):
    result = api.post("/auth/code", json={"email": email, "purpose": purpose})
    assert result.status_code == 200, result.text
    return result.json()["dev_code"]


def create(api, email, password="myTestPass12!", device="Test device"):
    response = api.post(
        "/auth/register",
        json={
            "email": email,
            "password": password,
            "nickname": email.split("@")[0],
            "code": code_for(api, email),
            "device": device,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_register_normalizes_email_returns_only_public_user_and_consumes_code(api, db):
    email = "Case.User@example.test"
    code = code_for(api, email)
    response = api.post(
        "/auth/register",
        json={"email": email, "password": "myTestPass12!", "nickname": "Case", "code": code},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["user"]["email"] == email.lower()
    assert payload["expires_in"] == 900
    assert {"access_token", "refresh_token", "user"} <= payload.keys()
    assert "password" not in payload["user"] and "password_hash" not in payload["user"]
    assert (
        api.post(
            "/auth/register",
            json={"email": email, "password": "myTestPass12!", "nickname": "Case", "code": code},
        ).status_code
        == 400
    )
    with db.connect() as conn:
        stored = conn.execute(
            "SELECT password_hash FROM users WHERE email=%s", (email.lower(),)
        ).fetchone()
        assert stored and stored["password_hash"].startswith("$argon2id$")


def test_registration_rejects_bad_code_inputs_duplicate_and_weak_password(api, db):
    email = "bad-code@example.test"
    code = code_for(api, email)
    wrong = "000000" if code != "000000" else "000001"
    payload = {"email": email, "password": "myTestPass12!", "nickname": "Bad", "code": wrong}
    bad = api.post("/auth/register", json=payload)
    assert bad.status_code == 400
    payload["code"] = code
    payload["password"] = "short"
    assert api.post("/auth/register", json=payload).status_code == 422
    payload["password"] = "myTestPass12!"
    assert api.post("/auth/register", json=payload).status_code == 201
    # Reissue a valid code after registration to exercise the unique-email path.
    import lexguard.accounts as accounts

    replacement = "123456"
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO verification_codes(email,purpose,code_hash,expires_at) VALUES (%s,'register',%s,now()+interval '10 minutes')",
            (email, accounts._key(db, email, "register", replacement)),
        )
    assert (
        api.post(
            "/auth/register",
            json={"email": email, "password": "myTestPass12!", "nickname": "Again", "code": replacement},
        ).status_code
        == 409
    )
    assert (
        api.post("/auth/code", json={"email": "x@localhost", "purpose": "register"}).status_code == 422
    )


def test_expired_code_and_five_failed_attempts_are_rejected(api, db):
    expired_email = "expired@example.test"
    expired = code_for(api, expired_email)
    with db.connect() as conn:
        conn.execute(
            "UPDATE verification_codes SET expires_at=now()-interval '1 second' WHERE email=%s",
            (expired_email,),
        )
    response = api.post(
        "/auth/register",
        json={
            "email": expired_email,
            "password": "myTestPass12!",
            "nickname": "Expired",
            "code": expired,
        },
    )
    assert response.status_code == 400

    email = "attempts@example.test"
    good = code_for(api, email)
    for _ in range(5):
        response = api.post(
            "/auth/register",
            json={
                "email": email,
                "password": "myTestPass12!",
                "nickname": "Try",
                "code": "999999" if good != "999999" else "888888",
            },
        )
        assert response.status_code == 400
    response = api.post(
        "/auth/register",
        json={"email": email, "password": "myTestPass12!", "nickname": "Try", "code": good},
    )
    assert response.status_code == 400


def test_login_profile_devices_logout_and_remote_revocation(api):
    user = create(api, "devices@example.test", device="Phone one")
    assert (
        api.post(
            "/auth/login", json={"email": "devices@example.test", "password": "wrong-password1"}
        ).status_code
        == 401
    )
    second = api.post(
        "/auth/login",
        json={"email": "devices@example.test", "password": "myTestPass12!", "device": "Tablet"},
    ).json()
    assert second["user"]["id"] == user["user"]["id"]
    devices = call(api, user["access_token"], "get", "/auth/sessions").json()["sessions"]
    assert len(devices) == 2
    current = next(item for item in devices if item["current"])
    other = next(item for item in devices if not item["current"])
    assert (
        call(api, user["access_token"], "delete", f"/auth/sessions/{current['id']}").status_code == 409
    )
    assert call(api, user["access_token"], "delete", f"/auth/sessions/{other['id']}").status_code == 204
    assert call(api, second["access_token"], "get", "/auth/me").status_code == 401
    profile = call(
        api, user["access_token"], "post", "/auth/profile", json={"nickname": "新昵称", "avatar": "leaf"}
    )
    assert profile.status_code == 200 and profile.json()["nickname"] == "新昵称"
    assert call(api, user["access_token"], "post", "/auth/logout", json={}).status_code == 200
    assert call(api, user["access_token"], "get", "/auth/me").status_code == 401


def test_refresh_rotates_single_use_tokens_and_parallel_replay_has_one_winner(api):
    user = create(api, "refresh@example.test")
    barrier = Barrier(2)

    def refresh_once():
        barrier.wait(timeout=10)
        return api.post("/auth/refresh", json={"refresh_token": user["refresh_token"]})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: refresh_once(), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 401]
    success = next(response.json() for response in responses if response.status_code == 200)
    assert success["refresh_token"] != user["refresh_token"]
    assert api.post("/auth/refresh", json={"refresh_token": user["refresh_token"]}).status_code == 401
    assert api.post("/auth/refresh", json={"refresh_token": success["refresh_token"]}).status_code == 200


def test_password_change_and_reset_revoke_all_sessions(api):
    user = create(api, "passwords@example.test")
    other = api.post(
        "/auth/login",
        json={"email": "passwords@example.test", "password": "myTestPass12!", "device": "Other"},
    ).json()
    changed = call(
        api,
        user["access_token"],
        "post",
        "/auth/password",
        json={"password": "bad-password1", "new_password": "anotherPass34!"},
    )
    assert changed.status_code == 400
    changed = call(
        api,
        user["access_token"],
        "post",
        "/auth/password",
        json={"password": "myTestPass12!", "new_password": "anotherPass34!"},
    )
    assert changed.status_code == 200
    assert call(api, user["access_token"], "get", "/auth/me").status_code == 401
    assert call(api, other["access_token"], "get", "/auth/me").status_code == 401
    assert (
        api.post(
            "/auth/login", json={"email": "passwords@example.test", "password": "myTestPass12!"}
        ).status_code
        == 401
    )

    reset_email = "reset@example.test"
    reset_user = create(api, reset_email)
    reset_other = api.post(
        "/auth/login", json={"email": reset_email, "password": "myTestPass12!", "device": "Other"}
    ).json()
    code = code_for(api, reset_email, "reset")
    assert (
        api.post(
            "/auth/reset", json={"email": reset_email, "code": code, "new_password": "resetPass45!"}
        ).status_code
        == 200
    )
    assert call(api, reset_user["access_token"], "get", "/auth/me").status_code == 401
    assert call(api, reset_other["access_token"], "get", "/auth/me").status_code == 401
    assert (
        api.post("/auth/login", json={"email": reset_email, "password": "resetPass45!"}).status_code
        == 200
    )


def test_sessions_and_contract_authorization_are_isolated_by_user(api):
    first = create(api, "isolated-one@example.test")
    second = create(api, "isolated-two@example.test")
    uploaded = call(
        api,
        first["access_token"],
        "post",
        "/tasks",
        params={"mode": "rules"},
        files={"file": ("private.docx", sample())},
    )
    assert uploaded.status_code == 202, uploaded.text
    task_id = uploaded.json()["id"]
    assert call(api, first["access_token"], "get", f"/tasks/{task_id}").status_code == 200
    assert call(api, second["access_token"], "get", f"/tasks/{task_id}").status_code == 404
    assert call(api, second["access_token"], "get", "/tasks").status_code == 200
    assert call(api, second["access_token"], "get", "/auth/me").json()["id"] == second["user"]["id"]
    assert call(api, first["access_token"], "get", "/auth/me").json()["id"] != second["user"]["id"]


def test_registration_endpoint_rate_limits_repeated_attempts(api):
    email = "ratelimit@example.test"
    code = code_for(api, email)
    for _ in range(10):
        response = api.post(
            "/auth/register",
            json={
                "email": email,
                "password": "myTestPass12!",
                "nickname": "Limit",
                "code": "000000" if code != "000000" else "999999",
            },
        )
        assert response.status_code == 400
    response = api.post(
        "/auth/register",
        json={
            "email": email,
            "password": "myTestPass12!",
            "nickname": "Limit",
            "code": "000000" if code != "000000" else "999999",
        },
    )
    assert response.status_code == 429


def test_delete_account_rechecks_identity_revokes_sessions_and_keeps_anonymous_owner(db, api):
    user = create(api, "delete-me@example.test")
    second = api.post(
        "/auth/login",
        json={"email": "delete-me@example.test", "password": "myTestPass12!", "device": "Other"},
    ).json()
    invalid = call(
        api,
        user["access_token"],
        "post",
        "/auth/delete",
        json={"password": "wrong-password1", "confirm": "注销账号"},
    )
    assert invalid.status_code == 400
    deleted = call(
        api,
        user["access_token"],
        "post",
        "/auth/delete",
        json={"password": "myTestPass12!", "confirm": "注销账号"},
    )
    assert deleted.status_code == 200
    assert call(api, user["access_token"], "get", "/auth/me").status_code == 401
    assert call(api, second["access_token"], "get", "/auth/me").status_code == 401
    with db.connect() as conn:
        row = conn.execute(
            "SELECT id,email,deleted_at FROM users WHERE id=%s", (user["user"]["id"],)
        ).fetchone()
        assert row and row["email"] is None and row["deleted_at"] is not None
        assert not conn.execute("SELECT 1 FROM user_sessions WHERE user_id=%s", (row["id"],)).fetchone()


def test_production_disables_dev_codes_test_emails_and_legacy_tokens(api, db):
    db.production = True
    db.dev_codes = False
    assert (
        api.post("/auth/code", json={"email": "prod@example.test", "purpose": "register"}).status_code
        == 503
    )
    assert api.get("/auth/me", headers={"Authorization": "Bearer " + "a" * 40}).status_code == 401
    assert (
        api.post(
            "/auth/login", json={"email": "prod@example.test", "password": "myTestPass12!"}
        ).status_code
        == 401
    )


def test_smtp_failure_removes_verification_record_and_never_returns_code(api, db, monkeypatch):
    import lexguard.accounts as accounts

    monkeypatch.setenv("LEXGUARD_SMTP_HOST", "smtp.example.invalid")
    monkeypatch.setenv("LEXGUARD_SMTP_FROM", "sender@example.invalid")
    monkeypatch.setenv("LEXGUARD_SMTP_USER", "test-user")
    monkeypatch.setenv("LEXGUARD_SMTP_PASSWORD", "test-only")
    monkeypatch.setattr(accounts, "_send_mail", lambda *args: (_ for _ in ()).throw(OSError("offline")))
    response = api.post("/auth/code", json={"email": "mail@example.com", "purpose": "register"})
    assert response.status_code == 503
    assert "dev_code" not in response.json()
    with db.connect() as conn:
        assert not conn.execute(
            "SELECT 1 FROM verification_codes WHERE email='mail@example.com'"
        ).fetchone()


def test_production_smtp_code_delivered_only_to_verified_recipient(api, db, monkeypatch):
    import re
    from unittest.mock import MagicMock

    from lexguard import accounts

    db.production = True
    email = "owner@example.org"
    for key, value in {
        "HOST": "smtp.invalid",
        "USER": "test",
        "PASSWORD": "fixture",
        "PORT": "465",
        "FROM": "sender@example.org",
    }.items():
        monkeypatch.setenv("LEXGUARD_SMTP_" + key, value)
    smtp = MagicMock()
    monkeypatch.setattr(accounts.smtplib, "SMTP_SSL", smtp)
    mail = smtp.return_value.__enter__.return_value
    result = api.post("/auth/code", json={"email": email, "purpose": "register"})
    assert result.json() == {"sent": True}
    message = mail.send_message.call_args.args[0]
    assert message["To"] == email and smtp.call_args.kwargs["context"].check_hostname
    code = re.search(r"[0-9]{6}", message.get_content()).group()
    register = api.post(
        "/auth/register",
        json={
            "email": email,
            "code": code,
            "password": "valid-test-password",
            "nickname": "测试",
        },
    )
    assert register.status_code == 201
    assert call(api, register.json()["access_token"], "get", "/auth/me").json()["email"] == email


def test_device_last_activity_tracks_reads_and_expired_session_is_rejected(api, db, account):
    user = account("active@example.test")
    with db.connect() as conn:
        conn.execute("UPDATE user_sessions SET last_seen_at=now()-interval '1 day'")
        assert call(api, user["access_token"], "get", "/tasks").status_code == 200
        assert conn.execute(
            "SELECT 1 FROM user_sessions WHERE last_seen_at>now()-interval '1 minute'"
        ).fetchone()
        conn.execute("UPDATE user_sessions SET expires_at=now()")
        assert call(api, user["access_token"], "get", "/auth/me").status_code == 401
        assert (
            api.post("/auth/refresh", json={"refresh_token": user["refresh_token"]}).status_code == 401
        )
