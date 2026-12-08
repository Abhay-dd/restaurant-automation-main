from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.deps import SUPER_ADMIN, Principal, require_roles
from app.schemas.admin import (
    AssignmentsIn,
    AuditOut,
    ChainCreate,
    ChainDetail,
    ChainOut,
    ChainUpdate,
    GovernanceOut,
    GroupCreate,
    GroupOut,
    IndependentCreate,
    IndependentOut,
    IndependentUpdate,
    MasterCredentials,
    MergeIn,
    OutletIn,
    OwnerPasswordReset,
    OwnershipOut,
    PurgeIn,
    PurgeOut,
    RelinkIn,
    RestaurantCreate,
    RestaurantDetail,
    RestaurantOut,
    RestaurantUpdate,
    StatusChange,
    SubOwnerCreate,
    SubOwnerUpdate,
)
from app.schemas.whatsapp import KeyAlertOut
from app.services import (
    admin_service,
    audit_service,
    chain_service,
    ownership_service,
    purge_service,
    whatsapp_config_service,
)

router = APIRouter(prefix="/admin", tags=["super admin"])
super_admin = require_roles(SUPER_ADMIN)


@router.post("/groups", response_model=GroupOut, status_code=201)
async def create_group(data: GroupCreate, p: Principal = Depends(super_admin)):
    return await admin_service.create_group(p.session, data)


@router.get("/groups", response_model=list[GroupOut])
async def list_groups(p: Principal = Depends(super_admin)):
    return await admin_service.list_groups(p.session)


@router.patch("/groups/{group_id}", response_model=GroupOut)
async def update_group(group_id: UUID, data: StatusChange, p: Principal = Depends(super_admin)):
    return await admin_service.update_group(p.session, group_id, data, p.user.id)


@router.post("/restaurants", response_model=RestaurantDetail, status_code=201)
async def create_restaurant(data: RestaurantCreate, p: Principal = Depends(super_admin)):
    return await admin_service.create_restaurant(p.session, data)


@router.get("/restaurants", response_model=list[RestaurantOut])
async def list_restaurants(group_id: UUID | None = None, p: Principal = Depends(super_admin)):
    return await admin_service.list_restaurants(p.session, group_id)


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantDetail)
async def get_restaurant(restaurant_id: UUID, p: Principal = Depends(super_admin)):
    return await admin_service.restaurant_detail(p.session, restaurant_id)


@router.patch("/restaurants/{restaurant_id}", response_model=RestaurantDetail)
async def update_restaurant(restaurant_id: UUID, data: RestaurantUpdate, p: Principal = Depends(super_admin)):
    return await admin_service.update_restaurant(p.session, restaurant_id, data, p.user.id)


@router.post("/restaurants/{restaurant_id}/owner/reset-password", status_code=204)
async def reset_owner_password(
    restaurant_id: UUID, data: OwnerPasswordReset, p: Principal = Depends(super_admin)
):
    await admin_service.reset_owner_password(p.session, restaurant_id, data.password, data.user_id)


@router.get("/audit", response_model=list[AuditOut])
async def audit_log(
    restaurant_id: UUID | None = None,
    group_id: UUID | None = None,
    limit: int = Query(200, ge=1, le=1000),
    p: Principal = Depends(super_admin),
):
    """Who stopped/activated what, when and why (blueprint §4.3)."""
    return await audit_service.list_entries(p.session, restaurant_id=restaurant_id, group_id=group_id, limit=limit)


@router.get("/alerts", response_model=list[KeyAlertOut])
async def alerts(p: Principal = Depends(super_admin)):
    """Chains / venues whose WhatsApp API key is failing: their WhatsApp sending is paused."""
    return await whatsapp_config_service.failing_alerts(p.session)


# ---------- Enterprise Chains ----------

@router.get("/chains", response_model=list[ChainOut])
async def list_chains(p: Principal = Depends(super_admin)):
    return await chain_service.list_chains(p.session)


@router.post("/chains", response_model=ChainDetail, status_code=201)
async def create_chain(data: ChainCreate, p: Principal = Depends(super_admin)):
    """Master chain name + chain owner, then outlets: each provisioned now or saved as pending."""
    return await chain_service.create_chain(p.session, data, p.user.id)


@router.get("/chains/{chain_id}", response_model=ChainDetail)
async def get_chain(chain_id: UUID, p: Principal = Depends(super_admin)):
    return await chain_service.chain_detail(p.session, chain_id)


@router.patch("/chains/{chain_id}", response_model=ChainDetail)
async def update_chain(chain_id: UUID, data: ChainUpdate, p: Principal = Depends(super_admin)):
    return await chain_service.update_chain(p.session, chain_id, data, p.user.id)


@router.post("/chains/{chain_id}/outlets", response_model=ChainDetail, status_code=201)
async def add_outlet(chain_id: UUID, data: OutletIn, p: Principal = Depends(super_admin)):
    return await chain_service.add_outlet(p.session, chain_id, data, p.user.id)


@router.post("/chains/{chain_id}/pending/{pending_id}/provision", response_model=ChainDetail)
async def provision_pending(chain_id: UUID, pending_id: UUID, p: Principal = Depends(super_admin)):
    return await chain_service.provision_pending(p.session, chain_id, pending_id, p.user.id)


@router.delete("/chains/{chain_id}/pending/{pending_id}", response_model=ChainDetail)
async def drop_pending(chain_id: UUID, pending_id: UUID, p: Principal = Depends(super_admin)):
    return await chain_service.drop_pending(p.session, chain_id, pending_id, p.user.id)


