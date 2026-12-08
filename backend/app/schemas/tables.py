from uuid import UUID

from pydantic import Field, StrictBool

from app.schemas.common import Out, Strict


class TableCreate(Strict):
    number: int = Field(gt=0, le=10_000)
    label: str | None = Field(default=None, min_length=1, max_length=20, description="defaults to T<number>")


class TableBulkCreate(Strict):
    count: int = Field(gt=0, le=200, description="adds this many tables after the highest existing number")


class TableUpdate(Strict):
    label: str | None = Field(default=None, min_length=1, max_length=20)
    active: StrictBool | None = None


class TableOut(Out):
    id: UUID
    number: int
    label: str
    active: bool
    url: str  # what the QR code opens


class PublicTableOut(Out):
    restaurant_name: str
    restaurant_slug: str
    table_label: str
    table_number: int


class PublicDish(Out):
    id: UUID
    name: str
    description: str | None
    price: str
    portions: dict[str, str] = {}
    image_url: str | None = None
    sold_out_portions: list[str] = []
    veg: bool
    sold_out: bool


class PublicCategory(Out):
    id: UUID
    name: str
    dishes: list[PublicDish]


class PublicMenuOut(Out):
    restaurant_name: str
    currency: str
    categories: list[PublicCategory]
