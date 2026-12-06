import re

_INDIAN_MOBILE = re.compile(r"^[6-9]\d{9}$")


def normalize_phone(value: str | None) -> str | None:
    """Return a 10-digit Indian mobile number, or None if the value is not one.

    Accepts optional +91 / 91 / 0 prefixes and spaces or dashes.
    """
    if not value:
        return None
    digits = re.sub(r"[\s\-()]", "", value)
    if digits.startswith("+91"):
        digits = digits[3:]
    elif digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    return digits if _INDIAN_MOBILE.match(digits) else None
