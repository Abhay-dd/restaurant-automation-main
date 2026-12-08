from datetime import date
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from app.deps import Principal, require_roles
from app.models import Role
from app.schemas.marketing import CampaignIn, CampaignOut, CohortsOut, ThresholdIn
from app.services import campaign_service

# CRM cohorts: Owner + Manager read; Manager sets the threshold and runs campaigns (blueprint v3 §4).
router = APIRouter(tags=["marketing"])
readers = require_roles(Role.owner, Role.manager)
manager = require_roles(Role.manager)


@router.get("/crm/cohorts", response_model=CohortsOut)
async def cohorts(
    start: date | None = None, end: date | None = None,
    frequent_min: int | None = Query(default=None, ge=2, le=100),
    p: Principal = Depends(readers),
):
    """Grouped customers for the period (default: this month): count, revenue and average per cohort."""
    return await campaign_service.cohorts(p, start, end, frequent_min)


@router.put("/crm/settings", status_code=204)
async def set_threshold(data: ThresholdIn, p: Principal = Depends(manager)):
    await campaign_service.set_threshold(p, data.frequent_min)


@router.get("/campaigns", response_model=list[CampaignOut])
async def list_campaigns(p: Principal = Depends(readers)):
    return await campaign_service.list_campaigns(p)


@router.post("/campaigns", response_model=CampaignOut, status_code=201)
async def create_campaign(data: CampaignIn, p: Principal = Depends(manager)):
    """Saves a draft and shows how many customers it can reach."""
    return await campaign_service.create_campaign(p, data)


@router.get("/campaigns/{campaign_id}", response_model=CampaignOut)
async def get_campaign(campaign_id: UUID, p: Principal = Depends(readers)):
    return await campaign_service.get_campaign(p, campaign_id)


@router.post("/campaigns/{campaign_id}/send", response_model=CampaignOut)
async def send_campaign(campaign_id: UUID, background: BackgroundTasks, p: Principal = Depends(manager)):
    """Queues the messages and sends them after the response (consent, quiet hours and 7-day cap enforced)."""
    out, message_ids = await campaign_service.start_campaign(p, campaign_id)
    background.add_task(campaign_service.dispatch, campaign_id, message_ids)
    return out
