"""Money is integer paise inside the system and rupees at the edges (hard rule 2). Never float."""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MAX_PRICE_PAISE = 10_000_000  # ₹1,00,000 per item: a sanity cap against typos


def amount_to_paise(value: Decimal | int | str, *, allow_zero: bool = False, max_paise: int = 10_000_000_000) -> int:
    """'180', 180, '180.5', Decimal('180.50') -> 18050. More than 2 decimal places is rejected."""
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Not a valid amount") from exc
    if not amount.is_finite():
        raise ValueError("Not a valid amount")
    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Use at most 2 decimal places")
    paise = int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if paise < 0 or (paise == 0 and not allow_zero) or paise > max_paise:
        raise ValueError("Amount is out of range")
    return paise


def rupees_to_paise(value: Decimal | int | str) -> int:
    """Dish prices: ₹0.01 to ₹1,00,000."""
    try:
        return amount_to_paise(value, max_paise=MAX_PRICE_PAISE)
    except ValueError as exc:
        if "decimal" in str(exc) or "valid" in str(exc):
            raise
        raise ValueError("Price must be between ₹0.01 and ₹1,00,000") from None


def paise_to_rupees(paise: int) -> str:
    """18050 -> '180.50' (a string, so JSON never carries a float)."""
    return f"{Decimal(paise) / 100:.2f}"
