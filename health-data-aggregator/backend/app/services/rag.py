"""Custom RAG (Retrieval Augmented Generation) service."""

from datetime import datetime, timedelta
from typing import List, Optional
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Correlation, DailyAggregate, HealthMetric, Insight
from app.schemas import ChatMessage, ChatResponse
from app.services.bedrock import BedrockService


class RAGService:
    """RAG service for querying health data with AI."""

    def __init__(self, db: AsyncSession, user_id: UUID):
        self.db = db
        self.user_id = user_id
        self.bedrock = BedrockService()

    async def query(
        self,
        question: str,
        context: Optional[List[ChatMessage]] = None,
    ) -> ChatResponse:
        """Query health data using RAG."""
        # Retrieve relevant context
        health_context = await self._retrieve_context(question)

        # Build prompt with context
        system_prompt = self._build_system_prompt(health_context)

        # Generate response using Claude
        response = await self.bedrock.generate(
            system_prompt=system_prompt,
            user_message=question,
            conversation_history=context,
        )

        return ChatResponse(
            response=response["content"],
            sources=health_context.get("sources", []),
            confidence=response.get("confidence"),
        )

    async def _retrieve_context(self, question: str) -> dict:
        """Retrieve relevant health data context based on the question."""
        context = {
            "recent_metrics": [],
            "daily_summary": [],
            "insights": [],
            "correlations": [],
            "sources": [],
        }

        # Get recent daily aggregates
        thirty_days_ago = datetime.utcnow() - timedelta(days=30)

        query = (
            select(DailyAggregate)
            .where(
                and_(
                    DailyAggregate.user_id == self.user_id,
                    DailyAggregate.date >= thirty_days_ago,
                )
            )
            .order_by(DailyAggregate.date.desc())
        )

        result = await self.db.execute(query)
        aggregates = result.scalars().all()

        for agg in aggregates:
            context["daily_summary"].append(
                {
                    "date": agg.date.isoformat(),
                    "steps": agg.total_steps,
                    "avg_heart_rate": agg.avg_heart_rate,
                    "sleep_minutes": agg.total_sleep_minutes,
                    "calories": agg.calories_burned,
                }
            )

        # Get recent insights
        query = (
            select(Insight)
            .where(Insight.user_id == self.user_id)
            .order_by(Insight.created_at.desc())
            .limit(10)
        )

        result = await self.db.execute(query)
        insights = result.scalars().all()

        for insight in insights:
            context["insights"].append(
                {
                    "type": insight.insight_type,
                    "title": insight.title,
                    "description": insight.description,
                    "date": insight.created_at.isoformat(),
                }
            )
            context["sources"].append(
                {
                    "type": "insight",
                    "id": str(insight.id),
                    "title": insight.title,
                }
            )

        # Get correlations
        query = (
            select(Correlation)
            .where(Correlation.user_id == self.user_id)
            .order_by(Correlation.correlation_coefficient.desc())
            .limit(10)
        )

        result = await self.db.execute(query)
        correlations = result.scalars().all()

        for corr in correlations:
            context["correlations"].append(
                {
                    "metrics": f"{corr.metric_a} vs {corr.metric_b}",
                    "coefficient": corr.correlation_coefficient,
                    "strength": corr.strength,
                }
            )

        return context

    def _build_system_prompt(self, context: dict) -> str:
        """Build the system prompt with health data context."""
        prompt = """You are a helpful health data assistant. You have access to the user's health data and can provide insights and answer questions about their health metrics.

Be supportive, informative, and always recommend consulting healthcare professionals for medical advice.

Here is the user's recent health data context:

"""

        if context["daily_summary"]:
            prompt += "## Recent Daily Health Summary (Last 30 Days)\n"
            for day in context["daily_summary"][:7]:  # Last 7 days in detail
                prompt += f"- {day['date']}: {day.get('steps', 'N/A')} steps, "
                prompt += f"HR: {day.get('avg_heart_rate', 'N/A')} bpm, "
                prompt += f"Sleep: {day.get('sleep_minutes', 'N/A')} min\n"
            prompt += "\n"

        if context["insights"]:
            prompt += "## Recent Health Insights\n"
            for insight in context["insights"][:5]:
                prompt += (
                    f"- [{insight['type']}] {insight['title']}: {insight['description'][:200]}\n"
                )
            prompt += "\n"

        if context["correlations"]:
            prompt += "## Discovered Correlations\n"
            for corr in context["correlations"][:5]:
                prompt += f"- {corr['metrics']}: r={corr['coefficient']:.2f} ({corr['strength']})\n"
            prompt += "\n"

        prompt += """
Please answer the user's question based on this health data. If you don't have enough information, say so clearly.
Always be encouraging and focus on actionable insights when possible.
"""

        return prompt
