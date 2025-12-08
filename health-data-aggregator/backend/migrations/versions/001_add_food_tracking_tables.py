"""Add food tracking tables

Revision ID: 001_food_tracking
Revises:
Create Date: 2025-01-15

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "001_food_tracking"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create food_diaries table
    op.create_table(
        "food_diaries",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("total_calories", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_carbohydrates", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_fat", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_protein", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_sodium", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_sugar", sa.Float(), nullable=False, server_default="0"),
        sa.Column("calorie_goal", sa.Float(), nullable=True),
        sa.Column("carbohydrate_goal", sa.Float(), nullable=True),
        sa.Column("fat_goal", sa.Float(), nullable=True),
        sa.Column("protein_goal", sa.Float(), nullable=True),
        sa.Column("sodium_goal", sa.Float(), nullable=True),
        sa.Column("sugar_goal", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_food_diaries_user_id", "food_diaries", ["user_id"], unique=False)
    op.create_index("ix_food_diaries_date", "food_diaries", ["date"], unique=False)
    op.create_index("ix_food_diaries_user_date", "food_diaries", ["user_id", "date"], unique=True)

    # Create food_meals table
    op.create_table(
        "food_meals",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("diary_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("meal_type", sa.String(length=50), nullable=False),
        sa.Column("total_calories", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_carbohydrates", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_fat", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_protein", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_sodium", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_sugar", sa.Float(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["diary_id"], ["food_diaries.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_food_meals_diary_id", "food_meals", ["diary_id"], unique=False)
    op.create_index("ix_food_meals_meal_type", "food_meals", ["meal_type"], unique=False)

    # Create food_items table
    op.create_table(
        "food_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("meal_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=500), nullable=False),
        sa.Column("serving_text", sa.String(length=200), nullable=True),
        sa.Column("calories", sa.Float(), nullable=False, server_default="0"),
        sa.Column("carbohydrates", sa.Float(), nullable=False, server_default="0"),
        sa.Column("fat", sa.Float(), nullable=False, server_default="0"),
        sa.Column("protein", sa.Float(), nullable=False, server_default="0"),
        sa.Column("sodium", sa.Float(), nullable=False, server_default="0"),
        sa.Column("sugar", sa.Float(), nullable=False, server_default="0"),
        sa.Column("fiber", sa.Float(), nullable=True),
        sa.Column("cholesterol", sa.Float(), nullable=True),
        sa.Column("saturated_fat", sa.Float(), nullable=True),
        sa.Column("trans_fat", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["meal_id"], ["food_meals.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_food_items_meal_id", "food_items", ["meal_id"], unique=False)
    op.create_index("ix_food_items_name", "food_items", ["name"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_food_items_name", table_name="food_items")
    op.drop_index("ix_food_items_meal_id", table_name="food_items")
    op.drop_table("food_items")

    op.drop_index("ix_food_meals_meal_type", table_name="food_meals")
    op.drop_index("ix_food_meals_diary_id", table_name="food_meals")
    op.drop_table("food_meals")

    op.drop_index("ix_food_diaries_user_date", table_name="food_diaries")
    op.drop_index("ix_food_diaries_date", table_name="food_diaries")
    op.drop_index("ix_food_diaries_user_id", table_name="food_diaries")
    op.drop_table("food_diaries")
