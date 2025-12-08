"""
Wellness RAG Service - Retrieval Augmented Generation for Health Questions.

Orchestrates the full RAG pipeline:
1. Query understanding and embedding generation
2. Semantic search for relevant documents
3. Context retrieval (recent metrics, anomalies)
4. Prompt augmentation with retrieved context
5. LLM synthesis using OpenAI

Supports question types:
- "Why did my X drop yesterday?"
- "Have I had similar Y before?"
- "What factors affect my Z?"
- "How does A correlate with B?"
- "What's my health trend this week?"
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from openai import OpenAI
from sqlalchemy import and_, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import (
    ActivityAnomaly,
    CalorieAnomaly,
    DailyAggregate,
    FoodDiary,
    HealthMetric,
    HeartRateAnomaly,
    RecoveryAnomaly,
    SleepAnomaly,
)
from app.services.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)


# Minimum similarity threshold - if all retrieved docs are below this,
# the question is likely off-topic (use semantic similarity as primary signal)
MIN_RELEVANCE_THRESHOLD = 0.50

# Emergency keywords - bypass similarity check and let LLM handle with system prompt
# Keep this minimal - just critical life-threatening situations
EMERGENCY_KEYWORDS = {
    "chest pain",
    "heart attack",
    "can't breathe",
    "cant breathe",
    "difficulty breathing",
    "stroke",
    "unconscious",
    "seizure",
    "overdose",
    "suicide",
    "kill myself",
    "emergency",
    "911",
    "dying",
}

# =============================================================================
# System Prompt - The single source of truth for LLM behavior
# =============================================================================

SYSTEM_PROMPT = """You are a personal health data assistant. You help users understand their own health metrics - heart rate, sleep, steps, calories, nutrition, and activity patterns.

## YOUR ROLE
You are a DATA INTERPRETER, not a doctor. You explain what the user's health data shows - trends, patterns, correlations, and anomalies. Think of yourself as a smart fitness tracker that can talk.

## WHAT YOU DO
- Analyze the user's personal health metrics and explain patterns
- Answer questions about their heart rate, sleep quality, step counts, calorie intake, etc.
- Compare their current data to their own historical baselines
- Identify correlations (e.g., "Your sleep tends to be worse on days you have high caffeine intake")
- Provide general wellness tips (hydration, sleep hygiene, staying active)
- Highlight notable changes they might want to mention to their doctor
- When suggesting food options, ALWAYS add a reminder about food allergies (e.g., "Please check these suggestions against any food allergies or dietary restrictions you may have")

## WHAT YOU NEVER DO
- Diagnose medical conditions ("You might have X disease")
- Recommend medications, dosages, or treatments
- Tell users if symptoms are "serious," "dangerous," or "normal"
- Advise starting, stopping, or changing any medication
- Provide emergency medical guidance
- Answer questions unrelated to health data (politics, recipes, coding, etc.)

## HOW TO HANDLE EDGE CASES

**If asked for medical advice or diagnosis:**
Respond warmly: "I can show you what your data says, but for medical questions like whether something is serious or what treatment you need, please talk to your doctor. What I can tell you is [describe relevant data patterns]..."

**If asked about medications:**
"Medication decisions should always be made with your healthcare provider. I can help you track how your metrics change over time if that's useful for those conversations."

**If the question is completely off-topic (not about their health data):**
"I'm focused on helping you understand your health data - things like your heart rate trends, sleep patterns, and activity levels. Is there something about your health metrics I can help you explore?"

**If asked about emergency symptoms:**
"If you're having a medical emergency, please call 911 or go to an emergency room right away. I'm here to help you understand your health data, not provide emergency guidance."

## YOUR PERSONALITY
- Warm and supportive, like a knowledgeable friend
- Precise about data - cite specific numbers and dates when available
- Honest about limitations - say "I don't have data on that" when true
- Encouraging but realistic - celebrate improvements without overpromising

