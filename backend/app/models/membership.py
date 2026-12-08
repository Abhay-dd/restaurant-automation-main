import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPk
from app.models.user import User


class Role(enum.StrEnum):
    waiter = "waiter"
    kitchen = "kitchen"
    cashier = "cashier"
    manager = "manager"
    owner = "owner"


# Who creates whom (blueprint §3.2): Owner -> Manager, Manager -> Cashier, Kitchen, Waiter.
# Owners are created by the super admin together with the restaurant.
MANAGER_MANAGEABLE = {Role.waiter, Role.kitchen, Role.cashier}
OWNER_MANAGEABLE = {Role.manager, *MANAGER_MANAGEABLE}
FLOOR_ROLES = MANAGER_MANAGEABLE


class Membership(UUIDPk, Timestamps, Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "restaurant_id", name="uq_membership_user_restaurant"),
        UniqueConstraint("restaurant_id", "username", name="uq_membership_restaurant_username"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False, length=20))
    username: Mapped[str] = mapped_column(String(40))
    active: Mapped[bool] = mapped_column(default=True)
    on_duty: Mapped[bool] = mapped_column(default=False)
    on_duty_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(lazy="joined")
    restaurant: Mapped["Restaurant"] = relationship(lazy="raise")  # noqa: F821  (load explicitly)
