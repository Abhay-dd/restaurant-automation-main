from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.deps import Principal, require_roles
from app.models import Role
from app.schemas.inventory import (
    IngredientCreate,
    IngredientOut,
    IngredientUpdate,
    MovementOut,
    RecipeIn,
    RecipeOut,
    SampleInventoryResult,
    StockEntry,
)
from app.services import inventory_service

# Blueprint §3.3: Manager R C U, Owner and Kitchen read.
router = APIRouter(tags=["inventory"])
readers = require_roles(Role.manager, Role.owner, Role.kitchen)
manager = require_roles(Role.manager)


@router.get("/ingredients", response_model=list[IngredientOut])
async def list_ingredients(include_archived: bool = False, p: Principal = Depends(readers)):
    return await inventory_service.list_ingredients(p, include_archived)


@router.post("/ingredients", response_model=IngredientOut, status_code=201)
async def create_ingredient(data: IngredientCreate, p: Principal = Depends(manager)):
    return await inventory_service.create_ingredient(p, data)


@router.patch("/ingredients/{ingredient_id}", response_model=IngredientOut)
async def update_ingredient(ingredient_id: UUID, data: IngredientUpdate, p: Principal = Depends(manager)):
    return await inventory_service.update_ingredient(p, ingredient_id, data)


@router.post("/stock/rebuild")
async def rebuild_stock(p: Principal = Depends(manager)):
    """Recompute cached stock from the ledger (hard rule 6)."""
    return {"corrected": await inventory_service.rebuild_stock(p)}


@router.post("/stock/{kind}", response_model=IngredientOut)
async def stock_entry(kind: Literal["purchase", "waste", "count"], data: StockEntry, p: Principal = Depends(manager)):
    """purchase adds, waste removes, count sets the physical count. Each writes one ledger row."""
    return await inventory_service.stock_entry(p, kind, data)


@router.get("/stock/movements", response_model=list[MovementOut])
async def list_movements(
    ingredient_id: UUID | None = None, limit: int = Query(100, ge=1, le=1000), p: Principal = Depends(readers)
):
    return await inventory_service.list_movements(p, ingredient_id, limit)


@router.get("/recipes", response_model=list[RecipeOut])
async def list_recipes(p: Principal = Depends(readers)):
    return await inventory_service.list_recipes(p)


@router.post("/recipes/sample", response_model=SampleInventoryResult)
async def load_sample_recipes(p: Principal = Depends(manager)):
    """Blueprint §9.2 ingredients + §9.1 recipes for the sample dishes. Never overwrites a recipe."""
    return await inventory_service.load_sample_recipes(p)


@router.get("/recipes/{dish_id}", response_model=RecipeOut)
async def get_recipe(dish_id: UUID, p: Principal = Depends(readers)):
    return await inventory_service.get_recipe(p, dish_id)


@router.put("/recipes/{dish_id}", response_model=RecipeOut)
async def put_recipe(dish_id: UUID, data: RecipeIn, p: Principal = Depends(manager)):
    return await inventory_service.put_recipe(p, dish_id, data)
