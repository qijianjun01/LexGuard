"""Bind a legacy task owner to a real mailbox.

Run from ``backend`` as the database administrator with the legacy owner ID
and a real mailbox. The user must still complete the normal email code flow
before the binding is consumed during registration.
"""

import argparse
import sys

from fastapi import HTTPException

from lexguard.accounts import normalize_email
from lexguard.db import Database


def bind_legacy_owner(db, owner: str, email: str) -> str:
    """Create one immutable owner-to-email binding or raise ValueError."""
    owner = owner.strip()
    if not owner or len(owner) > 255 or any(ord(char) < 32 for char in owner):
        raise ValueError("owner ID is invalid")
    try:
        email = normalize_email(email)
    except HTTPException as exc:
        raise ValueError(exc.detail) from None
    if email.endswith(".test"):
        raise ValueError("development-only .test addresses cannot be bound")

    with db.connect() as conn, conn.transaction():
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 2))", ("legacy-owner:" + owner,)
        )
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (email,))
        if conn.execute("SELECT 1 FROM users WHERE id=%s", (owner,)).fetchone():
            raise ValueError("legacy owner is already a registered user")
        if conn.execute("SELECT 1 FROM users WHERE email=%s", (email,)).fetchone():
            raise ValueError("email is already registered")
        exists_in_database = conn.execute(
            "SELECT EXISTS(SELECT 1 FROM tasks WHERE owner=%s) "
            "OR EXISTS(SELECT 1 FROM task_members WHERE member=%s) AS found",
            (owner, owner),
        ).fetchone()["found"]
        exists_in_config = owner in db.tokens.values()
        if not exists_in_database and not exists_in_config:
            raise ValueError("legacy owner does not exist")
        if conn.execute(
            "SELECT 1 FROM legacy_bindings WHERE owner=%s OR email=%s", (owner, email)
        ).fetchone():
            raise ValueError("owner or email already has a legacy binding")
        conn.execute("INSERT INTO legacy_bindings(owner,email) VALUES (%s,%s)", (owner, email))
    return email


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", required=True, help="existing legacy task owner ID")
    parser.add_argument("--email", required=True, help="mailbox used for normal email verification")
    args = parser.parse_args(argv)
    try:
        email = bind_legacy_owner(Database(), args.owner, args.email)
    except (ValueError, OSError) as exc:
        print(f"Binding failed: {exc}", file=sys.stderr)
        return 1
    print(f"Bound legacy owner {args.owner!r} to {email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
