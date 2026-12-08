from datetime import date, datetime
from uuid import UUID

from pydantic import EmailStr, Field, StrictBool

from app.schemas.common import Out, Strict
from app.schemas.staff import USERNAME

SLUG = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class StatusChange(Strict):
    """Force-stop (active=false) or reactivate, with an optional reason for the record."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    active: StrictBool | None = None
    reason: str | None = Field(default=None, max_length=255)


class GroupOut(Out):
    id: UUID
    name: str
    kind: str = "chain"
    active: bool
    status_reason: str | None
    status_changed_at: datetime | None
    created_at: datetime
    master_credentials: "MasterCredentials | None" = None  # only in the response that created the group


class OwnerIn(Strict):
    name: str = Field(min_length=1, max_length=120)
    username: str = Field(pattern=USERNAME)
    password: str = Field(min_length=8, max_length=128)
    email: EmailStr | None = None
    phone: str | None = None


class MasterIn(Strict):
    """The master owner's display name only. Credentials are never typed in: the ID is derived from the chain
    name (`<chain>_master`), the username is always `owner`, the password is generated and shown once."""

    name: str | None = Field(default=None, max_length=120)


class MasterCredentials(Out):
    """Shown ONCE, in the response that created or reset them. Never stored in clear, never audited."""

    login_id: str
    username: str
    password: str


class GroupCreate(Strict):
    """Legacy: an empty chain. Every chain has a master owner of record from the start."""

    name: str = Field(min_length=1, max_length=120)
    owner: MasterIn = Field(default_factory=MasterIn)


class RestaurantCreate(Strict):
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=2, max_length=60, pattern=SLUG)
    group_id: UUID | None = Field(default=None, description="a chain's id; omit to create an independent venue")
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=255)
    owner: OwnerIn


class RestaurantUpdate(StatusChange):
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=255)
    # Subscription record (blueprint §4.3). Recorded only; stopping stays manual.
    subscription_plan: str | None = Field(default=None, max_length=40)
    paid_until: date | None = None
    subscription_note: str | None = Field(default=None, max_length=255)


class OwnerOut(Out):
    user_id: UUID
    name: str
    username: str
    email: str | None
    phone: str | None
    active: bool


class RestaurantOut(Out):
    id: UUID
    group_id: UUID
    group_name: str
    group_active: bool
    group_kind: str = "chain"
    name: str
    slug: str
    phone: str | None
    address: str | None
    active: bool
    status_reason: str | None
    status_changed_at: datetime | None
    subscription_plan: str | None = None
    paid_until: date | None = None
    subscription_note: str | None = None
    created_at: datetime


class RestaurantDetail(RestaurantOut):
    owners: list[OwnerOut]


class OwnerPasswordReset(Strict):
    password: str = Field(min_length=8, max_length=128)
    user_id: UUID | None = Field(default=None, description="required when the restaurant has several owners")


class AuditOut(Out):
    id: UUID
    restaurant_id: UUID | None
    group_id: UUID | None
    actor_id: UUID | None
    action: str
    entity: str
    entity_id: UUID | None
    detail: dict
    created_at: datetime


# ---------- enterprise chains vs independent venues ----------

GSTIN = r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$"
UPI = r"^[A-Za-z0-9.\-_]{2,256}@[A-Za-z]{2,64}$"


class Settlement(Strict):
    """Who pays the platform subscription, and where settlements go."""

    legal_name: str | None = Field(default=None, max_length=160)
    gstin: str | None = Field(default=None, pattern=GSTIN)
    billing_email: EmailStr | None = None
    settlement_upi: str | None = Field(default=None, max_length=100, pattern=UPI)


class OutletIn(Strict):
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=2, max_length=60, pattern=SLUG)
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=255)
    provision_now: StrictBool = True  # false = saved as a pending outlet, provisioned later
    note: str | None = Field(default=None, max_length=255)


class SubOwnerAllocation(Strict):
    """Allocation matrix row at chain creation: a sub-owner and the outlet codes (from `outlets`) they own."""

    owner: OwnerIn
    region: str | None = Field(default=None, max_length=80)
    outlet_slugs: list[str] = Field(default_factory=list, max_length=50)


class ChainCreate(Settlement):
    name: str = Field(min_length=1, max_length=120)
    owner: MasterIn = Field(default_factory=MasterIn)  # master owner: every outlet, the whole chain
    outlets: list[OutletIn] = Field(default_factory=list, max_length=50)
    sub_owners: list[SubOwnerAllocation] = Field(default_factory=list, max_length=20)


class SubOwnerCreate(Strict):
    owner: OwnerIn
    region: str | None = Field(default=None, max_length=80)
    restaurant_ids: list[UUID] = Field(default_factory=list, max_length=200)
    pending_ids: list[UUID] = Field(default_factory=list, max_length=200)


class SubOwnerUpdate(Strict):
    """region and/or the EXACT set of outlets (outlets left out return to the master owner)."""

    region: str | None = Field(default=None, max_length=80)
    restaurant_ids: list[UUID] | None = Field(default=None, max_length=200)
    pending_ids: list[UUID] | None = Field(default=None, max_length=200)


class Assignment(Strict):
    outlet_id: UUID
    pending: StrictBool = False
    sub_owner_id: UUID | None = None  # None: run by the master owner only


class AssignmentsIn(Strict):
    assignments: list[Assignment] = Field(min_length=1, max_length=250)


class MasterOut(Out):
    user_id: UUID
    name: str
    username: str | None
    login_id: str | None = None


class SubOwnerOut(Out):
    id: UUID
    user_id: UUID
    name: str
    username: str
    region: str | None
    active: bool
    restaurant_ids: list[UUID]
    pending_ids: list[UUID]


class ScopedOutletOut(Out):
    id: UUID
    name: str
    slug: str
    active: bool
    pending: bool
    sub_owner_id: UUID | None


class OwnershipOut(Out):
    chain_id: UUID
    chain_name: str
    master: MasterOut | None
    sub_owners: list[SubOwnerOut]
    outlets: list[ScopedOutletOut]


class ChainUpdate(StatusChange, Settlement):
    pass


class RelinkIn(Strict):
    restaurant_id: UUID


class MergeIn(Strict):
    source_chain_id: UUID


class OutletOut(Out):
    id: UUID
    name: str
    slug: str
    phone: str | None
    address: str | None
    active: bool
    status_reason: str | None
    subscription_plan: str | None
    paid_until: date | None
    created_at: datetime


class PendingOutletOut(Out):
    id: UUID
    name: str
    slug: str
    phone: str | None
    address: str | None
    note: str | None
    created_at: datetime


class ChainVersionOut(Out):
    version: int
    action: str
    summary: str
    snapshot: dict
    created_at: datetime


class ChainOut(Out):
    id: UUID
    name: str
    active: bool
    status_reason: str | None
    version: int
    outlets: int
    active_outlets: int
    pending_outlets: int
    owner_name: str | None
    owner_username: str | None
    legal_name: str | None
    gstin: str | None
    billing_email: str | None
    settlement_upi: str | None
    created_at: datetime


class ChainDetail(ChainOut):
    outlet_list: list[OutletOut]
    pending_list: list[PendingOutletOut]
    versions: list[ChainVersionOut]
    master_credentials: MasterCredentials | None = None  # only in the response that created the chain


class GovernanceRow(Out):
    """Super admin: governance facts per outlet. Deliberately no sales, costs or profit."""

    restaurant_id: UUID | None
    name: str
    slug: str
    status: str  # active | stopped | pending
    status_reason: str | None
    subscription_plan: str | None
    paid_until: date | None
    subscription_overdue: bool
    staff_logins: int
    last_sale_at: datetime | None


class GovernanceOut(Out):
    chain_id: UUID
    chain_active: bool
    outlets: int
    stopped: int
    overdue: int
    rows: list[GovernanceRow]


class IndependentCreate(Settlement):
    """Single-entity venue: one restaurant, one owner, direct settlement. No chain / outlet fields."""

    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=2, max_length=60, pattern=SLUG)
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=255)
    owner: OwnerIn


class IndependentUpdate(StatusChange, Settlement):
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=255)
    subscription_plan: str | None = Field(default=None, max_length=40)
    paid_until: date | None = None
    subscription_note: str | None = Field(default=None, max_length=255)


class IndependentOut(Out):
    id: UUID  # the restaurant
    name: str
    slug: str
    phone: str | None
    address: str | None
    active: bool
    status_reason: str | None
    subscription_plan: str | None
    paid_until: date | None
    subscription_note: str | None
    owner_name: str | None
    owner_username: str | None
    owner_email: str | None
    legal_name: str | None
    gstin: str | None
    billing_email: str | None
    settlement_upi: str | None
    created_at: datetime


class PurgeIn(Strict):
    confirm: str = Field(min_length=1, max_length=160)  # the restaurant code, or the chain's exact name


class PurgeOut(Out):
    name: str
    kind: str
    code: str | None = None
    outlets: list[str] | None = None
    bills: int
    logins_removed: int
