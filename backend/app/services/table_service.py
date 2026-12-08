"""Tables and QR codes (blueprint §8). Every query is scoped to principal.restaurant_id."""
import io
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.deps import Principal
from app.errors import AppError, not_found
from app.models import DiningTable, new_table_token
from app.schemas.tables import TableBulkCreate, TableCreate, TableUpdate
from app.services.common import conflict_from
from app.utils.urls import public_app_url

MAX_TABLES = 200


def table_url(slug: str, token: str) -> str:
    return f"{public_app_url()}/r/{slug}/t/{token}"


def table_out(p: Principal, t: DiningTable) -> dict:
    return {
        "id": t.id,
        "number": t.number,
        "label": t.label,
        "active": t.active,
        "url": table_url(p.restaurant.slug, t.public_token),
    }


async def _commit(p: Principal) -> None:
    try:
        await p.session.commit()
    except IntegrityError as exc:
        await p.session.rollback()
        raise conflict_from(exc) from None


async def _table(p: Principal, table_id: UUID) -> DiningTable:
    t = await p.session.scalar(
        select(DiningTable).where(DiningTable.id == table_id, DiningTable.restaurant_id == p.restaurant_id)
    )
    if not t:
        raise not_found("Table")
    return t


async def _count(p: Principal) -> int:
    return await p.session.scalar(
        select(func.count()).select_from(DiningTable).where(DiningTable.restaurant_id == p.restaurant_id)
    )


async def list_tables(p: Principal) -> list[dict]:
    rows = await p.session.scalars(
        select(DiningTable).where(DiningTable.restaurant_id == p.restaurant_id).order_by(DiningTable.number)
    )
    return [table_out(p, t) for t in rows]


async def create_table(p: Principal, data: TableCreate) -> dict:
    if await _count(p) >= MAX_TABLES:
        raise AppError(422, "LIMIT_REACHED", f"A restaurant can have at most {MAX_TABLES} tables")
    t = DiningTable(restaurant_id=p.restaurant_id, number=data.number, label=data.label or f"T{data.number}")
    p.session.add(t)
    await _commit(p)
    return table_out(p, t)


async def create_tables_bulk(p: Principal, data: TableBulkCreate) -> list[dict]:
    existing = await _count(p)
    if existing + data.count > MAX_TABLES:
        raise AppError(422, "LIMIT_REACHED", f"A restaurant can have at most {MAX_TABLES} tables")
    highest = await p.session.scalar(
        select(func.coalesce(func.max(DiningTable.number), 0)).where(DiningTable.restaurant_id == p.restaurant_id)
    )
    created = [
        DiningTable(restaurant_id=p.restaurant_id, number=n, label=f"T{n}")
        for n in range(highest + 1, highest + 1 + data.count)
    ]
    p.session.add_all(created)
    await _commit(p)
    return [table_out(p, t) for t in created]


async def update_table(p: Principal, table_id: UUID, data: TableUpdate) -> dict:
    t = await _table(p, table_id)
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(t, key, value)
    await _commit(p)
    return table_out(p, t)


async def regenerate_token(p: Principal, table_id: UUID) -> dict:
    """Invalidates the old printed QR code (use it if a QR is abused)."""
    t = await _table(p, table_id)
    t.public_token = new_table_token()
    await _commit(p)
    return table_out(p, t)


# ---------- QR images ----------

def _qr(url: str):
    import segno  # imported on first QR download only

    return segno.make(url, error="m", micro=False)


def qr_svg(url: str, label: str) -> bytes:
    """Scalable QR with the table label printed under it."""
    qr = _qr(url)
    scale, border = 10, 4
    size = (qr.symbol_size(scale=1, border=border)[0]) * scale
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=scale, border=border, xmldecl=False, svgns=True, dark="#000", light="#fff")
    inner = buf.getvalue().decode()
    text_h = 60
    label_safe = label.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size + text_h}" '
        f'viewBox="0 0 {size} {size + text_h}">'
        f'<rect width="100%" height="100%" fill="#fff"/>{inner}'
        f'<text x="{size / 2}" y="{size + text_h / 2 + 8}" font-family="Arial, Helvetica, sans-serif" '
        f'font-size="36" font-weight="bold" text-anchor="middle">{label_safe}</text></svg>'
    )
    return svg.encode()


def qr_png(url: str, label: str) -> bytes:
    """Print-ready PNG with the table label printed under the code."""
    from PIL import Image, ImageDraw, ImageFont

    buf = io.BytesIO()
    _qr(url).save(buf, kind="png", scale=12, border=4)
    code = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    text_h = 90
    canvas = Image.new("RGB", (code.width, code.height + text_h), "white")
    canvas.paste(code, (0, 0))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=56)
    box = draw.textbbox((0, 0), label, font=font)
    x = (code.width - (box[2] - box[0])) / 2
    draw.text((x, code.height + (text_h - (box[3] - box[1])) / 2 - box[1]), label, fill="black", font=font)
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


async def qr_image(p: Principal, table_id: UUID, fmt: str) -> tuple[bytes, str, str]:
    t = await _table(p, table_id)
    url = table_url(p.restaurant.slug, t.public_token)
    if fmt == "svg":
        return qr_svg(url, t.label), "image/svg+xml", f"{p.restaurant.slug}-{t.label}.svg"
    return qr_png(url, t.label), "image/png", f"{p.restaurant.slug}-{t.label}.png"
