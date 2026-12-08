from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.deps import Principal, require_roles
from app.models import Role
from app.schemas.menu import (
    AvailabilityUpdate,
    CategoryCreate,
    CategoryOrder,
    CategoryOut,
    CategoryUpdate,
    DishCreate,
    DishOrder,
    DishOut,
    DishUpdate,
    MediaOut,
    SampleMenuResult,
)
from app.services import menu_service

# Blueprint §3.3: everyone on staff reads the menu; the Manager edits it; Manager and Kitchen mark sold out.
router = APIRouter(prefix="/menu", tags=["menu"])
any_staff = require_roles(*Role)
manager = require_roles(Role.manager)
availability = require_roles(Role.manager, Role.kitchen)


@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(include_archived: bool = False, p: Principal = Depends(any_staff)):
    return await menu_service.list_categories(p, include_archived)


@router.post("/categories", response_model=CategoryOut, status_code=201)
async def create_category(data: CategoryCreate, p: Principal = Depends(manager)):
    return await menu_service.create_category(p, data)


@router.put("/categories/order", response_model=list[CategoryOut])
async def reorder_categories(data: CategoryOrder, p: Principal = Depends(manager)):
    """Drag-and-drop: saves the new category order; every screen and the guest menu follow it."""
    return await menu_service.reorder_categories(p, data)


@router.put("/dishes/order", response_model=list[DishOut])
async def reorder_dishes(data: DishOrder, p: Principal = Depends(manager)):
    """Drag-and-drop: the dishes of one category in their new order (moves dishes dragged from elsewhere)."""
    return await menu_service.reorder_dishes(p, data)


@router.post("/images", response_model=MediaOut, status_code=201)
async def upload_image(request: Request, p: Principal = Depends(manager)):
    """Dish photo upload: send the file itself as the request body (JPG, PNG or WebP, at most 5 MB).
    Returns the url to put in the dish's image_url."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > menu_service.MAX_UPLOAD_BYTES:
            break  # stop reading; the service answers 413
    return await menu_service.upload_image(p, bytes(body))


@router.patch("/categories/{category_id}", response_model=CategoryOut)
async def update_category(category_id: UUID, data: CategoryUpdate, p: Principal = Depends(manager)):
    return await menu_service.update_category(p, category_id, data)


@router.get("/dishes", response_model=list[DishOut])
async def list_dishes(include_archived: bool = False, p: Principal = Depends(any_staff)):
    return await menu_service.list_dishes(p, include_archived)


@router.post("/dishes", response_model=DishOut, status_code=201)
async def create_dish(data: DishCreate, p: Principal = Depends(manager)):
    return await menu_service.create_dish(p, data)


@router.patch("/dishes/{dish_id}", response_model=DishOut)
async def update_dish(dish_id: UUID, data: DishUpdate, p: Principal = Depends(manager)):
    return await menu_service.update_dish(p, dish_id, data)


@router.patch("/dishes/{dish_id}/availability", response_model=DishOut)
async def set_availability(dish_id: UUID, data: AvailabilityUpdate, p: Principal = Depends(availability)):
    return await menu_service.set_availability(p, dish_id, data.available, data.portion)


@router.post("/sample", response_model=SampleMenuResult)
async def load_sample_menu(p: Principal = Depends(manager)):
    """Loads the blueprint §9.1 five-dish menu. Safe to run twice: existing dishes are skipped."""
    return await menu_service.load_sample_menu(p)
