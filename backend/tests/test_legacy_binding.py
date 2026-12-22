import pytest
from conftest import sample

from lexguard import accounts
from tools.bind_legacy import bind_legacy_owner


def _verified_register(api, db, email, nickname):
    code = "481516"
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO verification_codes(email,purpose,code_hash,expires_at) "
            "VALUES (%s,'register',%s,now()+interval '10 minutes')",
            (email, accounts._key(db, email, "register", code)),
        )
    return api.post(
        "/auth/register",
        json={
            "email": email,
            "password": "myTestPass12!",
            "nickname": nickname,
            "code": code,
            "device": "Android test",
        },
    )


def _make_legacy_task(api):
    response = api.post("/tasks", params={"mode": "rules"}, files={"file": ("old.docx", sample())})
    assert response.status_code == 202, response.text
    return response.json()["id"]


def test_binding_keeps_legacy_owner_and_registered_user_can_reach_old_task(db, api):
    task_id = _make_legacy_task(api)
    email = bind_legacy_owner(db, "one", " Owner.Link@Example.org ")
    assert email == "owner.link@example.org"

    registered = _verified_register(api, db, email, "one")
    assert registered.status_code == 201, registered.text
    assert registered.json()["user"]["id"] == "one"
    assert api.get(f"/tasks/{task_id}").status_code == 401
    access = registered.json()["access_token"]
    assert api.get(f"/tasks/{task_id}", headers={"Authorization": "Bearer " + access}).status_code == 200
    with db.connect() as conn:
        assert (
            conn.execute("SELECT owner FROM tasks WHERE id=%s", (task_id,)).fetchone()["owner"] == "one"
        )
        assert not conn.execute(
            "SELECT 1 FROM legacy_bindings WHERE owner='one' OR email=%s", (email,)
        ).fetchone()


@pytest.mark.parametrize(
    ("owner", "email", "message"),
    [
        ("missing", "missing@example.org", "does not exist"),
        ("one", "dev@example.test", "development-only"),
    ],
)
def test_binding_rejects_unknown_owner_and_development_email(db, api, owner, email, message):
    with pytest.raises(ValueError, match=message):
        bind_legacy_owner(db, owner, email)


def test_configured_legacy_owner_can_be_bound_without_a_task_record(db, api):
    assert bind_legacy_owner(db, "two", "configured@example.org") == "configured@example.org"


def test_binding_rejects_registered_owner_or_email(db, api, account):
    _make_legacy_task(api)
    registered = account("taken@example.test")
    with pytest.raises(ValueError, match="already a registered user"):
        bind_legacy_owner(db, registered["user"]["id"], "new@example.org")
    email = "taken.real@example.org"
    assert _verified_register(api, db, email, "Taken real").status_code == 201
    with pytest.raises(ValueError, match="already registered"):
        bind_legacy_owner(db, "one", email)


def test_binding_rejects_repeated_owner_and_conflicting_email(db, api):
    _make_legacy_task(api)
    bind_legacy_owner(db, "one", "first@example.org")
    with pytest.raises(ValueError, match="already has a legacy binding"):
        bind_legacy_owner(db, "one", "second@example.org")

    # A distinct legacy owner lets us exercise the unique email constraint.
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO tasks(id,owner,version,mode,expires_at,source,document) "
            "SELECT gen_random_uuid(),'two',gen_random_uuid(),mode,expires_at,source,document "
            "FROM tasks WHERE owner='one' LIMIT 1"
        )
    with pytest.raises(ValueError, match="already has a legacy binding"):
        bind_legacy_owner(db, "two", "first@example.org")
