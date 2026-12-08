import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, utcnow

GROUP_KINDS = ("chain", "independent")


class Group(UUIDPk, Timestamps, Base):
    """The billing / ownership entity above restaurants.

    kind = chain: an enterprise chain with any number of outlets, a chain owner, pending outlets and a version
    history. kind = independent: exactly one restaurant, never more (enforced in admin_service); the API shows
    it as a flat venue with no chain fields. Settlement details belong to whoever pays the subscription.
    """

    __tablename__ = "groups"

    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12), default="chain")
    active: Mapped[bool] = mapped_column(default=True)
    status_reason: Mapped[str | None] = mapped_column(String(255))
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # the owner of record: never NULL (DB check ck_group_has_owner), cannot be deleted while the group exists
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    version: Mapped[int] = mapped_column(default=1)
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("groups.id"))
    legal_name: Mapped[str | None] = mapped_column(String(160))
    gstin: Mapped[str | None] = mapped_column(String(15))
    billing_email: Mapped[str | None] = mapped_column(String(254))
    settlement_upi: Mapped[str | None] = mapped_column(String(100))


class PendingOutlet(UUIDPk, Base):
    """An outlet saved for later: provisioned (restaurant + owner access) when the admin is ready."""

    __tablename__ = "pending_outlets"

    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(60))
    phone: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(String(255))
    note: Mapped[str | None] = mapped_column(String(255))
    # sub-owner who gets this outlet when it is provisioned (allocation made before it opens)
    sub_owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("chain_sub_owners.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChainVersion(UUIDPk, Base):
    """One row per structural change of a chain, with the full outlet list after the change."""

    __tablename__ = "chain_versions"
    __table_args__ = (UniqueConstraint("group_id", "version", name="uq_chain_version"),)

    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id"), index=True)
    version: Mapped[int]
    action: Mapped[str] = mapped_column(String(30))
    summary: Mapped[str] = mapped_column(String(300))
    snapshot: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChainSubOwner(UUIDPk, Base):
    """A regional / sub-owner of a chain: sees only the outlets assigned to them (outlet_scopes). The chain's
    master owner is groups.owner_user_id and sees every outlet."""

    __tablename__ = "chain_sub_owners"
    __table_args__ = (
        UniqueConstraint("group_id", "user_id", name="uq_sub_owner_group_user"),
        UniqueConstraint("group_id", "id", name="uq_sub_owner_group_id"),  # target of the same-chain FK below
    )

    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    username: Mapped[str] = mapped_column(String(40))  # their sign-in name at every assigned outlet
    region: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OutletScope(Base):
    """Which sub-owner an outlet is assigned to: at most one (restaurant_id is the key). Both composite foreign
    keys carry group_id, so the database refuses an outlet and a sub-owner from different chains."""

    __tablename__ = "outlet_scopes"
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "restaurant_id"], ["restaurants.group_id", "restaurants.id"],
                             name="fk_scope_outlet_same_chain", ondelete="CASCADE"),
        ForeignKeyConstraint(["group_id", "sub_owner_id"], ["chain_sub_owners.group_id", "chain_sub_owners.id"],
                             name="fk_scope_sub_owner_same_chain", ondelete="CASCADE"),
    )

    restaurant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    group_id: Mapped[uuid.UUID] = mapped_column(index=True)
    sub_owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
