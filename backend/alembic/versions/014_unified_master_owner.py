"""Unified master owner, enforced by the database.

1. Every group (chain or independent venue) has exactly one owner of record: CHECK owner_user_id IS NOT NULL, and
   the owner cannot be deleted while the group exists (FK ON DELETE RESTRICT).
2. No fragmented per-outlet owners: at a chain outlet an ACTIVE owner membership must belong to the chain's master
   owner or to the sub-owner the outlet is assigned to (outlet_scopes), and the master must hold one. Checked by a
   DEFERRED constraint trigger (at commit), so a transaction may move things around in any order.

Existing data is brought in line first: groups without an owner adopt their earliest owner; a stray active owner of
a chain outlet becomes that outlet's sub-owner if it has none (else loses owner access); the master gets an owner
membership at every outlet where it lacks one.

Revision ID: 014
Revises: 013
"""
import sqlalchemy as sa
from alembic import op

revision = "014"
down_revision = "013"
branch_labels = None
depends_on = None

CHECK_FN = """
CREATE OR REPLACE FUNCTION check_outlet_owners(rid uuid) RETURNS void AS $$
DECLARE
    gkind text;
    master uuid;
    stray text;
BEGIN
    SELECT g.kind, g.owner_user_id INTO gkind, master
    FROM restaurants r JOIN groups g ON g.id = r.group_id WHERE r.id = rid;
    IF NOT FOUND OR gkind <> 'chain' THEN
        RETURN;  -- restaurant gone (purge) or an independent venue
    END IF;
    SELECT u.name INTO stray
    FROM memberships m JOIN users u ON u.id = m.user_id
    WHERE m.restaurant_id = rid AND m.role = 'owner' AND m.active AND m.user_id <> master
      AND NOT EXISTS (SELECT 1 FROM outlet_scopes o JOIN chain_sub_owners s ON s.id = o.sub_owner_id
                      WHERE o.restaurant_id = rid AND s.user_id = m.user_id)
    LIMIT 1;
    IF stray IS NOT NULL THEN
        RAISE EXCEPTION 'OUTLET_OWNER: % is not the master owner or this outlet''s sub-owner', stray
            USING ERRCODE = '23514';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM memberships m WHERE m.restaurant_id = rid AND m.user_id = master
                   AND m.role = 'owner' AND m.active) THEN
        RAISE EXCEPTION 'OUTLET_OWNER: the master owner must have access to every outlet of the chain'
            USING ERRCODE = '23514';
    END IF;
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION trg_membership_owners() RETURNS trigger AS $$
BEGIN
    PERFORM check_outlet_owners(CASE WHEN TG_OP = 'DELETE' THEN OLD.restaurant_id ELSE NEW.restaurant_id END);
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION trg_scope_owners() RETURNS trigger AS $$
BEGIN
    PERFORM check_outlet_owners(OLD.restaurant_id);
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION trg_restaurant_owners() RETURNS trigger AS $$
BEGIN
    PERFORM check_outlet_owners(NEW.id);
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION trg_group_owners() RETURNS trigger AS $$
DECLARE r record;
BEGIN
    FOR r IN SELECT id FROM restaurants WHERE group_id = NEW.id LOOP
        PERFORM check_outlet_owners(r.id);
    END LOOP;
    RETURN NULL;
END $$ LANGUAGE plpgsql;
"""

TRIGGERS = """
CREATE CONSTRAINT TRIGGER outlet_owners_membership AFTER INSERT OR UPDATE OR DELETE ON memberships
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_membership_owners();
CREATE CONSTRAINT TRIGGER outlet_owners_scope AFTER UPDATE OR DELETE ON outlet_scopes
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_scope_owners();
CREATE CONSTRAINT TRIGGER outlet_owners_restaurant AFTER INSERT OR UPDATE OF group_id ON restaurants
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_restaurant_owners();
CREATE CONSTRAINT TRIGGER outlet_owners_group AFTER UPDATE OF owner_user_id, kind ON groups
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_group_owners();
"""


def _free(bind, rid, base: str) -> str:
    taken = {u for u, in bind.execute(sa.text("SELECT username FROM memberships WHERE restaurant_id = :r"),
                                     {"r": rid})}
    name, n = base, 1
    while name in taken:
        n += 1
        name = f"{base}{n}"[:30]
    return name


