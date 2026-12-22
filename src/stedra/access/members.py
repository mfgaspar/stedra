"""Users and their roles on each repo."""

from __future__ import annotations

from typing import Any

from stedra.access.models import RepoMember, Role, User
from stedra.core import store
from stedra.core.db import Database, format_ts, utcnow


class LastSuperuser(Exception):
    """Removing this member would leave the repo without a Superuser."""


def _email(value: str | None) -> str | None:
    return value.strip().lower() if value and value.strip() else None


def upsert_user(
    db: Database,
    *,
    issuer: str,
    sub: str,
    email: str | None,
    name: str,
    email_verified: bool = False,
) -> User:
    """Create the user or refresh their name, email and ``last_seen``; claim the roles given
    to their email when the provider verified it and no other verified user has it."""
    user_id = f"{issuer}|{sub}"
    now = utcnow()
    email = _email(email)
    verified = bool(email and email_verified)
    with db.transaction():
        user = store.get(db, User, user_id)
        if user is None:
            user = User(
                id=user_id, sub=sub, issuer=issuer, email=email, email_verified=verified,
                name=name, created_at=now, last_seen=now,
            )  # fmt: skip
            store.insert(db, user)
        else:
            user.email, user.email_verified = email, verified
            user.name, user.last_seen = name, now
            store.update(db, user)
        if email and _verified_owner(db, email) == user_id:
            _bind_pending(db, user_id, email)
    return user


def _verified_owner(db: Database, email: str) -> str | None:
    """The one user whose verified email this is (None: nobody, or more than one)."""
    rows = db.execute(
        "SELECT id FROM users WHERE email = ? AND email_verified = 1 ORDER BY id LIMIT 2",
        (email,),
    ).fetchall()
    return rows[0]["id"] if len(rows) == 1 else None


def _bind_pending(db: Database, user_id: str, email: str) -> None:
    pending = store.select(db, RepoMember, "email = ? AND user_id IS NULL", (email,))
    for row in pending:
        existing = db.execute(
            "SELECT role FROM repo_members WHERE repo_id = ? AND user_id = ?",
            (row.repo_id, user_id),
        ).fetchone()
        if existing is None:
            db.execute(
                "UPDATE repo_members SET user_id = ?, email = NULL WHERE repo_id = ? AND email = ?",
                (user_id, row.repo_id, email),
            )
            continue
        # Already a member by id: keep the higher role and drop the pending row.
        if row.role.rank > Role(existing["role"]).rank:
            db.execute(
                "UPDATE repo_members SET role = ? WHERE repo_id = ? AND user_id = ?",
                (row.role.value, row.repo_id, user_id),
            )
        db.execute(
            "DELETE FROM repo_members WHERE repo_id = ? AND email = ? AND user_id IS NULL",
            (row.repo_id, email),
        )


def role_of(db: Database, user_id: str, repo_id: str) -> Role | None:
    row = db.execute(
        "SELECT role FROM repo_members WHERE repo_id = ? AND user_id = ?", (repo_id, user_id)
    ).fetchone()
    return None if row is None else Role(row["role"])


def roles_of(db: Database, user_id: str) -> dict[str, Role]:
    rows = db.execute("SELECT repo_id, role FROM repo_members WHERE user_id = ?", (user_id,))
    return {r["repo_id"]: Role(r["role"]) for r in rows}


def _find(db: Database, repo_id: str, user_id: str | None, email: str | None) -> RepoMember | None:
    if user_id is not None:
        found = store.select(db, RepoMember, "repo_id = ? AND user_id = ?", (repo_id, user_id))
    else:
        found = store.select(db, RepoMember, "repo_id = ? AND email = ?", (repo_id, email))
    return found[0] if found else None


def set_role(
    db: Database,
    repo_id: str,
    *,
    user_id: str | None = None,
    email: str | None = None,
    role: Role,
    added_by: str,
) -> RepoMember:
    """Give a user (or a not-yet-signed-in email) a role on a repo, replacing any earlier one."""
    email = _email(email)
    if user_id is None and email is None:
        raise ValueError("set_role needs a user_id or an email")
    with db.transaction():
        if user_id is None:
            assert email is not None
            known = _verified_owner(db, email)  # else the role waits for them to sign in
            if known is not None:
                user_id, email = known, None
        else:
            email = None
        member = _find(db, repo_id, user_id, email)
        if member is None:
            member = RepoMember(
                repo_id=repo_id, user_id=user_id, email=email, role=role, added_by=added_by
            )
            store.insert(db, member)
        else:
            member.role, member.added_by, member.added_at = role, added_by, utcnow()
            db.execute(
                "UPDATE repo_members SET role = ?, added_by = ?, added_at = ? "
                "WHERE repo_id = ? AND "
                + ("user_id = ?" if user_id is not None else "email = ?"),
                (
                    role.value, added_by, format_ts(member.added_at), repo_id,
                    user_id if user_id is not None else email,
                ),
            )  # fmt: skip
    return member


def remove(db: Database, repo_id: str, user_id_or_email: str, *, allow_last: bool = False) -> bool:
    """Drop a member (by user id, or by pending email) from a repo; whether one matched."""
    key = _email(user_id_or_email) or user_id_or_email
    with db.transaction():
        row = db.execute(
            "SELECT role, user_id FROM repo_members "
            "WHERE repo_id = ? AND (user_id = ? OR email = ?)",
            (repo_id, user_id_or_email, key),
        ).fetchone()
        if row is None:
            return False
        # Only a signed-in Superuser can administer the repo, so pending rows never count,
        # and removing a pending row is never blocked.
        if row["role"] == Role.SUPERUSER and row["user_id"] is not None and not allow_last:
            count = db.execute(
                "SELECT COUNT(*) AS n FROM repo_members "
                "WHERE repo_id = ? AND role = ? AND user_id IS NOT NULL",
                (repo_id, Role.SUPERUSER.value),
            ).fetchone()["n"]
            if count <= 1:
                raise LastSuperuser(f"{repo_id} would be left without a Superuser")
        db.execute(
            "DELETE FROM repo_members WHERE repo_id = ? AND (user_id = ? OR email = ?)",
            (repo_id, user_id_or_email, key),
        )
    return True


def list_members(db: Database, repo_id: str) -> list[dict[str, Any]]:
    """Members of a repo (signed-in and pending), highest role first, then by name."""
    rows = db.execute(
        "SELECT m.user_id, m.email AS pending_email, m.role, m.added_by, m.added_at, "
        "u.name, u.email AS user_email, u.last_seen "
        "FROM repo_members m LEFT JOIN users u ON u.id = m.user_id WHERE m.repo_id = ?",
        (repo_id,),
    )
    members = [
        {
            "user_id": r["user_id"],
            "name": r["name"],
            "email": r["user_email"] or r["pending_email"],
            "role": r["role"],
            "pending": r["user_id"] is None,
            "added_by": r["added_by"],
            "added_at": r["added_at"],
            "last_seen": r["last_seen"],
        }
        for r in rows
    ]
    members.sort(key=lambda m: (-Role(m["role"]).rank, (m["name"] or m["email"] or "").lower()))
    return members


def list_users(db: Database) -> list[User]:
    return store.select(db, User, order_by="name, id")
