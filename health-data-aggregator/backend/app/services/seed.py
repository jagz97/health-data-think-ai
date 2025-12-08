"""
Data seeding service for auto-creating default user and ingesting health data.

This module uses the data_pipeline package for data ingestion, eliminating
duplicate parsing logic and providing a consistent data processing approach.

Also handles RAG initialization: anomaly detection, summary generation, and
embedding indexing for the wellness assistant pipeline.
"""

import logging
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import AsyncSessionLocal
from app.middleware.auth import get_password_hash
from app.models import (
    FoodDiary,
    FoodItem,
    FoodMeal,
    HealthDocument,
    HealthMetric,
    User,
)

# Add data_pipeline to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent.parent))

from data_pipeline import MFPDiarySource  # needed for fetch_food_diaries() method
from data_pipeline import (
    DatabaseSink,
    DataIngestionPipeline,
    DataTransformer,
    DataValidator,
    SourceFactory,
    SourceType,
)

logger = logging.getLogger(__name__)


async def get_or_create_default_user(db: AsyncSession) -> User:
    """
    Get or create the default demo user.

    Args:
        db: Database session

    Returns:
        User object (existing or newly created)
    """
    # Check if user exists
    result = await db.execute(select(User).where(User.email == settings.DEFAULT_USER_EMAIL))
    user = result.scalar_one_or_none()

    if user:
        logger.info(f"Default user already exists: {user.email} (id: {user.id})")
        return user

    # Create new user
    user = User(
        email=settings.DEFAULT_USER_EMAIL,
        hashed_password=get_password_hash(settings.DEFAULT_USER_PASSWORD),
        full_name="Demo User",
        is_active=True,
        is_superuser=False,
    )

    db.add(user)
    await db.commit()
    await db.refresh(user)

    logger.info(f"Created default user: {user.email} (id: {user.id})")
    return user


async def get_user_metric_count(db: AsyncSession, user_id: UUID) -> int:
    """
    Get the count of health metrics for a user.

    Args:
        db: Database session
        user_id: User UUID

    Returns:
        Number of health metrics for the user
    """
    result = await db.execute(
        select(func.count(HealthMetric.id)).where(HealthMetric.user_id == user_id)
    )
    return result.scalar() or 0


async def ingest_apple_health_csv(
    db: AsyncSession,
    user_id: UUID,
    csv_path: Path,
    batch_size: int = 1000,
) -> int:
    """
    Ingest Apple Health CSV data into the database using unified pipeline.

    This function uses the DataIngestionPipeline with GenericFileSource
    (via SourceFactory apple_health preset) for consistent validation and transformation.

    Args:
        db: Database session
        user_id: User ID to assign records to
        csv_path: Path to the CSV file
        batch_size: Number of records to insert per batch

    Returns:
        Number of records inserted
    """
    if not csv_path.exists():
        logger.warning(f"CSV file not found: {csv_path}")
        return 0

    logger.info(f"Ingesting Apple Health CSV via generic pipeline: {csv_path}")

    # Create source using generic pipeline factory
    apple_source = SourceFactory.create_preset(
        SourceType.APPLE_HEALTH,
        file_path=str(csv_path),
    )

    # Create the unified ingestion pipeline
    pipeline = DataIngestionPipeline()

    # Add Apple Health source with user_id via adapter
    pipeline.add_async_source(apple_source, user_id=str(user_id))

    # Add validation and transformation
    pipeline.with_validator(DataValidator())
    pipeline.with_transformer(DataTransformer(), DataTransformer.STANDARD_UNITS)

    # Collect all records from pipeline
    records = list(pipeline.run())

    stats = pipeline.get_stats()
    logger.info(
        f"Pipeline stats: processed={stats['processed']}, "
        f"valid={stats['valid']}, invalid={stats['invalid']}, errors={stats['errors']}"
    )

    if not records:
        logger.warning("No valid records to persist")
        return 0

    # Use DatabaseSink to persist records
    sink = DatabaseSink(batch_size=batch_size)
    count = await sink.persist_records(
        records=records,
        db_session=db,
        user_id=user_id,
        health_metric_class=HealthMetric,
    )

    return count


