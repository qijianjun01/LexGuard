"""Team directory and in-app invitations."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .accounts import Input, current_user, normalize_email

router = APIRouter(tags=["teams"])


class TeamCreate(Input):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("团队名称不能为空")
        return value


class MemberInvite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    role: str

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("role")
    @classmethod
    def valid_role(cls, value: str) -> str:
        if value not in {"reviewer", "approver"}:
            raise ValueError("团队成员角色无效")
        return value


def _require_team(conn, team_id: UUID, user_id: str, *, owner: bool = False):
    row = conn.execute(
        """SELECT t.id,t.name,t.owner_id,t.created_at,m.role
        FROM teams t JOIN team_members m ON m.team_id=t.id
        WHERE t.id=%s AND m.user_id=%s""",
        (team_id, user_id),
    ).fetchone()
    if not row:
        raise HTTPException(404, "团队不存在或没有访问权限")
    if owner and row["role"] != "owner":
        raise HTTPException(403, "只有团队所有者可以执行此操作")
    return row


def _team(conn, team_id: UUID, user_id: str):
    row = _require_team(conn, team_id, user_id)
    members = conn.execute(
        """SELECT u.id,u.email,u.nickname,u.avatar,m.role,m.joined_at
        FROM team_members m JOIN users u ON u.id=m.user_id
        WHERE m.team_id=%s ORDER BY (m.role='owner') DESC,m.joined_at,u.id""",
        (team_id,),
    ).fetchall()
    pending = []
    if row["role"] == "owner":
        pending = conn.execute(
            """SELECT id,email,role,expires_at,status FROM team_invitations
            WHERE team_id=%s AND status='pending' AND expires_at>now()
            ORDER BY created_at DESC""",
            (team_id,),
        ).fetchall()
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "owner_id": row["owner_id"],
        "role": row["role"],
        "created_at": row["created_at"],
        "members": members,
        "pending_invitations": pending,
    }


def share_team(conn, user_id: str, other_id: str) -> bool:
    """Return whether two registered users share an active team."""
    return bool(
        conn.execute(
            """SELECT 1 FROM team_members a
            JOIN team_members b ON b.team_id=a.team_id
            JOIN teams t ON t.id=a.team_id
            WHERE a.user_id=%s AND b.user_id=%s
              AND a.role IN ('owner','reviewer','approver')
              AND b.role IN ('owner','reviewer','approver')
              AND (SELECT deleted_at FROM users WHERE id=a.user_id) IS NULL
              AND (SELECT deleted_at FROM users WHERE id=b.user_id) IS NULL
            LIMIT 1""",
            (user_id, other_id),
        ).fetchone()
    )


@router.get("/teams")
def list_teams(request: Request, user_id: str = Depends(current_user)):
    db = request.app.state.db
    with db.connect() as conn:
        ids = conn.execute(
            """SELECT t.id FROM teams t JOIN team_members m ON m.team_id=t.id
            WHERE m.user_id=%s ORDER BY t.created_at DESC,t.id""",
            (user_id,),
        ).fetchall()
        return {"teams": [_team(conn, row["id"], user_id) for row in ids]}


@router.post("/teams", status_code=201)
def create_team(body: TeamCreate, request: Request, user_id: str = Depends(current_user)):
    db = request.app.state.db
    team_id = uuid4()
    with db.connect() as conn, conn.transaction():
        if not conn.execute(
            "SELECT 1 FROM users WHERE id=%s AND deleted_at IS NULL FOR SHARE", (user_id,)
        ).fetchone():
            raise HTTPException(401, "账号无效，请重新登录")
        conn.execute(
            "INSERT INTO teams (id,name,owner_id) VALUES (%s,%s,%s)",
            (team_id, body.name, user_id),
        )
        conn.execute(
            "INSERT INTO team_members (team_id,user_id,role) VALUES (%s,%s,'owner')",
            (team_id, user_id),
        )
        return {"team": _team(conn, team_id, user_id)}


@router.get("/teams/{team_id}")
def get_team(team_id: UUID, request: Request, user_id: str = Depends(current_user)):
    with request.app.state.db.connect() as conn:
        return {"team": _team(conn, team_id, user_id)}


@router.delete("/teams/{team_id}", status_code=204)
def delete_team(team_id: UUID, request: Request, user_id: str = Depends(current_user)):
    with request.app.state.db.connect() as conn, conn.transaction():
        _require_team(conn, team_id, user_id, owner=True)
        conn.execute("DELETE FROM teams WHERE id=%s", (team_id,))
    return Response(status_code=204)


@router.post("/teams/{team_id}/members", status_code=201)
def invite_member(
    team_id: UUID, body: MemberInvite, request: Request, user_id: str = Depends(current_user)
):
    db = request.app.state.db
    invitation_id = uuid4()
    with db.connect() as conn, conn.transaction():
        team = _require_team(conn, team_id, user_id, owner=True)
        if conn.execute(
            """SELECT 1 FROM team_members m JOIN users u ON u.id=m.user_id
            WHERE m.team_id=%s AND lower(u.email)=%s""",
            (team_id, body.email),
        ).fetchone():
            raise HTTPException(409, "该用户已经是团队成员")
        conn.execute(
            """UPDATE team_invitations SET status='expired',resolved_at=now()
            WHERE team_id=%s AND email=%s AND status='pending' AND expires_at<=now()""",
            (team_id, body.email),
        )
        row = conn.execute(
            """INSERT INTO team_invitations
                (id,team_id,email,role,inviter_id,expires_at)
            VALUES (%s,%s,%s,%s,%s,now()+interval '7 days')
            ON CONFLICT (team_id,email) WHERE status='pending'
            DO NOTHING RETURNING id,team_id,email,role,status,expires_at,created_at""",
            (invitation_id, team_id, body.email, body.role, user_id),
        ).fetchone()
        if not row:
            raise HTTPException(409, "该邮箱已有待处理的团队邀请")
        return {
            "invitation": {
                **row,
                "team_name": team["name"],
                "inviter_id": user_id,
                "inviter_nickname": conn.execute(
                    "SELECT nickname FROM users WHERE id=%s", (user_id,)
                ).fetchone()["nickname"],
            }
        }


@router.delete("/teams/{team_id}/invitations/{invitation_id}", status_code=204)
def revoke_invitation(
    team_id: UUID,
    invitation_id: UUID,
    request: Request,
    user_id: str = Depends(current_user),
):
    with request.app.state.db.connect() as conn, conn.transaction():
        _require_team(conn, team_id, user_id, owner=True)
        row = conn.execute(
            """UPDATE team_invitations SET status='revoked',resolved_at=now()
            WHERE id=%s AND team_id=%s AND status='pending' AND expires_at>now()
            RETURNING id""",
            (invitation_id, team_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "待处理邀请不存在或已过期")
    return Response(status_code=204)


@router.delete("/teams/{team_id}/members/{member_id}", status_code=204)
def remove_member(
    team_id: UUID,
    member_id: str,
    request: Request,
    user_id: str = Depends(current_user),
):
    with request.app.state.db.connect() as conn, conn.transaction():
        _require_team(conn, team_id, user_id, owner=True)
        row = conn.execute(
            "SELECT role FROM team_members WHERE team_id=%s AND user_id=%s FOR UPDATE",
            (team_id, member_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "团队成员不存在")
        if row["role"] == "owner":
            raise HTTPException(409, "团队所有者不能移除")
        conn.execute("DELETE FROM team_members WHERE team_id=%s AND user_id=%s", (team_id, member_id))
    return Response(status_code=204)


@router.get("/invitations")
def list_invitations(request: Request, user_id: str = Depends(current_user)):
    db = request.app.state.db
    with db.connect() as conn:
        email = conn.execute(
            "SELECT email FROM users WHERE id=%s AND deleted_at IS NULL", (user_id,)
        ).fetchone()
        if not email:
            raise HTTPException(401, "账号无效，请重新登录")
        rows = conn.execute(
            """SELECT i.id,i.team_id,i.email,i.role,i.status,i.expires_at,i.created_at,
                i.inviter_id,u.nickname AS inviter_nickname,t.name AS team_name
            FROM team_invitations i
            JOIN teams t ON t.id=i.team_id
            JOIN users u ON u.id=i.inviter_id
            WHERE i.email=%s AND i.status='pending' AND i.expires_at>now()
            ORDER BY i.created_at DESC,i.id""",
            (email["email"],),
        ).fetchall()
        return {"invitations": rows}


def _resolve_invitation(request, invitation_id: UUID, user_id: str, *, accept: bool):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        account = conn.execute(
            "SELECT email FROM users WHERE id=%s AND deleted_at IS NULL FOR UPDATE",
            (user_id,),
        ).fetchone()
        if not account:
            raise HTTPException(401, "账号无效，请重新登录")
        invite = conn.execute(
            "SELECT * FROM team_invitations WHERE id=%s FOR UPDATE", (invitation_id,)
        ).fetchone()
        if not invite or invite["email"] != account["email"]:
            raise HTTPException(404, "邀请不存在或没有访问权限")
        if invite["status"] != "pending":
            raise HTTPException(409, "邀请已处理")
        if invite["expires_at"] <= datetime.now(timezone.utc):
            conn.execute(
                """UPDATE team_invitations SET status='expired',resolved_at=now()
                WHERE id=%s AND status='pending'""",
                (invitation_id,),
            )
            expired = True
        else:
            expired = False
        if expired:
            result = None
        else:
            status = "accepted" if accept else "rejected"
            if accept:
                conn.execute(
                    """INSERT INTO team_members (team_id,user_id,role)
                    VALUES (%s,%s,%s) ON CONFLICT(team_id,user_id) DO UPDATE
                    SET role=excluded.role,joined_at=now()""",
                    (invite["team_id"], user_id, invite["role"]),
                )
            conn.execute(
                "UPDATE team_invitations SET status=%s,resolved_at=now() WHERE id=%s",
                (status, invitation_id),
            )
            if accept:
                result = {"team": _team(conn, invite["team_id"], user_id)}
            else:
                result = {"ok": True}
    if expired:
        raise HTTPException(410, "邀请已过期")
    return result


@router.post("/invitations/{invitation_id}/accept")
def accept_invitation(invitation_id: UUID, request: Request, user_id: str = Depends(current_user)):
    return _resolve_invitation(request, invitation_id, user_id, accept=True)


@router.post("/invitations/{invitation_id}/reject")
def reject_invitation(invitation_id: UUID, request: Request, user_id: str = Depends(current_user)):
    return _resolve_invitation(request, invitation_id, user_id, accept=False)


def delete_account(conn, user_id: str, email: str) -> None:
    """Remove team data owned by a user before the account is soft-deleted."""
    normalized_email = normalize_email(email)
    owned = conn.execute("SELECT id FROM teams WHERE owner_id=%s", (user_id,)).fetchall()
    for team in owned:
        conn.execute("DELETE FROM teams WHERE id=%s", (team["id"],))
    conn.execute("DELETE FROM team_members WHERE user_id=%s", (user_id,))
    conn.execute(
        "DELETE FROM team_invitations WHERE email=%s OR inviter_id=%s", (normalized_email, user_id)
    )
