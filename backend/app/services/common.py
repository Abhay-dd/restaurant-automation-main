from sqlalchemy.exc import IntegrityError

from app.errors import AppError
from app.utils.phone import normalize_phone

# Unique constraint name -> (error code, message)
CONSTRAINT_ERRORS = {
    "uq_membership_restaurant_username": ("USERNAME_TAKEN", "That username is already used in this restaurant"),
    "users_email_key": ("EMAIL_TAKEN", "That email is already registered"),
    "restaurants_slug_key": ("SLUG_TAKEN", "That restaurant code is already taken"),
    "uq_membership_user_restaurant": ("ALREADY_MEMBER", "This person already works at this restaurant"),
    "uq_category_restaurant_name": ("CATEGORY_EXISTS", "A category with that name already exists"),
    "uq_dish_restaurant_name": ("DISH_EXISTS", "A dish with that name already exists"),
    "uq_table_restaurant_number": ("TABLE_NUMBER_TAKEN", "A table with that number already exists"),
    "uq_table_restaurant_label": ("TABLE_LABEL_TAKEN", "A table with that label already exists"),
    "uq_ingredient_restaurant_name": ("INGREDIENT_EXISTS", "An ingredient with that name already exists"),
}


def conflict_from(exc: IntegrityError) -> AppError:
    text = str(exc.orig)
    for name, (code, message) in CONSTRAINT_ERRORS.items():
        if name in text:
            return AppError(409, code, message)
    return AppError(409, "CONFLICT", "This conflicts with existing data")


def clean_phone(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    phone = normalize_phone(value)
    if not phone:
        raise AppError(422, "INVALID_PHONE", "Phone must be a valid 10-digit Indian mobile number")
    return phone