async def ingest_mfp_diary(
    db: AsyncSession,
    user_id: UUID,
    tsv_path: Path,
    batch_size: int = 1000,
) -> int:
    """
    Ingest MyFitnessPal diary TSV data into the database.

    Uses specialized MFPDiarySource which parses JSON within TSV columns
    and extracts nutrition metrics (calories, protein, carbs, etc.)

    Args:
        db: Database session
        user_id: User ID to assign records to
        tsv_path: Path to the MFP TSV file
        batch_size: Number of records to insert per batch

    Returns:
        Number of records inserted
    """
    if not tsv_path.exists():
        logger.warning(f"MFP TSV file not found: {tsv_path}")
        return 0

    logger.info(f"Ingesting MFP diary via specialized MFPDiarySource: {tsv_path}")

    # Use specialized MFPDiarySource - it parses JSON structure within TSV
    mfp_source = MFPDiarySource(file_path=str(tsv_path), user_id=str(user_id))

    # Create the unified ingestion pipeline
    pipeline = DataIngestionPipeline()

    # Add MFP source with user_id via adapter
    pipeline.add_async_source(mfp_source, user_id=str(user_id))

    # Add validation and transformation
    pipeline.with_validator(DataValidator())
    pipeline.with_transformer(DataTransformer(), DataTransformer.STANDARD_UNITS)

    # Collect all records from pipeline
    records = list(pipeline.run())

    stats = pipeline.get_stats()
    logger.info(
        f"MFP Pipeline stats: processed={stats['processed']}, "
        f"valid={stats['valid']}, invalid={stats['invalid']}, errors={stats['errors']}"
    )

    if not records:
        logger.warning("No valid MFP records to persist")
        return 0

    # Use DatabaseSink to persist records (user_id already set by adapter)
    sink = DatabaseSink(batch_size=batch_size)
    count = await sink.persist_records(
        records=records,
        db_session=db,
        user_id=user_id,
        health_metric_class=HealthMetric,
    )

    return count


async def get_user_food_diary_count(db: AsyncSession, user_id: UUID) -> int:
    """
    Get the count of food diary entries for a user.

    Args:
        db: Database session
        user_id: User UUID

    Returns:
        Number of food diaries for the user
    """
    result = await db.execute(select(func.count(FoodDiary.id)).where(FoodDiary.user_id == user_id))
    return result.scalar() or 0


