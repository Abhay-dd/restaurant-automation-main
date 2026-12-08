"""Master owner credentials: a master ID derived from the chain name, username `owner` at every outlet.

- users.login_id (unique): the master owner's ID, `<sanitized chain name>_master` (e.g. demo_hospitality_master).
  It signs in without a restaurant code.
- At every chain outlet the master's membership username is `owner`. Anyone else holding `owner` there is renamed:
  a sub-owner to their sub-owner name (made distinct from `owner` first), anyone else to a free `owner-old` name.
- Passwords are not touched: the super admin can generate a new one from the chain page.

Revision ID: 015
Revises: 014
"""
import re

import sqlalchemy as sa
from alembic import op

revision = "015"
down_revision = "014"
branch_labels = None
depends_on = None


def master_login_id(chain_name: str) -> str:
    """Mirror of chain_service.master_login_id (kept here so the migration never changes with app code)."""
    base = re.sub(r"[^a-z0-9]+", "_", chain_name.lower()).strip("_")[:60] or "chain"
    return f"{base}_master"


def _free(bind, rid, base: str) -> str:
    taken = {u for u, in bind.execute(sa.text("SELECT username FROM memberships WHERE restaurant_id = :r"),
                                     {"r": rid})}
    name, n = base, 1
    while name in taken:
        n += 1
        name = f"{base}{n}"[:30]
    return name


def upgrade() -> None:
    op.add_column("users", sa.Column("login_id", sa.String(80), nullable=True))
    op.create_index("uq_users_login_id", "users", ["login_id"], unique=True)
    bind = op.get_bind()

    taken: set[str] = set()
    chains = bind.execute(sa.text("""SELECT id, name, owner_user_id FROM groups
                                     WHERE kind = 'chain' AND merged_into_id IS NULL ORDER BY created_at""")).all()
    for gid, name, master in chains:
        base = master_login_id(name)
        login_id, n = base, 1
        while login_id in taken:
            n += 1
            login_id = f"{base}{n}"
        taken.add(login_id)
        bind.execute(sa.text("UPDATE users SET login_id = :l WHERE id = :u AND login_id IS NULL"),
                     {"l": login_id, "u": master})

        # sub-owners may not use the master's username
        for sid, uname in bind.execute(sa.text("SELECT s.id, u.name FROM chain_sub_owners s JOIN users u ON "
                                               "u.id = s.user_id WHERE s.group_id = :g AND s.username = 'owner'"),
                                       {"g": gid}).all():
            used = {x for x, in bind.execute(sa.text("SELECT username FROM chain_sub_owners WHERE group_id = :g"),
                                            {"g": gid})}
            cand = (re.sub(r"[^a-z0-9]+", ".", uname.lower()).strip(".") or "subowner")[:28]
            cand = "subowner" if cand == "owner" else cand
            new, k = cand, 1
            while new in used:
                k += 1
                new = f"{cand}{k}"
            bind.execute(sa.text("UPDATE chain_sub_owners SET username = :n WHERE id = :s"), {"n": new, "s": sid})

        for (rid,) in bind.execute(sa.text("SELECT id FROM restaurants WHERE group_id = :g"), {"g": gid}).all():
            holder = bind.execute(sa.text("SELECT id, user_id FROM memberships WHERE restaurant_id = :r "
                                          "AND username = 'owner'"), {"r": rid}).first()
            if holder and holder[1] != master:
                sub_name = bind.execute(sa.text("""SELECT s.username FROM outlet_scopes o JOIN chain_sub_owners s
                                                   ON s.id = o.sub_owner_id
                                                   WHERE o.restaurant_id = :r AND s.user_id = :u"""),
                                        {"r": rid, "u": holder[1]}).scalar()
                bind.execute(sa.text("UPDATE memberships SET username = :n WHERE id = :m"),
                             {"n": _free(bind, rid, sub_name or "owner-old"), "m": holder[0]})
            if not holder or holder[1] != master:
                bind.execute(sa.text("UPDATE memberships SET username = 'owner' WHERE restaurant_id = :r "
                                     "AND user_id = :u"), {"r": rid, "u": master})
        # a sub-owner's membership follows their (possibly renamed) sub-owner name
        for mid, rid, sname, current in bind.execute(sa.text("""
                SELECT m.id, m.restaurant_id, s.username, m.username FROM outlet_scopes o
                JOIN chain_sub_owners s ON s.id = o.sub_owner_id
                JOIN memberships m ON m.restaurant_id = o.restaurant_id AND m.user_id = s.user_id
                WHERE o.group_id = :g"""), {"g": gid}).all():
            if current != sname:
                bind.execute(sa.text("UPDATE memberships SET username = :n WHERE id = :m"),
                             {"n": _free(bind, rid, sname), "m": mid})


def downgrade() -> None:
    op.drop_index("uq_users_login_id", table_name="users")
    op.drop_column("users", "login_id")