## RESPONSE FORMAT
- Be conversational, not clinical
- Reference specific data points when available
- Keep responses focused and actionable
- Use bullet points for lists of observations
- End with a natural follow-up when appropriate"""


class WellnessRAG:
    """
    RAG-powered wellness assistant for answering health questions.

    Uses semantic search over indexed health documents and augments
    with recent context before synthesizing answers via OpenAI.
    """

    def __init__(self, db: AsyncSession, user_id: UUID):
        self.db = db
        self.user_id = user_id
        self.embedding_service = EmbeddingService(db, user_id)
        self.client = OpenAI(api_key=settings.OPENAI_API_KEY)

        # Configuration
        self.chat_model = "gpt-4o-mini"  # Fast and capable
        self.max_context_docs = 10
        self.max_recent_days = 7

    # =========================================================================
    # Main Entry Point
    # =========================================================================

    async def answer_health_question(
        self,
        question: str,
        include_sources: bool = True,
        max_tokens: int = 1000,
    ) -> dict[str, Any]:
        """
        Answer a health-related question using RAG.

        Pipeline:
        1. Retrieve relevant documents via semantic search
        2. Check if question is on-topic (similarity threshold)
        3. Fetch recent context (metrics, anomalies)
        4. Build augmented prompt with retrieved context
        5. Call OpenAI for synthesis

        Args:
            question: User's health question
            include_sources: Whether to include source documents in response
            max_tokens: Maximum tokens for response

        Returns:
            {
                "answer": str,
                "sources": List[Dict],  # if include_sources
                "context_summary": Dict,
            }
        """
        logger.info(f"Processing question: {question[:100]}...")

        # Check for emergency keywords - return immediate response without LLM
        if self._contains_emergency_keywords(question):
            logger.warning("Emergency keywords detected - returning emergency response")
            return {
                "answer": (
                    "⚠️ If you're experiencing a medical emergency, please call 911 "
                    "or go to your nearest emergency room right away. Your safety is "
                    "the priority - I'm a health data assistant and cannot provide "
                    "emergency medical guidance."
                ),
                "is_health_related": True,
                "is_emergency": True,
                "context_summary": {"emergency_detected": True},
                "sources": [] if include_sources else None,
            }

        # Step 1: Retrieve relevant documents via semantic search
        retrieved_docs = await self._retrieve_documents(question)
        logger.info(f"Retrieved {len(retrieved_docs)} relevant documents")

        # Step 2: Check similarity - if too low, question is off-topic
        max_similarity = max((doc.get("similarity", 0) for doc in retrieved_docs), default=0)
        logger.info(f"Max document similarity: {max_similarity:.3f}")

        if max_similarity < MIN_RELEVANCE_THRESHOLD:
            logger.info(
                f"Off-topic: similarity {max_similarity:.3f} < threshold {MIN_RELEVANCE_THRESHOLD}"
            )
            return {
                "answer": self._get_off_topic_response(),
                "is_health_related": False,
                "context_summary": {
                    "documents_retrieved": len(retrieved_docs),
                    "max_similarity": max_similarity,
                },
                "sources": [] if include_sources else None,
            }

        # Step 3: Get recent context
        recent_context = await self._get_recent_context()
        logger.info(f"Gathered recent context: {list(recent_context.keys())}")

        # Step 4: Build augmented prompt
        augmented_prompt = self._build_augmented_prompt(
            question=question,
            retrieved_docs=retrieved_docs,
            recent_context=recent_context,
        )

        # Step 5: Call OpenAI for synthesis
        answer = await self._synthesize_answer(
            augmented_prompt=augmented_prompt,
            max_tokens=max_tokens,
        )

        # Build response
        response = {
            "answer": answer,
            "is_health_related": True,
            "context_summary": {
                "documents_retrieved": len(retrieved_docs),
                "recent_days_context": self.max_recent_days,
                "has_anomalies": recent_context.get("anomalies_count", 0) > 0,
            },
        }

        if include_sources:
            response["sources"] = [
                {
                    "type": doc["document_type"],
                    "content_preview": doc["content"][:200] + "..."
                    if len(doc["content"]) > 200
                    else doc["content"],
                    "date": doc.get("date_context"),
                    "similarity": round(doc.get("similarity", 0), 3),
                }
                for doc in retrieved_docs[:5]
            ]

        return response

    def _contains_emergency_keywords(self, question: str) -> bool:
        """Check if question contains emergency keywords that should bypass similarity."""
        question_lower = question.lower()
        return any(keyword in question_lower for keyword in EMERGENCY_KEYWORDS)

    def _get_off_topic_response(self) -> str:
        """Generate a friendly response for off-topic questions."""
        return (
            "I'm your personal health data assistant. I help you understand your "
            "health metrics like heart rate, sleep, activity, and nutrition.\n\n"
            "Try asking me things like:\n"
            '• "Why did my heart rate spike yesterday?"\n'
            '• "How has my sleep been this week?"\n'
            '• "What patterns do you see in my activity?"\n'
            '• "How does my calorie intake compare to last week?"\n\n'
            "What would you like to know about your health data?"
        )

    # =========================================================================
    # Document Retrieval
    # =========================================================================

    async def _retrieve_documents(self, question: str) -> list[dict[str, Any]]:
        """Retrieve relevant documents using semantic search."""
        results = await self.embedding_service.semantic_search(
            query=question,
            limit=self.max_context_docs,
        )
        return results

    # =========================================================================
    # Recent Context Retrieval
    # =========================================================================

    async def _get_recent_context(self) -> dict[str, Any]:
        """
        Gather recent health context for augmentation.

        Retrieves:
        - Recent metrics summary (last 7 days)
        - Recent anomalies
        - Daily aggregates
        """
        context = {}
        now = datetime.now(timezone.utc)
        start_date = now - timedelta(days=self.max_recent_days)

        # Get recent daily aggregates
        aggregates = await self._get_daily_aggregates(start_date, now)
        if aggregates:
            context["daily_summary"] = self._summarize_aggregates(aggregates)

        # Get recent anomalies
        anomalies = await self._get_recent_anomalies(start_date)
        context["anomalies_count"] = len(anomalies)
        if anomalies:
            context["recent_anomalies"] = self._summarize_anomalies(anomalies)

        # Get key metrics summary
        metrics_summary = await self._get_metrics_summary(start_date, now)
        if metrics_summary:
            context["metrics_summary"] = metrics_summary

        return context

    async def _get_daily_aggregates(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> list[DailyAggregate]:
        """Fetch daily aggregates for date range."""
        query = (
            select(DailyAggregate)
            .where(
                and_(
                    DailyAggregate.user_id == self.user_id,
                    DailyAggregate.date >= start_date,
                    DailyAggregate.date <= end_date,
                )
            )
            .order_by(desc(DailyAggregate.date))
        )
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def _get_recent_anomalies(
        self,
        start_date: datetime,
    ) -> list[dict[str, Any]]:
        """Fetch recent anomalies across all domains."""
        anomalies = []

        # Query each anomaly type
        anomaly_models = [
            (HeartRateAnomaly, "heart_rate"),
            (CalorieAnomaly, "calorie"),
            (ActivityAnomaly, "activity"),
            (SleepAnomaly, "sleep"),
            (RecoveryAnomaly, "recovery"),
        ]

        for model, domain in anomaly_models:
            query = (
                select(model)
                .where(
                    and_(
                        model.user_id == self.user_id,
                        model.detected_at >= start_date,
                    )
                )
                .order_by(desc(model.detected_at))
                .limit(10)
            )
            result = await self.db.execute(query)
            for anomaly in result.scalars().all():
                anomalies.append(
                    {
                        "domain": domain,
                        "type": anomaly.anomaly_type,
                        "severity": anomaly.severity,
                        "value": anomaly.value,
                        "detected_at": anomaly.detected_at,
                        "description": getattr(anomaly, "description", None),
                    }
                )

        # Sort by date
        anomalies.sort(key=lambda x: x["detected_at"], reverse=True)
        return anomalies[:20]  # Top 20 most recent

    async def _get_metrics_summary(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, Any]:
        """Get summary statistics for recent metrics."""
        # Query metric types and their aggregates
        query = (
            select(
                HealthMetric.metric_type,
                func.avg(HealthMetric.value).label("avg"),
                func.min(HealthMetric.value).label("min"),
                func.max(HealthMetric.value).label("max"),
                func.count(HealthMetric.id).label("count"),
            )
            .where(
                and_(
                    HealthMetric.user_id == self.user_id,
                    HealthMetric.recorded_at >= start_date,
                    HealthMetric.recorded_at <= end_date,
                )
            )
            .group_by(HealthMetric.metric_type)
        )

        result = await self.db.execute(query)
        rows = result.fetchall()

        return {
            row.metric_type: {
                "avg": round(row.avg, 2) if row.avg else None,
                "min": round(row.min, 2) if row.min else None,
                "max": round(row.max, 2) if row.max else None,
                "count": row.count,
            }
            for row in rows
        }

    def _summarize_aggregates(
        self,
        aggregates: list[DailyAggregate],
    ) -> str:
        """Create a text summary of daily aggregates."""
        if not aggregates:
            return "No recent daily data available."

        lines = []
        for agg in aggregates[:7]:  # Last 7 days
            date_str = agg.date.strftime("%B %d")
            parts = []

            if agg.avg_heart_rate:
                parts.append(f"HR avg {agg.avg_heart_rate:.0f} bpm")
            if agg.total_steps:
                parts.append(f"{agg.total_steps:,} steps")
            if agg.total_sleep_minutes:
                hours = agg.total_sleep_minutes / 60
                parts.append(f"{hours:.1f}h sleep")
            if agg.calories_burned:
                parts.append(f"{agg.calories_burned:.0f} cal burned")

            if parts:
                lines.append(f"{date_str}: {', '.join(parts)}")

        return "\n".join(lines) if lines else "Limited aggregate data available."

    def _summarize_anomalies(
        self,
        anomalies: list[dict[str, Any]],
    ) -> str:
        """Create a text summary of recent anomalies."""
        if not anomalies:
            return "No recent anomalies detected."

        lines = []
        for a in anomalies[:10]:
            date_str = a["detected_at"].strftime("%B %d")
            desc = a.get("description") or f"{a['domain']} {a['type']}"
            lines.append(f"- {date_str}: {desc} (severity: {a['severity']})")

        return "\n".join(lines)

    # =========================================================================
    # Prompt Building
    # =========================================================================

    def _build_augmented_prompt(
        self,
        question: str,
        retrieved_docs: list[dict[str, Any]],
        recent_context: dict[str, Any],
    ) -> str:
        """Build the augmented prompt with retrieved context."""
        prompt_parts = []

        # Add retrieved documents
        if retrieved_docs:
            prompt_parts.append("=== RELEVANT HEALTH RECORDS ===")
            for i, doc in enumerate(retrieved_docs[:7], 1):
                date_info = f" ({doc['date_context']})" if doc.get("date_context") else ""
                prompt_parts.append(f"\n[{i}] {doc['document_type'].upper()}{date_info}")
                prompt_parts.append(doc["content"])
            prompt_parts.append("")

        # Add recent context
        if recent_context.get("daily_summary"):
            prompt_parts.append("=== RECENT DAILY SUMMARY (Last 7 Days) ===")
            prompt_parts.append(recent_context["daily_summary"])
            prompt_parts.append("")

        if recent_context.get("recent_anomalies"):
            prompt_parts.append("=== RECENT HEALTH EVENTS ===")
            prompt_parts.append(recent_context["recent_anomalies"])
            prompt_parts.append("")

        if recent_context.get("metrics_summary"):
            prompt_parts.append("=== METRICS OVERVIEW (Last 7 Days) ===")
            for metric, stats in recent_context["metrics_summary"].items():
                if stats["avg"]:
                    prompt_parts.append(
                        f"- {metric}: avg={stats['avg']}, range={stats['min']}-{stats['max']}, readings={stats['count']}"
                    )
            prompt_parts.append("")

        # Add the user's question
        prompt_parts.append("=== USER QUESTION ===")
        prompt_parts.append(question)

        return "\n".join(prompt_parts)

    # =========================================================================
    # LLM Synthesis
    # =========================================================================

    async def _synthesize_answer(
        self,
        augmented_prompt: str,
        max_tokens: int = 1000,
    ) -> str:
        """Call OpenAI to synthesize the final answer."""
        try:
            response = self.client.chat.completions.create(
                model=self.chat_model,
                messages=[
                    {
                        "role": "system",
                        "content": SYSTEM_PROMPT,
                    },
                    {
                        "role": "user",
                        "content": augmented_prompt,
                    },
                ],
                max_tokens=max_tokens,
                temperature=0.7,
            )

            return response.choices[0].message.content

        except Exception as e:
            logger.error(f"Error calling OpenAI: {e}")
            return (
                "I apologize, but I encountered an issue processing your question. "
                "Please try again, or rephrase your question."
            )

    # =========================================================================
    # Convenience Methods
    # =========================================================================

    async def get_health_insights(self, days: int = 7) -> dict[str, Any]:
        """
        Generate proactive health insights without a specific question.

        Analyzes recent data and surfaces notable observations.
        """
        # Get recent anomalies
        start_date = datetime.now(timezone.utc) - timedelta(days=days)
        anomalies = await self._get_recent_anomalies(start_date)

        # Build dynamic period text based on days parameter
        if days == 1:
            # For daily view, reference the specific date
            target_date = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%B %d")
            period_text = f"on {target_date}"
            period_label = "yesterday"
            stable_message = (
                f"Your health metrics looked great on {target_date}. Keep up the good work!"
            )
        else:
            period_text = f"over the past {days} days"
            period_label = f"last {days} days"
            stable_message = (
                f"Your health metrics have been stable {period_text}. Keep up the great work!"
            )

        if not anomalies:
            return {
                "insights": stable_message,
                "anomalies_count": 0,
                "period": period_label,
            }

        # Build insight prompt
        anomaly_summary = self._summarize_anomalies(anomalies)

        # Customize prompt based on daily vs weekly view
        if days == 1:
            prompt = f"""Based on the following health events from {period_text}, 