async def ingest_mfp_food_details(
    db: AsyncSession,
    user_id: UUID,
    tsv_path: Path,
) -> dict:
    """
    Ingest MFP food diary with detailed meals and items.

    This creates FoodDiary → FoodMeal → FoodItem hierarchy from MFP data.

    Args:
        db: Database session
        user_id: User ID to assign records to
        tsv_path: Path to the MFP TSV file

    Returns:
        Dictionary with counts: {diaries, meals, items}
    """
    if not tsv_path.exists():
        logger.warning(f"MFP TSV file not found: {tsv_path}")
        return {"diaries": 0, "meals": 0, "items": 0}

    logger.info(f"Ingesting MFP food details: {tsv_path}")

    # Create MFP source and fetch food diaries
    mfp_source = MFPDiarySource(file_path=str(tsv_path), user_id=str(user_id))
    food_diaries = list(mfp_source.fetch_food_diaries())

    diary_count = 0
    meal_count = 0
    item_count = 0

    for diary_data in food_diaries:
        # Create FoodDiary
        food_diary = FoodDiary(
            user_id=user_id,
            date=diary_data.date,
            total_calories=diary_data.total_calories,
            total_carbohydrates=diary_data.total_carbohydrates,
            total_fat=diary_data.total_fat,
            total_protein=diary_data.total_protein,
            total_sodium=diary_data.total_sodium,
            total_sugar=diary_data.total_sugar,
            goal_calories=diary_data.calorie_goal,
            goal_carbohydrates=diary_data.carbohydrate_goal,
            goal_fat=diary_data.fat_goal,
            goal_protein=diary_data.protein_goal,
            goal_sodium=diary_data.sodium_goal,
            goal_sugar=diary_data.sugar_goal,
        )
        db.add(food_diary)
        await db.flush()  # Get ID for relationships
        diary_count += 1

        # Create FoodMeals
        for meal_data in diary_data.meals:
            food_meal = FoodMeal(
                diary_id=food_diary.id,
                meal_name=meal_data.meal_type,
                total_calories=meal_data.total_calories,
                total_carbohydrates=meal_data.total_carbohydrates,
                total_fat=meal_data.total_fat,
                total_protein=meal_data.total_protein,
                total_sodium=meal_data.total_sodium,
                total_sugar=meal_data.total_sugar,
            )
            db.add(food_meal)
            await db.flush()  # Get ID for relationships
            meal_count += 1

            # Create FoodItems
            for item_data in meal_data.items:
                food_item = FoodItem(
                    meal_id=food_meal.id,
                    name=item_data.name,
                    serving_description=item_data.serving_text,
                    calories=item_data.calories,
                    carbohydrates=item_data.carbohydrates,
                    fat=item_data.fat,
                    protein=item_data.protein,
                    sodium=item_data.sodium,
                    sugar=item_data.sugar,
                )
                db.add(food_item)
                item_count += 1

    await db.commit()

    logger.info(f"MFP food details: {diary_count} diaries, {meal_count} meals, {item_count} items")

    return {"diaries": diary_count, "meals": meal_count, "items": item_count}


# =============================================================================
# Daily Aggregation
# =============================================================================


async def get_daily_aggregate_count(db: AsyncSession, user_id: UUID) -> int:
    """
    Get the count of daily aggregate records for a user.

    Args:
        db: Database session
        user_id: User UUID

    Returns:
        Number of daily aggregates for the user
    """
    from app.models import DailyAggregate

    result = await db.execute(
        select(func.count(DailyAggregate.id)).where(DailyAggregate.user_id == user_id)
    )
    return result.scalar() or 0


async def run_daily_aggregation(db: AsyncSession, user_id: UUID, days: int = 90) -> int:
    """
    Run daily aggregation for all days with metrics.

    This pre-computes daily summaries for efficient dashboard display.

    Args:
        db: Database session
        user_id: User UUID
        days: Number of days to aggregate backwards from today

    Returns:
        Number of aggregates created
    """
    from app.services.aggregation import AggregationService

    logger.info(f"   📊 Running daily aggregation for the past {days} days...")

    service = AggregationService(db, user_id)
    aggregates = await service.aggregate_missing_days(days=days)

    logger.info(f"      ✅ Created {len(aggregates)} daily aggregates")
    return len(aggregates)


# =============================================================================
# RAG Initialization (Anomaly Detection + Embeddings)
# =============================================================================


async def get_health_document_count(db: AsyncSession, user_id: UUID) -> int:
    """
    Get the count of health documents (embeddings) for a user.

    Args:
        db: Database session
        user_id: User UUID

    Returns:
        Number of health documents for the user
    """
    result = await db.execute(
        select(func.count(HealthDocument.id)).where(HealthDocument.user_id == user_id)
    )
    return result.scalar() or 0