@router.post("/chains/{chain_id}/relink", response_model=ChainDetail)
async def relink(chain_id: UUID, data: RelinkIn, p: Principal = Depends(super_admin)):
    """Chain Version: bring an independent venue or another chain's outlet into this chain (no data moves)."""
    return await chain_service.relink(p.session, chain_id, data.restaurant_id, p.user.id)


@router.post("/chains/{chain_id}/merge", response_model=ChainDetail)
async def merge(chain_id: UUID, data: MergeIn, p: Principal = Depends(super_admin)):
    """Chain Version: fold another chain into this one; the source is archived with its history."""
    return await chain_service.merge(p.session, chain_id, data.source_chain_id, p.user.id)


@router.post("/chains/{chain_id}/master/password", response_model=MasterCredentials)
async def reset_master_password(chain_id: UUID, p: Principal = Depends(super_admin)):
    """Generate a new password for the chain's master owner. Shown once, in this response."""
    return await chain_service.reset_master_password(p.session, chain_id, p.user.id)


@router.get("/chains/{chain_id}/ownership", response_model=OwnershipOut)
async def ownership(chain_id: UUID, p: Principal = Depends(super_admin)):
    """Allocation matrix: the master owner, the sub-owners and which one every outlet answers to."""
    return await ownership_service.ownership(p.session, chain_id)


@router.post("/chains/{chain_id}/sub-owners", response_model=OwnershipOut, status_code=201)
async def add_sub_owner(chain_id: UUID, data: SubOwnerCreate, p: Principal = Depends(super_admin)):
    return await ownership_service.add_sub_owner(p.session, chain_id, data, p.user.id)


@router.patch("/chains/{chain_id}/sub-owners/{sub_owner_id}", response_model=OwnershipOut)
async def update_sub_owner(chain_id: UUID, sub_owner_id: UUID, data: SubOwnerUpdate,
                           p: Principal = Depends(super_admin)):
    return await ownership_service.update_sub_owner(p.session, chain_id, sub_owner_id, data, p.user.id)


@router.delete("/chains/{chain_id}/sub-owners/{sub_owner_id}", response_model=OwnershipOut)
async def remove_sub_owner(chain_id: UUID, sub_owner_id: UUID, p: Principal = Depends(super_admin)):
    return await ownership_service.remove_sub_owner(p.session, chain_id, sub_owner_id, p.user.id)


@router.put("/chains/{chain_id}/scopes", response_model=OwnershipOut)
async def assign_outlets(chain_id: UUID, data: AssignmentsIn, p: Principal = Depends(super_admin)):
    """Re-scope outlets (live or pending) between sub-owners and the master owner, in one transaction."""
    return await ownership_service.assign(p.session, chain_id, data.assignments, p.user.id)


@router.get("/chains/{chain_id}/governance", response_model=GovernanceOut)
async def governance(chain_id: UUID, p: Principal = Depends(super_admin)):
    """Outlet status, subscription, staff logins, last sale: governance only, no financial figures."""
    return await chain_service.governance(p.session, chain_id)


# ---------- Independent Venues ----------

@router.get("/independents", response_model=list[IndependentOut])
async def list_independents(p: Principal = Depends(super_admin)):
    return await chain_service.list_independents(p.session)


@router.post("/independents", response_model=IndependentOut, status_code=201)
async def create_independent(data: IndependentCreate, p: Principal = Depends(super_admin)):
    """Single-entity restaurant: one venue, one owner, direct settlement. No chain fields accepted."""
    return await chain_service.create_independent(p.session, data, p.user.id)


@router.patch("/independents/{restaurant_id}", response_model=IndependentOut)
async def update_independent(restaurant_id: UUID, data: IndependentUpdate, p: Principal = Depends(super_admin)):
    return await chain_service.update_independent(p.session, restaurant_id, data, p.user.id)


# ---------- guarded purge (hard delete): stopped tenant + fresh bills export + typed confirmation ----------

def _zip(name: str, data: bytes) -> Response:
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/restaurants/{restaurant_id}/export.zip")
async def export_restaurant(restaurant_id: UUID, p: Principal = Depends(super_admin)):
    """Every bill of the restaurant as CSV (bills.csv + bill_lines.csv). Required within 24 h before a purge."""
    return _zip(*await purge_service.export_restaurant(p.session, p.user.id, restaurant_id))


@router.get("/chains/{chain_id}/export.zip")
async def export_chain(chain_id: UUID, p: Principal = Depends(super_admin)):
    return _zip(*await purge_service.export_chain(p.session, p.user.id, chain_id))


@router.post("/restaurants/{restaurant_id}/purge", response_model=PurgeOut)
async def purge_restaurant(restaurant_id: UUID, data: PurgeIn, p: Principal = Depends(super_admin)):
    """Permanently delete a force-stopped outlet or independent venue and all of its data."""
    return await purge_service.purge_restaurant(p.session, p.user.id, restaurant_id, data.confirm)


@router.post("/chains/{chain_id}/purge", response_model=PurgeOut)
async def purge_chain(chain_id: UUID, data: PurgeIn, p: Principal = Depends(super_admin)):
    """Permanently delete a force-stopped chain: every outlet and all of their data."""
    return await purge_service.purge_chain(p.session, p.user.id, chain_id, data.confirm)
