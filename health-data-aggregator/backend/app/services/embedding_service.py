"""
Embedding Service for RAG Pipeline.

Generates vector embeddings using OpenAI's text-embedding-3-small model
and stores them in pgvector-enabled health_documents table.

Key features:
- Uses OpenAI text-embedding-3-small (1536 dimensions)
- Stores embeddings with source tracking
- Supports batch indexing for efficiency
- Provides semantic search capabilities
"""

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Union
from uuid import UUID

from openai import OpenAI
from sqlalchemy import and_, bindparam, delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import (ActivityAnomaly, CalorieAnomaly, HealthDocument,
                        HeartRateAnomaly, RecoveryAnomaly, SleepAnomaly)
from app.services.summary_generator import SummaryGenerator

# OpenAI text-embedding-3-small produces 1536-dimensional vectors
EMBEDDING_DIMENSION = 1536
EMBEDDING_MODEL = "text-embedding-3-small"


class EmbeddingService:
    """
    Service for generating embeddings and indexing health documents.

    Uses OpenAI embeddings for vector generation and
    stores results in pgvector-enabled PostgreSQL table.
    """

    def __init__(self, db: AsyncSession, user_id: UUID):
        self.db = db
        self.user_id = user_id
        self.summary_generator = SummaryGenerator(db, user_id)

        # Initialize OpenAI client
        self.client = OpenAI(api_key=settings.OPENAI_API_KEY)
        self.model = settings.OPENAI_EMBEDDING_MODEL or EMBEDDING_MODEL

    # =========================================================================
    # Embedding Generation
    # =========================================================================

    def generate_embedding(self, text: str) -> List[float]:
        """
        Generate embedding vector for text using OpenAI embeddings.

        Args:
            text: Input text to embed (max ~8000 tokens)

        Returns:
            List of 1536 floats representing the embedding vector
        """
        # Truncate text if too long (rough estimate: 4 chars per token)
        if len(text) > 30000:
            text = text[:30000]

        # Clean text - remove null bytes and excessive whitespace
        text = text.replace("\x00", "").strip()
        if not text:
            text = "empty"

        response = self.client.embeddings.create(
            model=self.model,
            input=text,
        )

        embedding = response.data[0].embedding

        if len(embedding) != EMBEDDING_DIMENSION:
            raise ValueError(f"Expected {EMBEDDING_DIMENSION} dimensions, got {len(embedding)}")

        return embedding

    def generate_embeddings_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts in a single API call.

        More efficient than calling generate_embedding multiple times.
        """
        # Clean and truncate texts
        cleaned_texts = []
        for text in texts:
            text = text.replace("\x00", "").strip()[:30000]
            if not text:
                text = "empty"
            cleaned_texts.append(text)

        response = self.client.embeddings.create(
            model=self.model,
            input=cleaned_texts,
        )

        return [item.embedding for item in response.data]

    # =========================================================================
    # Document Indexing
    # =========================================================================

    async def index_anomaly(
        self,
        anomaly: Union[
            HeartRateAnomaly, CalorieAnomaly, ActivityAnomaly, SleepAnomaly, RecoveryAnomaly
        ],
    ) -> HealthDocument:
        """
        Index a single anomaly into the health_documents table.

        Generates a rich summary, creates embedding, and stores with metadata.
        """
        # Generate rich summary
        summary = self.summary_generator.generate_anomaly_summary(anomaly)

        # Generate embedding
        embedding = self.generate_embedding(summary)

        # Determine domain
        domain = self._get_domain(anomaly)

        # Build metadata
        metadata = {
            "domain": domain,
            "anomaly_type": anomaly.anomaly_type,
            "severity": anomaly.severity,
            "value": anomaly.value,
            "threshold": getattr(anomaly, "expected_value", None),
        }

        # Check if document already exists for this anomaly
        existing = await self._find_existing_document(
            source_type=f"{domain}_anomaly",
            source_id=anomaly.id,
        )

        if existing:
            # Update existing document
            existing.content = summary
            existing.doc_metadata = metadata
            existing.updated_at = datetime.now(timezone.utc)

            # Update embedding via raw SQL
            await self._update_embedding(existing.id, embedding)
            await self.db.commit()
            return existing

        # Create new document
        doc = HealthDocument(
            user_id=self.user_id,
            document_type="anomaly_summary",
            content=summary,
            doc_metadata=metadata,
            source_id=anomaly.id,
            source_type=f"{domain}_anomaly",
            date_context=anomaly.detected_at,
        )

        self.db.add(doc)
        await self.db.flush()  # Get the ID

        # Store embedding via raw SQL
        await self._store_embedding(doc.id, embedding)
        await self.db.commit()

        return doc

    async def index_daily_summary(self, target_date: date) -> HealthDocument:
        """
        Index a daily health summary into the health_documents table.
        """
        # Generate daily summary
        summary = await self.summary_generator.generate_daily_health_summary(target_date)

        # Generate embedding
        embedding = self.generate_embedding(summary)

        # Build metadata
        metadata = {
            "date": target_date.isoformat(),
            "weekday": target_date.strftime("%A"),
        }

        # Date context as datetime
        date_context = datetime.combine(target_date, datetime.min.time()).replace(
            tzinfo=timezone.utc
        )

        # Check if document already exists for this date
        existing = await self._find_existing_document(
            source_type="daily_summary",
            date_context=date_context,
        )

        if existing:
            # Update existing document
            existing.content = summary
            existing.doc_metadata = metadata
            existing.updated_at = datetime.now(timezone.utc)

            await self._update_embedding(existing.id, embedding)
            await self.db.commit()
            return existing

        # Create new document
        doc = HealthDocument(
            user_id=self.user_id,
            document_type="daily_summary",
            content=summary,
            doc_metadata=metadata,
            source_type="daily_summary",
            date_context=date_context,
        )

        self.db.add(doc)
        await self.db.flush()

        await self._store_embedding(doc.id, embedding)
        await self.db.commit()

        return doc

    async def index_pattern_summary(
        self,
        days: int = 7,
        domain: Optional[str] = None,
    ) -> HealthDocument:
        """
        Index a pattern summary for recent anomalies.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        all_anomalies = []

        # Domain filter
        domain_models = {
            "heart_rate": HeartRateAnomaly,
            "calorie": CalorieAnomaly,
            "activity": ActivityAnomaly,
            "sleep": SleepAnomaly,
            "recovery": RecoveryAnomaly,
        }

        if domain:
            models_to_query = {domain: domain_models.get(domain)}
        else:
            models_to_query = domain_models

        # Collect anomalies
        for name, model in models_to_query.items():
            if model is None:
                continue
            query = select(model).where(
                and_(
                    model.user_id == self.user_id,
                    model.detected_at >= cutoff,
                )
            )
            result = await self.db.execute(query)
            anomalies = list(result.scalars().all())
            all_anomalies.extend(anomalies)

        # Generate pattern summary
        summary = await self.summary_generator.generate_pattern_summary(all_anomalies)

        # Generate embedding
        embedding = self.generate_embedding(summary)

        # Build metadata
        metadata = {
            "days_analyzed": days,
            "domain_filter": domain,
            "total_anomalies": len(all_anomalies),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

        # Create new document (patterns are regenerated, not updated)
        doc = HealthDocument(
            user_id=self.user_id,
            document_type="pattern_summary",
            content=summary,
            doc_metadata=metadata,
            source_type="pattern_analysis",
            date_context=datetime.now(timezone.utc),
        )

        self.db.add(doc)
        await self.db.flush()

        await self._store_embedding(doc.id, embedding)
        await self.db.commit()

        return doc

    # =========================================================================
    # Batch Indexing
    # =========================================================================

    async def batch_index_anomalies(
        self,
        days: int = 30,
        domain: Optional[str] = None,
    ) -> Dict[str, int]:
        """
        Index all anomalies from the specified time period.

        Returns counts of indexed documents by domain.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        results = {}

        domain_models = {
            "heart_rate": HeartRateAnomaly,
            "calorie": CalorieAnomaly,
            "activity": ActivityAnomaly,
            "sleep": SleepAnomaly,
            "recovery": RecoveryAnomaly,
        }

        if domain:
            models_to_query = {domain: domain_models.get(domain)}
        else:
            models_to_query = domain_models

        for name, model in models_to_query.items():
            if model is None:
                continue

            # First, get all anomaly IDs to process
            query = select(model.id).where(
                and_(
                    model.user_id == self.user_id,
                    model.detected_at >= cutoff,
                )
            )

            result = await self.db.execute(query)
            anomaly_ids = [row[0] for row in result.fetchall()]

            indexed_count = 0
            for anomaly_id in anomaly_ids:
                try:
                    # Fetch fresh anomaly for each indexing operation
                    anomaly_query = select(model).where(model.id == anomaly_id)
                    anomaly_result = await self.db.execute(anomaly_query)
                    anomaly = anomaly_result.scalar_one_or_none()

                    if anomaly:
                        await self.index_anomaly(anomaly)
                        indexed_count += 1
                except Exception as e:
                    print(f"Error indexing {name} anomaly {anomaly_id}: {e}")
                    # Rollback the failed transaction to allow subsequent operations
                    await self.db.rollback()

            results[name] = indexed_count

        return results

    async def batch_index_daily_summaries(
        self,
        days: int = 30,
    ) -> int:
        """
        Index daily summaries for the specified time period.
        """
        indexed_count = 0
        today = date.today()

        for i in range(days):
            target_date = today - timedelta(days=i)
            try:
                await self.index_daily_summary(target_date)
                indexed_count += 1
            except Exception as e:
                print(f"Error indexing daily summary for {target_date}: {e}")
                # Rollback the failed transaction to allow subsequent operations
                await self.db.rollback()

        return indexed_count

    async def full_reindex(self, days: int = 90) -> Dict[str, Any]:
        """
        Perform a full reindex of all health documents.

        1. Delete existing documents
        2. Index all anomalies
        3. Index daily summaries
        4. Generate pattern summaries
        """
        # Delete existing documents for this user
        delete_stmt = delete(HealthDocument).where(HealthDocument.user_id == self.user_id)
        await self.db.execute(delete_stmt)
        await self.db.commit()

        results = {
            "anomalies": {},
            "daily_summaries": 0,
            "patterns": 0,
        }

        # Index anomalies
        anomaly_counts = await self.batch_index_anomalies(days=days)
        results["anomalies"] = anomaly_counts

        # Index daily summaries
        daily_count = await self.batch_index_daily_summaries(days=days)
        results["daily_summaries"] = daily_count

        # Generate pattern summaries
        patterns_indexed = 0
        for pattern_days in [7, 30]:
            try:
                await self.index_pattern_summary(days=pattern_days)
                patterns_indexed += 1
            except Exception as e:
                print(f"Error indexing {pattern_days}-day pattern summary: {e}")
                await self.db.rollback()
        results["patterns"] = patterns_indexed

        return results

    # =========================================================================
    # Semantic Search
    # =========================================================================

    async def semantic_search(
        self,
        query: str,
        limit: int = 5,
        document_types: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Perform semantic search over health documents.

        Uses pgvector's cosine similarity for vector search.
        """
        # Generate query embedding
        query_embedding = self.generate_embedding(query)

        # Build vector search query
        embedding_str = f"[{','.join(str(x) for x in query_embedding)}]"

        # Build base SQL with proper CAST syntax for asyncpg
        sql = """
            SELECT 
                id,
                document_type,
                content,
                metadata,
                source_type,
                date_context,
                1 - (embedding <=> CAST(:embedding AS vector)) as similarity
            FROM health_documents
            WHERE user_id = CAST(:user_id AS uuid)
                AND embedding IS NOT NULL
        """

        if document_types:
            types_str = ",".join(f"'{t}'" for t in document_types)
            sql += f" AND document_type IN ({types_str})"

        sql += """
            ORDER BY embedding <=> CAST(:embedding AS vector)
            LIMIT :limit
        """

        # Use bindparams for proper asyncpg handling
        stmt = text(sql).bindparams(
            bindparam("user_id", value=str(self.user_id)),
            bindparam("embedding", value=embedding_str),
            bindparam("limit", value=limit),
        )

        result = await self.db.execute(stmt)

        rows = result.fetchall()

        return [
            {
                "id": str(row.id),
                "document_type": row.document_type,
                "content": row.content,
                "metadata": row.metadata,
                "source_type": row.source_type,
                "date_context": row.date_context.isoformat() if row.date_context else None,
                "similarity": float(row.similarity),
            }
            for row in rows
        ]

    # =========================================================================
    # Helper Methods
    # =========================================================================

    def _get_domain(self, anomaly) -> str:
        """Determine the domain of an anomaly."""
        if isinstance(anomaly, HeartRateAnomaly):
            return "heart_rate"
        elif isinstance(anomaly, CalorieAnomaly):
            return "calorie"
        elif isinstance(anomaly, ActivityAnomaly):
            return "activity"
        elif isinstance(anomaly, SleepAnomaly):
            return "sleep"
        elif isinstance(anomaly, RecoveryAnomaly):
            return "recovery"
        return "unknown"

    async def _find_existing_document(
        self,
        source_type: str,
        source_id: Optional[UUID] = None,
        date_context: Optional[datetime] = None,
    ) -> Optional[HealthDocument]:
        """Find an existing document by source or date."""
        conditions = [
            HealthDocument.user_id == self.user_id,
            HealthDocument.source_type == source_type,
        ]

        if source_id:
            conditions.append(HealthDocument.source_id == source_id)
        if date_context:
            conditions.append(HealthDocument.date_context == date_context)

        query = select(HealthDocument).where(and_(*conditions))
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def _store_embedding(self, doc_id: UUID, embedding: List[float]) -> None:
        """Store embedding using raw SQL (pgvector type)."""
        embedding_str = f"[{','.join(str(x) for x in embedding)}]"

        # Use bindparams to ensure proper parameter handling with asyncpg
        stmt = text("""
            UPDATE health_documents 
            SET embedding = CAST(:embedding AS vector) 
            WHERE id = CAST(:doc_id AS uuid)
        """).bindparams(
            bindparam("embedding", value=embedding_str),
            bindparam("doc_id", value=str(doc_id)),
        )

        await self.db.execute(stmt)

    async def _update_embedding(self, doc_id: UUID, embedding: List[float]) -> None:
        """Update embedding for existing document."""
        await self._store_embedding(doc_id, embedding)

    async def get_document_count(self) -> Dict[str, int]:
        """Get count of indexed documents by type."""
        sql = """
            SELECT document_type, COUNT(*) as count
            FROM health_documents
            WHERE user_id = :user_id
            GROUP BY document_type
        """

        result = await self.db.execute(text(sql), {"user_id": str(self.user_id)})

        counts = {row.document_type: row.count for row in result.fetchall()}
        counts["total"] = sum(counts.values())

        return counts
