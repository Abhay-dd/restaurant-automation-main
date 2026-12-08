"""Reviews (Module 3), loyalty tiers (Module 4), data hygiene (Module 5). Settings and purge: manager."""
from fastapi import APIRouter, Depends

from app.deps import Principal, require_roles
from app.models import Role
from app.schemas.engagement import CrmSettingsIn, CrmSettingsOut, HygieneOut, LoyaltyOut, PurgeIn, PurgeOut, SweepOut
from app.services import engagement_service

router = APIRouter(tags=["engagement"])
manager = require_roles(Role.manager)
readers = require_roles(Role.manager, Role.owner)


@router.get("/crm/engagement", response_model=CrmSettingsOut)
async def get_settings(p: Principal = Depends(readers)):
    return await engagement_service.settings_out(p)


@router.put("/crm/engagement", response_model=CrmSettingsOut)
async def put_settings(data: CrmSettingsIn, p: Principal = Depends(manager)):
    """Review link + message, loyalty tiers + rewards, retention window + sweep frequency."""
    return await engagement_service.update_settings(p, data)


@router.get("/crm/loyalty", response_model=LoyaltyOut)
async def loyalty(p: Principal = Depends(readers)):
    return await engagement_service.loyalty_overview(p)


@router.get("/crm/hygiene", response_model=HygieneOut)
async def hygiene(p: Principal = Depends(manager)):
    return await engagement_service.hygiene_overview(p)


@router.post("/crm/hygiene/sweep", response_model=SweepOut)
async def sweep_now(p: Principal = Depends(manager)):
    return await engagement_service.run_sweep(p)


@router.post("/crm/hygiene/purge", response_model=PurgeOut)
async def purge(data: PurgeIn, p: Principal = Depends(manager)):
    """Cascade erase of the chosen (or all flagged) customer profiles. Bills stay, without phone or name."""
    return await engagement_service.purge(p, data.customer_ids, data.all_flagged)
