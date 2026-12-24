"""Account-backed team directory, invitation, and access checks."""

from fastapi.testclient import TestClient

from lexguard.api import create_app
from lexguard.teams import share_team


def test_invalid_team_name_is_rejected_before_persistence(api, account):
    headers = {"Authorization": "Bearer " + account("group@x.test")["access_token"]}
    assert api.post("/teams", headers=headers, json={"name": "review\x00group"}).status_code == 422
    assert api.get("/teams", headers=headers).json()["teams"] == []


def client(db, user):
    return TestClient(
        create_app(db, worker=False),
        base_url="https://testserver",
        headers={"Authorization": "Bearer " + user["access_token"]},
    )


def test_owner_invites_registered_member_and_team_is_shared(db, account):
    owner = account("team-owner@example.test")
    invited = account("team-reviewer@example.test")
    with client(db, owner) as api:
        created = api.post("/teams", json={"name": "合同复核组"})
        assert created.status_code == 201
        team = created.json()["team"]
        assert team["role"] == "owner"
        assert team["members"][0]["id"] == owner["user"]["id"]

        invitation = api.post(
            f"/teams/{team['id']}/members",
            json={"email": invited["user"]["email"], "role": "reviewer"},
        )
        assert invitation.status_code == 201
        assert invitation.json()["invitation"]["role"] == "reviewer"
        assert (
            api.post(
                f"/teams/{team['id']}/members",
                json={"email": invited["user"]["email"], "role": "reviewer"},
            ).status_code
            == 409
        )

    with client(db, invited) as invitee:
        inbox = invitee.get("/invitations")
        assert inbox.status_code == 200
        pending = inbox.json()["invitations"]
        assert len(pending) == 1 and pending[0]["team_name"] == "合同复核组"
        accepted = invitee.post(f"/invitations/{pending[0]['id']}/accept")
        assert accepted.status_code == 200
        assert accepted.json()["team"]["role"] == "reviewer"
        assert invitee.get("/teams").json()["teams"][0]["id"] == team["id"]

    with db.connect() as conn:
        assert share_team(conn, owner["user"]["id"], invited["user"]["id"])
        assert share_team(conn, invited["user"]["id"], owner["user"]["id"])


def test_invitation_is_private_repeat_safe_and_email_bound(db, account):
    owner = account("team-owner@example.test")
    recipient = account("recipient@example.test")
    stranger = account("stranger@example.test")
    with client(db, owner) as owner_api:
        team = owner_api.post("/teams", json={"name": "小组"}).json()["team"]
        invited = owner_api.post(
            f"/teams/{team['id']}/members",
                json={"email": recipient["user"]["email"], "role": "reviewer"},
        ).json()["invitation"]
        assert owner_api.post(f"/invitations/{invited['id']}/accept").status_code == 404

    with client(db, stranger) as stranger_api:
        assert stranger_api.get("/invitations").json()["invitations"] == []
        assert stranger_api.post(f"/invitations/{invited['id']}/accept").status_code == 404

    with client(db, recipient) as recipient_api:
        assert recipient_api.post(f"/invitations/{invited['id']}/reject").status_code == 200
        assert recipient_api.post(f"/invitations/{invited['id']}/reject").status_code == 409
        assert recipient_api.post(f"/invitations/{invited['id']}/accept").status_code == 409


def test_only_owner_can_invite_remove_or_delete_team(db, account):
    owner = account("team-owner@example.test")
    member = account("member@example.test")
    outsider = account("outsider@example.test")
    with client(db, owner) as owner_api:
        team = owner_api.post("/teams", json={"name": "小组"}).json()["team"]
        invite = owner_api.post(
            f"/teams/{team['id']}/members",
            json={"email": member["user"]["email"], "role": "reviewer"},
        ).json()["invitation"]
        with client(db, member) as member_api:
            assert member_api.post(f"/invitations/{invite['id']}/accept").status_code == 200
            assert (
                member_api.post(
                    f"/teams/{team['id']}/members",
                    json={"email": outsider["user"]["email"], "role": "reviewer"},
                ).status_code
                == 403
            )
            assert (
                member_api.delete(f"/teams/{team['id']}/members/{owner['user']['id']}").status_code
                == 403
            )
            assert member_api.delete(f"/teams/{team['id']}").status_code == 403
            assert member_api.get(f"/teams/{team['id']}").status_code == 200

        assert owner_api.delete(f"/teams/{team['id']}/members/{member['user']['id']}").status_code == 204
        with client(db, member) as member_api:
            assert member_api.get(f"/teams/{team['id']}").status_code == 404
            with db.connect() as conn:
                assert not share_team(conn, owner["user"]["id"], member["user"]["id"])
        assert owner_api.delete(f"/teams/{team['id']}").status_code == 204
        assert owner_api.get("/teams").json()["teams"] == []


def test_invite_revoke_and_expiry_are_persistent(db, account):
    owner = account("team-owner@example.test")
    recipient = account("recipient@example.test")
    with client(db, owner) as owner_api:
        team = owner_api.post("/teams", json={"name": "小组"}).json()["team"]
        invite = owner_api.post(
            f"/teams/{team['id']}/members",
            json={"email": recipient["user"]["email"], "role": "reviewer"},
        ).json()["invitation"]
        assert owner_api.delete(f"/teams/{team['id']}/invitations/{invite['id']}").status_code == 204
        assert owner_api.delete(f"/teams/{team['id']}/invitations/{invite['id']}").status_code == 404
        stale = owner_api.post(
            f"/teams/{team['id']}/members",
            json={"email": recipient["user"]["email"], "role": "reviewer"},
        ).json()["invitation"]

    with db.connect() as conn:
        conn.execute(
            "UPDATE team_invitations SET expires_at=now()-interval '1 second' WHERE id=%s",
            (stale["id"],),
        )

    with client(db, recipient) as recipient_api:
        assert recipient_api.get("/invitations").json()["invitations"] == []
        assert recipient_api.post(f"/invitations/{stale['id']}/accept").status_code == 410
    with db.connect() as conn:
        row = conn.execute("SELECT status FROM team_invitations WHERE id=%s", (stale["id"],)).fetchone()
        assert row["status"] == "expired"