async def run_rag_initialization(db: AsyncSession, user_id: UUID) -> dict:
    """
    Run full RAG pipeline initialization for a user.

    This function:
    1. Detects domain-specific anomalies from health data
    2. Generates summaries and embeddings for all anomalies
    3. Creates daily summaries and pattern summaries

    Args:
        db: Database session
        user_id: User UUID

    Returns:
        Dictionary with initialization statistics
    """
    from app.services.domain_anomaly_detector import DomainAnomalyDetector
    from app.services.embedding_service import EmbeddingService

    results = {
        "anomalies_detected": {},
        "embeddings_indexed": {},
        "skipped": False,
    }

    # Check if OpenAI API key is configured
    if not settings.OPENAI_API_KEY:
        logger.warning("⚠️ OPENAI_API_KEY not configured - skipping embedding indexing")
        logger.warning("   Set OPENAI_API_KEY in .env to enable RAG features")
        results["skipped"] = True
        results["skip_reason"] = "OPENAI_API_KEY not configured"
        return results

    # Check if embeddings already exist
    existing_docs = await get_health_document_count(db, user_id)
    if existing_docs > 0:
        logger.info(
            f"📚 User already has {existing_docs} health documents - skipping RAG initialization"
        )
        logger.info("   (Delete health_documents to re-index)")
        results["skipped"] = True
        results["skip_reason"] = f"Already has {existing_docs} documents"
        return results

    logger.info("🔍 Starting RAG initialization...")

    # Step 1: Detect domain-specific anomalies
    logger.info("   Step 1/2: Detecting health anomalies...")
    try:
        detector = DomainAnomalyDetector(db, user_id)
        anomaly_results = await detector.detect_all_domain_anomalies()

        for domain, anomalies in anomaly_results.items():
            count = len(anomalies) if isinstance(anomalies, list) else 0
            results["anomalies_detected"][domain] = count
            if count > 0:
                logger.info(f"      ✅ {domain}: {count} anomalies detected")

        total_anomalies = sum(results["anomalies_detected"].values())
        logger.info(f"   📊 Total anomalies detected: {total_anomalies}")

    except Exception as e:
        logger.error(f"   ❌ Error detecting anomalies: {e}")
        results["anomaly_error"] = str(e)

    # Step 2: Generate embeddings for all anomalies
    logger.info("   Step 2/2: Generating embeddings and summaries...")
    try:
        embedding_service = EmbeddingService(db, user_id)
        embedding_results = await embedding_service.full_reindex(days=90)

        results["embeddings_indexed"] = embedding_results
        logger.info(
            f"      ✅ Anomaly documents: {sum(embedding_results.get('anomalies', {}).values())}"
        )
        logger.info(f"      ✅ Daily summaries: {embedding_results.get('daily_summaries', 0)}")
        logger.info(f"      ✅ Pattern summaries: {embedding_results.get('patterns', 0)}")

    except Exception as e:
        logger.error(f"   ❌ Error generating embeddings: {e}")
        results["embedding_error"] = str(e)

    logger.info("✅ RAG initialization complete!")
    return results