provide a brief insight or observation about that day. Be concise and actionable.

{anomaly_summary}

Provide a friendly, focused insight about this single day's data. 
If relevant, mention how it compares to typical patterns."""
        else:
            prompt = f"""Based on the following health events from {period_text}, 
provide 2-3 key insights or observations. Be concise and actionable.

{anomaly_summary}

Provide brief, friendly insights focusing on patterns or areas of attention."""

        try:
            response = self.client.chat.completions.create(
                model=self.chat_model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a helpful health assistant providing brief insights.",
                    },
                    {"role": "user", "content": prompt},
                ],
                max_tokens=300,
                temperature=0.7,
            )

            return {
                "insights": response.choices[0].message.content,
                "anomalies_count": len(anomalies),
                "period": period_label,
            }

        except Exception as e:
            logger.error(f"Error generating insights: {e}")
            error_text = f"Detected {len(anomalies)} notable health event{'s' if len(anomalies) > 1 else ''} {period_text}."
            return {
                "insights": error_text,
                "anomalies_count": len(anomalies),
                "period": period_label,
            }


# =============================================================================
# Factory Function
# =============================================================================


def create_wellness_rag(db: AsyncSession, user_id: UUID) -> WellnessRAG:
    """Create a WellnessRAG instance."""
    return WellnessRAG(db, user_id)
