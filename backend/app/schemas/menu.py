from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictBool, field_validator

from app.schemas.common import Out, Strict
from app.utils.money import rupees_to_paise

NAME = Field(min_length=1, max_length=120)
# An uploaded photo (/api/v1/public/media/<id>) or an external http(s) image link (e.g. copied from Google Images
# with "Copy image address").
IMAGE_URL_PATTERN = r"^(https?://[^\s<>\"']+|/api/v1/public/media/[0-9a-f-]{36})$"


class Price(Strict):
    """Accepts rupees (e.g. 180 or "180.50"); converted to integer paise on the way in."""

    price: Decimal = Field(description="rupees, at most 2 decimal places")

    @field_validator("price")
    @classmethod
    def _valid(cls, v: Decimal) -> Decimal:
        rupees_to_paise(v)  # raises ValueError with a clear message
        return v


class CategoryCreate(Strict):
    name: str = Field(min_length=1, max_length=80)
    sort_order: int = Field(default=0, ge=0, le=10_000)


class CategoryUpdate(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    sort_order: int | None = Field(default=None, ge=0, le=10_000)
    archived: StrictBool | None = None


class CategoryOut(Out):
    id: UUID
    name: str
    sort_order: int
    archived: bool


def _check_price(v: Decimal | None) -> Decimal | None:
    if v is not None:
        rupees_to_paise(v)
    return v


class DishCreate(Price):
    name: str = NAME
    price_half: Decimal | None = Field(default=None, description="Half portion, rupees (optional)")
    price_quarter: Decimal | None = Field(default=None, description="Quarter portion, rupees (optional)")

    _portions = field_validator("price_half", "price_quarter")(classmethod(lambda cls, v: _check_price(v)))
    category_id: UUID
    description: str | None = Field(default=None, max_length=300)
    veg: StrictBool = False
    available: StrictBool = True
    sort_order: int = Field(default=0, ge=0, le=10_000)
    image_url: str | None = Field(default=None, max_length=500, pattern=IMAGE_URL_PATTERN)


class DishUpdate(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category_id: UUID | None = None
    description: str | None = Field(default=None, max_length=300)
    price: Decimal | None = None
    price_half: Decimal | None = None  # send null to stop selling the half portion
    price_quarter: Decimal | None = None
    veg: StrictBool | None = None
    available: StrictBool | None = None
    archived: StrictBool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10_000)
    image_url: str | None = Field(default=None, max_length=500, pattern=IMAGE_URL_PATTERN)  # null removes it

    @field_validator("price", "price_half", "price_quarter")
    @classmethod
    def _valid(cls, v: Decimal | None) -> Decimal | None:
        return _check_price(v)


class AvailabilityUpdate(Strict):
    """Without `portion`: the whole dish. With `portion`: only that size (e.g. Half out, Full still sold)."""

    available: StrictBool
    portion: Literal["quarter", "half", "full"] | None = None


class DishOut(Out):
    id: UUID
    category_id: UUID
    name: str
    description: str | None
    price: str  # rupees, e.g. "180.00" (Full portion)
    price_paise: int
    price_half: str | None = None
    price_quarter: str | None = None
    veg: bool
    available: bool
    sold_out_portions: list[str] = []
    orderable_portions: list[str] = []  # sizes on sale right now (empty = the dish cannot be ordered)
    archived: bool
    sort_order: int
    image_url: str | None = None


class CategoryOrder(Strict):
    """Drag-and-drop: the categories in their new order (index = position)."""

    ids: list[UUID] = Field(min_length=1, max_length=100)


class DishOrder(Strict):
    """Drag-and-drop: the dishes of one category in their new order. A dish dragged in from another category
    moves to this one."""

    category_id: UUID
    ids: list[UUID] = Field(min_length=1, max_length=500)


class MediaOut(Out):
    id: UUID
    url: str
    width: int
    height: int
    size_bytes: int


class SampleMenuResult(Out):
    categories_created: int
    dishes_created: int
    dishes_skipped: int