async def seed_database() -> None:
    """
    Main seed function that runs on application startup.

    1. Creates default user if not exists
    2. Ingests Apple Health CSV data if user has no metrics
    3. Ingests MFP diary TSV data if available
    4. Runs daily aggregation to pre-compute summaries
    5. Detects health anomalies and indexes embeddings for RAG

    Uses unified DataIngestionPipeline for consistent data processing.
    """
    if not settings.AUTO_SEED_DATA:
        logger.info("Auto-seeding disabled (AUTO_SEED_DATA=false)")
        return

    logger.info("=" * 50)
    logger.info("🌱 Starting database seeding...")
    logger.info("=" * 50)

    async with AsyncSessionLocal() as db:
        try:
            # Step 1: Get or create default user
            user = await get_or_create_default_user(db)

            # Step 2: Check if user already has data (skip ingestion but may still need processing)
            existing_count = await get_user_metric_count(db, user.id)
            skip_ingestion = existing_count > 0

            if skip_ingestion:
                logger.info(f"User already has {existing_count:,} metrics - skipping ingestion")
                logger.info("(To re-ingest, delete existing metrics first)")

                # Check if daily aggregation is needed
                existing_aggregates = await get_daily_aggregate_count(db, user.id)
                if existing_aggregates == 0:
                    logger.info("")
                    logger.info("📊 No daily aggregates found - running aggregation...")
                    await run_daily_aggregation(db, user.id, days=365)
                else:
                    logger.info(f"📊 Already have {existing_aggregates} daily aggregates")

                # Still check if RAG initialization is needed
                if settings.AUTO_INDEX_EMBEDDINGS:
                    existing_docs = await get_health_document_count(db, user.id)
                    if existing_docs == 0:
                        logger.info("")
                        logger.info("🤖 No embeddings found - running RAG initialization...")
                        rag_results = await run_rag_initialization(db, user.id)
                        if not rag_results.get("skipped"):
                            total_anomalies = sum(
                                rag_results.get("anomalies_detected", {}).values()
                            )
                            embeddings = rag_results.get("embeddings_indexed", {})
                            total_docs = (
                                sum(embeddings.get("anomalies", {}).values())
                                + embeddings.get("daily_summaries", 0)
                                + embeddings.get("patterns", 0)
                            )
                            logger.info(
                                f"📊 RAG Summary: {total_anomalies} anomalies, {total_docs} documents indexed"
                            )
                    else:
                        logger.info(f"📚 Already have {existing_docs} health documents indexed")

                logger.info("=" * 50)
                return

            # Step 3: Ingest Apple Health CSV using unified pipeline
            csv_path = settings.APPLE_HEALTH_CSV_PATH
            total_ingested = 0

            if csv_path.exists():
                count = await ingest_apple_health_csv(db, user.id, csv_path)
                total_ingested += count
                logger.info(f"✅ Ingested {count:,} Apple Health records")
            else:
                logger.warning(f"Apple Health CSV not found at: {csv_path}")
                logger.info("Place your CSV at: data_pipeline/data/apple_health.csv")

            # Step 4: Ingest MFP diary TSV if available
            mfp_path = settings.MFP_DIARY_TSV_PATH

            if mfp_path.exists():
                count = await ingest_mfp_diary(db, user.id, mfp_path)
                total_ingested += count
                logger.info(f"✅ Ingested {count:,} MFP nutrition records")

                # Step 5: Also ingest MFP food details (diaries → meals → items)
                existing_food_count = await get_user_food_diary_count(db, user.id)
                if existing_food_count == 0:
                    food_stats = await ingest_mfp_food_details(db, user.id, mfp_path)
                    logger.info(
                        f"✅ Ingested MFP food details: "
                        f"{food_stats['diaries']} diaries, "
                        f"{food_stats['meals']} meals, "
                        f"{food_stats['items']} food items"
                    )
                else:
                    logger.info(
                        f"User already has {existing_food_count} food diaries - skipping food ingestion"
                    )
            else:
                logger.info(f"MFP diary TSV not found at: {mfp_path} (optional)")

            logger.info(f"📊 Total records ingested: {total_ingested:,}")

            # Step 6: Run daily aggregation
            if total_ingested > 0:
                logger.info("")
                logger.info("📊 Running daily aggregation...")
                aggregate_count = await run_daily_aggregation(db, user.id, days=365)
                logger.info(f"   Created {aggregate_count} daily aggregates")

            # Step 7: Run RAG initialization (anomaly detection + embeddings)
            if settings.AUTO_INDEX_EMBEDDINGS and total_ingested > 0:
                logger.info("")
                logger.info("🤖 Initializing RAG pipeline...")
                rag_results = await run_rag_initialization(db, user.id)
                if not rag_results.get("skipped"):
                    total_anomalies = sum(rag_results.get("anomalies_detected", {}).values())
                    embeddings = rag_results.get("embeddings_indexed", {})
                    total_docs = (
                        sum(embeddings.get("anomalies", {}).values())
                        + embeddings.get("daily_summaries", 0)
                        + embeddings.get("patterns", 0)
                    )
                    logger.info(
                        f"📊 RAG Summary: {total_anomalies} anomalies, {total_docs} documents indexed"
                    )
            elif not settings.AUTO_INDEX_EMBEDDINGS:
                logger.info("RAG indexing disabled (AUTO_INDEX_EMBEDDINGS=false)")

        except Exception as e:
            logger.error(f"Error during seeding: {e}")
            raise

    logger.info("=" * 50)
