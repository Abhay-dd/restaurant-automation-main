from datetime import date
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Response

from app.deps import Principal, require_roles
from app.models import Role
from app.schemas.billing import BillCreate, BillOut, BillVoid, ShiftTotals, WhatsAppResult
from app.schemas.whatsapp import BillMessageOut, WhatsAppSendingStatus
from app.services import billing_service, engagement_service, whatsapp_config_service

# Blueprint §3.3: Cashier creates and finalizes; Manager too; Owner reads; void is Manager/Owner (decision 4).
router = APIRouter(prefix="/bills", tags=["billing"])
billers = require_roles(Role.cashier, Role.manager)
readers = require_roles(Role.cashier, Role.manager, Role.owner)
voiders = require_roles(Role.manager, Role.owner)


@router.post("", response_model=BillOut, status_code=201)
async def create_bill(
    data: BillCreate, response: Response, background: BackgroundTasks, p: Principal = Depends(billers)
):
    """Finalize a sale: bill number, orders paid, stock deduction, CRM capture. The WhatsApp PDF is sent AFTER
    the response, so it can never slow down or undo the payment. Same idempotency key -> same bill (200)."""
    bill, created = await billing_service.create_bill(p, data)
    if not created:
        response.status_code = 200
    elif bill["customer_phone"]:
        background.add_task(billing_service.send_bill_whatsapp, bill["id"])
        background.add_task(engagement_service.after_sale, bill["id"])  # review request, loyalty tier
    return bill


@router.get("", response_model=list[BillOut])
async def list_bills(day: date | None = None, p: Principal = Depends(readers)):
    return await billing_service.list_bills(p, day)


@router.get("/summary", response_model=ShiftTotals)
async def shift_totals(day: date | None = None, p: Principal = Depends(readers)):
    return await billing_service.shift_totals(p, day)


@router.get("/whatsapp-feed", response_model=list[BillMessageOut])
async def whatsapp_feed(day: date | None = None, p: Principal = Depends(billers)):
    """Cashier interface: today's automated WhatsApp bills with live delivery status (from Meta webhooks).
    Bill messages only; campaigns and staff directives never appear here."""
    return await billing_service.whatsapp_feed(p, day)


@router.get("/whatsapp-status", response_model=WhatsAppSendingStatus)
async def whatsapp_status(p: Principal = Depends(billers)):
    """Can bills be sent on WhatsApp right now? No: the bill screen switches to printing the receipt."""
    return await whatsapp_config_service.sending_status(p)


@router.get("/{bill_id}/receipt.pdf")
async def receipt_pdf(bill_id: UUID, p: Principal = Depends(billers)):
    """Print-ready 80 mm receipt (fixed layout, monochrome PDF). Built from the saved bill, never from input."""
    body, filename = await billing_service.receipt_pdf(p, bill_id)
    return Response(body, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="{filename}"', "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff"})


@router.get("/{bill_id}", response_model=BillOut)
async def get_bill(bill_id: UUID, p: Principal = Depends(readers)):
    return await billing_service.get_bill(p, bill_id)


@router.post("/{bill_id}/send-whatsapp", response_model=WhatsAppResult)
async def send_whatsapp(bill_id: UUID, p: Principal = Depends(readers)):
    """Retry button: sends the bill PDF again and returns the outcome."""
    return await billing_service.resend_whatsapp(p, bill_id)


@router.post("/{bill_id}/void", response_model=BillOut)
async def void_bill(bill_id: UUID, data: BillVoid, p: Principal = Depends(voiders)):
    return await billing_service.void_bill(p, bill_id, data.reason)
