"""Nutrition analytics API endpoints - Food Frequency Dashboard."""

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware.auth import get_current_user
from app.models import FoodDiary, FoodItem, FoodMeal, User

router = APIRouter()


@router.get("/frequency/top-foods")
async def get_top_foods(
    days: int = Query(30, ge=7, le=365, description="Days to analyze"),
    limit: int = Query(20, ge=5, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get most frequently eaten foods.

    Returns foods ranked by how often they appear in the user's diet.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Join through meals to get items with diary dates
    result = await db.execute(
        select(
            FoodItem.name,
            FoodItem.brand,
            func.count(FoodItem.id).label("times_eaten"),
            func.avg(FoodItem.calories).label("avg_calories"),
            func.avg(FoodItem.protein).label("avg_protein"),
            func.avg(FoodItem.carbohydrates).label("avg_carbs"),
            func.avg(FoodItem.fat).label("avg_fat"),
            func.sum(FoodItem.calories).label("total_calories"),
        )
        .join(FoodMeal, FoodItem.meal_id == FoodMeal.id)
        .join(FoodDiary, FoodMeal.diary_id == FoodDiary.id)
        .where(
            and_(
                FoodDiary.user_id == current_user.id,
                FoodDiary.date >= cutoff,
            )
        )
        .group_by(FoodItem.name, FoodItem.brand)
        .order_by(func.count(FoodItem.id).desc())
        .limit(limit)
    )
    foods = result.all()

    return {
        "period_days": days,
        "top_foods": [
            {
                "name": f.name,
                "brand": f.brand,
                "times_eaten": f.times_eaten,
                "avg_calories": round(f.avg_calories, 0) if f.avg_calories else 0,
                "avg_protein": round(f.avg_protein, 1) if f.avg_protein else 0,
                "avg_carbs": round(f.avg_carbs, 1) if f.avg_carbs else 0,
                "avg_fat": round(f.avg_fat, 1) if f.avg_fat else 0,
                "total_calories": round(f.total_calories, 0) if f.total_calories else 0,
            }
            for f in foods
        ],
        "total_unique_foods": len(foods),
    }


@router.get("/frequency/by-meal")
async def get_foods_by_meal(
    meal_type: Optional[str] = Query(None, description="Filter by meal: Breakfast, Lunch, Dinner"),
    days: int = Query(30, ge=7, le=365),
    limit: int = Query(10, ge=5, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get food frequency breakdown by meal type.

    Shows what foods are most commonly eaten at each meal.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    query = (
        select(
            FoodMeal.meal_name,
            FoodItem.name,
            func.count(FoodItem.id).label("times_eaten"),
            func.avg(FoodItem.calories).label("avg_calories"),
        )
        .join(FoodMeal, FoodItem.meal_id == FoodMeal.id)
        .join(FoodDiary, FoodMeal.diary_id == FoodDiary.id)
        .where(
            and_(
                FoodDiary.user_id == current_user.id,
                FoodDiary.date >= cutoff,
            )
        )
    )

    if meal_type:
        query = query.where(FoodMeal.meal_name.ilike(f"%{meal_type}%"))

    query = query.group_by(FoodMeal.meal_name, FoodItem.name).order_by(
        FoodMeal.meal_name, func.count(FoodItem.id).desc()
    )

    result = await db.execute(query)
    foods = result.all()

    # Group by meal
    meals_dict = {}
    for f in foods:
        meal = f.meal_name
        if meal not in meals_dict:
            meals_dict[meal] = []
        if len(meals_dict[meal]) < limit:
            meals_dict[meal].append(
                {
                    "name": f.name,
                    "times_eaten": f.times_eaten,
                    "avg_calories": round(f.avg_calories, 0) if f.avg_calories else 0,
                }
            )

    return {
        "period_days": days,
        "by_meal": meals_dict,
    }


@router.get("/frequency/brands")
async def get_top_brands(
    days: int = Query(30, ge=7, le=365),
    limit: int = Query(15, ge=5, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get most frequently used food brands.

    Helps identify reliance on processed/branded foods vs whole foods.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    result = await db.execute(
        select(
            FoodItem.brand,
            func.count(FoodItem.id).label("times_eaten"),
            func.sum(FoodItem.calories).label("total_calories"),
            func.avg(FoodItem.protein).label("avg_protein"),
        )
        .join(FoodMeal, FoodItem.meal_id == FoodMeal.id)
        .join(FoodDiary, FoodMeal.diary_id == FoodDiary.id)
        .where(
            and_(
                FoodDiary.user_id == current_user.id,
                FoodDiary.date >= cutoff,
                FoodItem.brand.isnot(None),
                FoodItem.brand != "",
            )
        )
        .group_by(FoodItem.brand)
        .order_by(func.count(FoodItem.id).desc())
        .limit(limit)
    )
    brands = result.all()

    # Also get count of items without brand (whole foods)
    unbranded_result = await db.execute(
        select(func.count(FoodItem.id))
        .join(FoodMeal, FoodItem.meal_id == FoodMeal.id)
        .join(FoodDiary, FoodMeal.diary_id == FoodDiary.id)
        .where(
            and_(
                FoodDiary.user_id == current_user.id,
                FoodDiary.date >= cutoff,
                (FoodItem.brand.is_(None) | (FoodItem.brand == "")),
            )
        )
    )
    unbranded_count = unbranded_result.scalar() or 0

    total_items_result = await db.execute(
        select(func.count(FoodItem.id))
        .join(FoodMeal, FoodItem.meal_id == FoodMeal.id)
        .join(FoodDiary, FoodMeal.diary_id == FoodDiary.id)
        .where(
            and_(
                FoodDiary.user_id == current_user.id,
                FoodDiary.date >= cutoff,
            )
        )
    )
    total_items = total_items_result.scalar() or 1

    branded_count = total_items - unbranded_count

    return {
        "period_days": days,
        "summary": {
            "total_food_items": total_items,
            "branded_items": branded_count,
            "unbranded_items": unbranded_count,
            "branded_percentage": round(branded_count / total_items * 100, 1),
        },
        "top_brands": [
            {
                "brand": b.brand,
                "times_eaten": b.times_eaten,
                "total_calories": round(b.total_calories, 0) if b.total_calories else 0,
                "avg_protein": round(b.avg_protein, 1) if b.avg_protein else 0,
            }
            for b in brands
        ],
    }


@router.get("/frequency/diversity")
async def get_food_diversity(
    days: int = Query(30, ge=7, le=365),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Calculate food diversity score.

    Higher diversity = more varied diet. Measures unique foods per week.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Get unique foods count
    unique_result = await db.execute(
        select(func.count(func.distinct(FoodItem.name)))
        .join(FoodMeal, FoodItem.meal_id == FoodMeal.id)
        .join(FoodDiary, FoodMeal.diary_id == FoodDiary.id)
        .where(
            and_(
                FoodDiary.user_id == current_user.id,
                FoodDiary.date >= cutoff,
            )
        )
    )
    unique_foods = unique_result.scalar() or 0

    # Get total food entries
    total_result = await db.execute(
        select(func.count(FoodItem.id))
        .join(FoodMeal, FoodItem.meal_id == FoodMeal.id)
        .join(FoodDiary, FoodMeal.diary_id == FoodDiary.id)
        .where(
            and_(
                FoodDiary.user_id == current_user.id,
                FoodDiary.date >= cutoff,
            )
        )
    )
    total_entries = total_result.scalar() or 1

    # Get days with entries
    days_result = await db.execute(
        select(func.count(func.distinct(func.date(FoodDiary.date)))).where(
            and_(
                FoodDiary.user_id == current_user.id,
                FoodDiary.date >= cutoff,
            )
        )
    )
    days_tracked = days_result.scalar() or 1

    # Calculate diversity metrics
    unique_per_day = unique_foods / days_tracked if days_tracked > 0 else 0
    repetition_rate = (
        (total_entries - unique_foods) / total_entries * 100 if total_entries > 0 else 0
    )

    # Diversity score (0-100): Higher unique foods and lower repetition = better
    # Formula: (unique_per_day * 10) capped at 100, adjusted by repetition
    diversity_score = min(100, unique_per_day * 15) * (1 - repetition_rate / 200)

    # Determine diversity level
    if diversity_score >= 70:
        diversity_level = "excellent"
        message = "Great food variety! You're eating a diverse diet."
    elif diversity_score >= 50:
        diversity_level = "good"
        message = "Good variety. Consider trying a few more new foods each week."
    elif diversity_score >= 30:
        diversity_level = "moderate"
        message = "Your diet could use more variety. Try adding new fruits, vegetables, or protein sources."
    else:
        diversity_level = "low"
        message = "Your diet is quite repetitive. Nutrient gaps are more likely with low variety."

    return {
        "period_days": days,
        "diversity_score": round(diversity_score, 1),
        "diversity_level": diversity_level,
        "message": message,
        "metrics": {
            "unique_foods": unique_foods,
            "total_food_entries": total_entries,
            "days_tracked": days_tracked,
            "unique_foods_per_day": round(unique_per_day, 1),
            "repetition_rate": round(repetition_rate, 1),
        },
    }


@router.get("/frequency/protein-sources")
async def get_protein_sources(
    days: int = Query(30, ge=7, le=365),
    limit: int = Query(15, ge=5, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get top protein sources in the diet.

    Shows which foods contribute most to protein intake.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Get foods with significant protein (>5g per serving)
    result = await db.execute(
        select(
            FoodItem.name,
            FoodItem.brand,
            func.count(FoodItem.id).label("times_eaten"),
            func.avg(FoodItem.protein).label("avg_protein"),
            func.avg(FoodItem.calories).label("avg_calories"),
            func.sum(FoodItem.protein).label("total_protein"),
        )
        .join(FoodMeal, FoodItem.meal_id == FoodMeal.id)
        .join(FoodDiary, FoodMeal.diary_id == FoodDiary.id)
        .where(
            and_(
                FoodDiary.user_id == current_user.id,
                FoodDiary.date >= cutoff,
                FoodItem.protein >= 5,  # At least 5g protein
            )
        )
        .group_by(FoodItem.name, FoodItem.brand)
        .order_by(func.sum(FoodItem.protein).desc())
        .limit(limit)
    )
    foods = result.all()

    # Calculate protein efficiency (protein per calorie)
    protein_sources = []
    for f in foods:
        efficiency = (f.avg_protein / f.avg_calories * 100) if f.avg_calories > 0 else 0
        protein_sources.append(
            {
                "name": f.name,
                "brand": f.brand,
                "times_eaten": f.times_eaten,
                "avg_protein_g": round(f.avg_protein, 1) if f.avg_protein else 0,
                "avg_calories": round(f.avg_calories, 0) if f.avg_calories else 0,
                "total_protein_g": round(f.total_protein, 1) if f.total_protein else 0,
                "protein_efficiency": round(efficiency, 1),  # g protein per 100 cal
            }
        )

    return {
        "period_days": days,
        "top_protein_sources": protein_sources,
    }


@router.get("/frequency/high-calorie")
async def get_high_calorie_foods(
    days: int = Query(30, ge=7, le=365),
    limit: int = Query(15, ge=5, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get highest calorie foods consumed.

    Identifies calorie-dense foods that may be candidates for swapping.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    result = await db.execute(
        select(
            FoodItem.name,
            FoodItem.brand,
            func.count(FoodItem.id).label("times_eaten"),
            func.avg(FoodItem.calories).label("avg_calories"),
            func.sum(FoodItem.calories).label("total_calories"),
            func.avg(FoodItem.protein).label("avg_protein"),
            func.avg(FoodItem.sugar).label("avg_sugar"),
        )
        .join(FoodMeal, FoodItem.meal_id == FoodMeal.id)
        .join(FoodDiary, FoodMeal.diary_id == FoodDiary.id)
        .where(
            and_(
                FoodDiary.user_id == current_user.id,
                FoodDiary.date >= cutoff,
            )
        )
        .group_by(FoodItem.name, FoodItem.brand)
        .order_by(func.sum(FoodItem.calories).desc())
        .limit(limit)
    )
    foods = result.all()

    return {
        "period_days": days,
        "high_calorie_foods": [
            {
                "name": f.name,
                "brand": f.brand,
                "times_eaten": f.times_eaten,
                "avg_calories": round(f.avg_calories, 0) if f.avg_calories else 0,
                "total_calories": round(f.total_calories, 0) if f.total_calories else 0,
                "avg_protein_g": round(f.avg_protein, 1) if f.avg_protein else 0,
                "avg_sugar_g": round(f.avg_sugar, 1) if f.avg_sugar else 0,
                "impact_note": f"Contributes {round(f.total_calories, 0)} kcal over {days} days"
                if f.total_calories
                else "",
            }
            for f in foods
        ],
    }


@router.get("/summary/daily-averages")
async def get_daily_averages(
    days: int = Query(30, ge=7, le=365),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get daily nutrition averages over a period.

    Useful for understanding overall nutrition patterns.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    result = await db.execute(
        select(
            func.count(FoodDiary.id).label("days_tracked"),
            func.avg(FoodDiary.total_calories).label("avg_calories"),
            func.avg(FoodDiary.total_protein).label("avg_protein"),
            func.avg(FoodDiary.total_carbohydrates).label("avg_carbs"),
            func.avg(FoodDiary.total_fat).label("avg_fat"),
            func.avg(FoodDiary.total_sodium).label("avg_sodium"),
            func.avg(FoodDiary.total_sugar).label("avg_sugar"),
            func.avg(FoodDiary.goal_calories).label("avg_goal_calories"),
            func.avg(FoodDiary.goal_protein).label("avg_goal_protein"),
        ).where(
            and_(
                FoodDiary.user_id == current_user.id,
                FoodDiary.date >= cutoff,
            )
        )
    )
    row = result.first()

    if not row or not row.days_tracked:
        return {"error": "No food diary data found for this period"}

    # Calculate goal adherence
    calorie_adherence = (
        (row.avg_calories / row.avg_goal_calories * 100)
        if row.avg_goal_calories and row.avg_goal_calories > 0
        else None
    )
    protein_adherence = (
        (row.avg_protein / row.avg_goal_protein * 100)
        if row.avg_goal_protein and row.avg_goal_protein > 0
        else None
    )

    return {
        "period_days": days,
        "days_tracked": row.days_tracked,
        "daily_averages": {
            "calories": round(row.avg_calories, 0) if row.avg_calories else 0,
            "protein_g": round(row.avg_protein, 1) if row.avg_protein else 0,
            "carbs_g": round(row.avg_carbs, 1) if row.avg_carbs else 0,
            "fat_g": round(row.avg_fat, 1) if row.avg_fat else 0,
            "sodium_mg": round(row.avg_sodium, 0) if row.avg_sodium else 0,
            "sugar_g": round(row.avg_sugar, 1) if row.avg_sugar else 0,
        },
        "daily_goals": {
            "calories": round(row.avg_goal_calories, 0) if row.avg_goal_calories else None,
            "protein_g": round(row.avg_goal_protein, 1) if row.avg_goal_protein else None,
        },
        "goal_adherence": {
            "calories_percent": round(calorie_adherence, 1) if calorie_adherence else None,
            "protein_percent": round(protein_adherence, 1) if protein_adherence else None,
        },
    }