def upgrade() -> None:
    bind = op.get_bind()
    # 1. owners of record
    op.execute("""
        UPDATE groups g SET owner_user_id = first.user_id
        FROM (SELECT DISTINCT ON (r.group_id) r.group_id, m.user_id
              FROM memberships m JOIN restaurants r ON r.id = m.restaurant_id
              WHERE m.role = 'owner' ORDER BY r.group_id, m.active DESC, m.created_at) AS first
        WHERE g.id = first.group_id AND g.owner_user_id IS NULL
    """)
    op.drop_constraint("groups_owner_user_id_fkey", "groups", type_="foreignkey")
    op.create_foreign_key("groups_owner_user_id_fkey", "groups", "users", ["owner_user_id"], ["id"],
                          ondelete="RESTRICT")
    # NOT VALID: enforced for every new or changed row; validated now when no old ownerless group is left
    op.execute("ALTER TABLE groups ADD CONSTRAINT ck_group_has_owner CHECK (owner_user_id IS NOT NULL) NOT VALID")
    if not bind.execute(sa.text("SELECT 1 FROM groups WHERE owner_user_id IS NULL LIMIT 1")).first():
        op.execute("ALTER TABLE groups VALIDATE CONSTRAINT ck_group_has_owner")

    # 2. stray chain-outlet owners -> that outlet's sub-owner when it has none, else no owner access
    strays = bind.execute(sa.text("""
        SELECT m.id, m.user_id, m.username, m.restaurant_id, r.group_id
        FROM memberships m JOIN restaurants r ON r.id = m.restaurant_id JOIN groups g ON g.id = r.group_id
        WHERE g.kind = 'chain' AND m.role = 'owner' AND m.active AND m.user_id <> g.owner_user_id
          AND NOT EXISTS (SELECT 1 FROM outlet_scopes o JOIN chain_sub_owners s ON s.id = o.sub_owner_id
                          WHERE o.restaurant_id = m.restaurant_id AND s.user_id = m.user_id)
        ORDER BY m.created_at""")).all()
    for mid, uid, username, rid, gid in strays:
        scoped = bind.execute(sa.text("SELECT 1 FROM outlet_scopes WHERE restaurant_id = :r"), {"r": rid}).first()
        if scoped:
            bind.execute(sa.text("UPDATE memberships SET active = false WHERE id = :m"), {"m": mid})
            continue
        sid = bind.execute(sa.text("SELECT id FROM chain_sub_owners WHERE group_id = :g AND user_id = :u"),
                           {"g": gid, "u": uid}).scalar()
        if not sid:
            sid = bind.execute(sa.text("""INSERT INTO chain_sub_owners (id, group_id, user_id, username)
                                          VALUES (gen_random_uuid(), :g, :u, :n) RETURNING id"""),
                               {"g": gid, "u": uid, "n": username}).scalar()
        bind.execute(sa.text("INSERT INTO outlet_scopes (restaurant_id, group_id, sub_owner_id) VALUES (:r, :g, :s)"),
                     {"r": rid, "g": gid, "s": sid})

    # 3. the master holds an active owner membership at every outlet of their chain
    missing = bind.execute(sa.text("""
        SELECT r.id, g.owner_user_id, m.id
        FROM restaurants r JOIN groups g ON g.id = r.group_id
        LEFT JOIN memberships m ON m.restaurant_id = r.id AND m.user_id = g.owner_user_id
        WHERE g.kind = 'chain' AND g.owner_user_id IS NOT NULL
          AND (m.id IS NULL OR m.role <> 'owner' OR NOT m.active)""")).all()
    for rid, uid, mid in missing:
        if mid:
            bind.execute(sa.text("UPDATE memberships SET role = 'owner', active = true WHERE id = :m"), {"m": mid})
            continue
        base = bind.execute(sa.text("SELECT username FROM memberships WHERE user_id = :u ORDER BY created_at LIMIT 1"),
                            {"u": uid}).scalar() or "owner"
        bind.execute(sa.text("""INSERT INTO memberships (id, user_id, restaurant_id, role, username, active, on_duty,
                                                         created_at)
                                VALUES (gen_random_uuid(), :u, :r, 'owner', :n, true, false, now())"""),
                     {"u": uid, "r": rid, "n": _free(bind, rid, base)})

    op.execute(CHECK_FN)
    op.execute(TRIGGERS)


def downgrade() -> None:
    for trg, table in (("outlet_owners_membership", "memberships"), ("outlet_owners_scope", "outlet_scopes"),
                       ("outlet_owners_restaurant", "restaurants"), ("outlet_owners_group", "groups")):
        op.execute(f"DROP TRIGGER IF EXISTS {trg} ON {table}")
    for fn in ("trg_membership_owners", "trg_scope_owners", "trg_restaurant_owners", "trg_group_owners"):
        op.execute(f"DROP FUNCTION IF EXISTS {fn}()")
    op.execute("DROP FUNCTION IF EXISTS check_outlet_owners(uuid)")
    op.execute("ALTER TABLE groups DROP CONSTRAINT IF EXISTS ck_group_has_owner")
    op.drop_constraint("groups_owner_user_id_fkey", "groups", type_="foreignkey")
    op.create_foreign_key("groups_owner_user_id_fkey", "groups", "users", ["owner_user_id"], ["id"],
                          ondelete="SET NULL")
