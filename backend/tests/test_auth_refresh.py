"""Web cookie sessions alongside the legacy JSON bearer contract."""

from test_accounts import call, code_for

WEB = {"X-LexGuard-Web": "1", "Origin": "https://testserver"}
COOKIE = "lexguard_refresh"
PASSWORD = "myTestPass12!"


def web_register(api, email="web-session@example.test"):
    result = api.post(
        "/auth/register",
        headers=WEB,
        json={
            "nickname": "网页用户",
            "email": email,
            "password": PASSWORD,
            "device": "LexGuard Web",
            "code": code_for(api, email),
        },
    )
    assert result.status_code == 201
    assert "refresh_token" not in result.json()
    assert COOKIE in result.cookies
    return result


def test_web_session_rotates_and_logs_out_with_expired_access(api, db):
    first = web_register(api)
    cookie = first.headers["set-cookie"].lower()
    assert all(part in cookie for part in ("httponly", "path=/auth", "samesite=lax", "secure", "expires="))
    assert "domain=" not in cookie
    old = first.cookies[COOKIE]
    refreshed = api.post("/auth/refresh", headers=WEB, json={})
    assert refreshed.status_code == 200
    assert refreshed.cookies[COOKIE] != old
    assert "refresh_token" not in refreshed.json()
    assert refreshed.json()["session_id"] == first.json()["session_id"]
    assert call(api, first.json()["access_token"], "get", "/auth/me").status_code == 401
    token = refreshed.json()["access_token"]
    assert call(api, token, "get", "/auth/me").status_code == 200
    replay = api.post("/auth/refresh", headers=WEB | {"Cookie": f"{COOKIE}={old}"})
    assert replay.status_code == 401 and "set-cookie" not in replay.headers
    with db.connect() as conn:
        conn.execute("UPDATE user_sessions SET access_until=now()")
    assert call(api, token, "get", "/auth/me").status_code == 401
    logout = api.post("/auth/logout", headers=WEB)
    assert logout.status_code == 200 and "Max-Age=0" in logout.headers["set-cookie"]
    assert COOKIE not in api.cookies
    assert api.post("/auth/refresh", headers=WEB).status_code == 401
    assert api.post(
        "/auth/refresh", headers=WEB | {"Cookie": f"{COOKIE}={refreshed.cookies[COOKIE]}"}
    ).status_code == 401


def test_cookie_csrf_and_json_isolation(api, account):
    mobile = account("mobile@example.test")
    assert COOKIE not in api.cookies
    user = web_register(api)
    for endpoint in ("/auth/refresh", "/auth/logout"):
        for headers in ({"Origin": WEB["Origin"]}, WEB | {"Origin": "https://evil.test"}, WEB | {"Origin": "null"}):
            r = api.post(endpoint, headers=headers)
            assert r.status_code == 403 and "set-cookie" not in r.headers
    old = api.cookies[COOKIE]
    mixed = api.post("/auth/refresh", headers=WEB, json={"refresh_token": mobile["refresh_token"]})
    assert mixed.status_code == 422 and "set-cookie" not in mixed.headers
    other = api.post("/auth/refresh", json={"refresh_token": mobile["refresh_token"]})
    assert other.status_code == 200 and "refresh_token" in other.json()
    assert other.json()["user"]["id"] == mobile["user"]["id"]
    assert "set-cookie" not in other.headers and api.cookies[COOKIE] == old
    assert call(api, other.json()["access_token"], "post", "/auth/logout", json={}).is_success
    assert api.cookies[COOKIE] == old
    assert api.post("/auth/refresh", headers=WEB).json()["user"] == user.json()["user"]


def test_stale_tab_cannot_refresh_or_revoke_new_login(api, account):
    old = web_register(api).json()
    account("another@example.test")
    new = api.post("/auth/login", headers=WEB, json={"email": "another@example.test", "password": PASSWORD})
    assert new.status_code == 200 and "refresh_token" not in new.json()
    stale = WEB | {"X-LexGuard-Session": old["session_id"]}
    for path in ("/auth/refresh", "/auth/logout"):
        refused = api.post(path, headers=stale)
        assert refused.status_code == 401 and "set-cookie" not in refused.headers
    assert api.post("/auth/refresh", headers=WEB).json()["user"] == new.json()["user"]


def test_cookie_secure_flag_only_relaxes_in_development(api, db, monkeypatch):
    monkeypatch.setenv("LEXGUARD_COOKIE_SECURE", "0")
    assert "secure" not in web_register(api).headers["set-cookie"].lower().split("; ")[1:]
    with db.connect() as conn:
        conn.execute("UPDATE users SET email='web@example.org'")
    db.production = True
    result = api.post("/auth/refresh", headers=WEB)
    assert result.status_code == 200 and "secure" in result.headers["set-cookie"].lower().split("; ")
    with db.connect() as conn:
        conn.execute("UPDATE user_sessions SET expires_at=now()")
    assert api.post("/auth/refresh", headers=WEB).status_code == 401
