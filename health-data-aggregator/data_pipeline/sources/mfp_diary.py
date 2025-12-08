"""
MyFitnessPal Diary Source - Source connector for MFP food diary TSV files.

Parses TSV files from Kaggle MFP dataset with structure:
- user_id: User identifier
- date: Date in d/m/yyyy format
- meals: JSON with meal breakdown
- daily_totals: JSON with daily nutrition totals
"""

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator, Dict, Any, Optional, List, Generator

from .base import DataSource, SourceConfig, HealthRecord


@dataclass
class FoodItemData:
    """Data class for a single food item."""

    name: str
    serving_text: Optional[str] = None
    calories: float = 0.0
    carbohydrates: float = 0.0
    fat: float = 0.0
    protein: float = 0.0
    sodium: float = 0.0
    sugar: float = 0.0


@dataclass
class FoodMealData:
    """Data class for a meal containing food items."""

    meal_type: str  # breakfast, lunch, dinner, snacks
    items: List[FoodItemData] = field(default_factory=list)
    total_calories: float = 0.0
    total_carbohydrates: float = 0.0
    total_fat: float = 0.0
    total_protein: float = 0.0
    total_sodium: float = 0.0
    total_sugar: float = 0.0


@dataclass
class FoodDiaryData:
    """Data class for a daily food diary."""

    user_id: str
    date: datetime
    meals: List[FoodMealData] = field(default_factory=list)
    total_calories: float = 0.0
    total_carbohydrates: float = 0.0
    total_fat: float = 0.0
    total_protein: float = 0.0
    total_sodium: float = 0.0
    total_sugar: float = 0.0
    # Goals from MFP
    calorie_goal: Optional[float] = None
    carbohydrate_goal: Optional[float] = None
    fat_goal: Optional[float] = None
    protein_goal: Optional[float] = None
    sodium_goal: Optional[float] = None
    sugar_goal: Optional[float] = None


class MFPDiarySource(DataSource):
    """Source connector for MyFitnessPal diary TSV files."""

    # Mapping from MFP nutrient keys to our metric types
    NUTRIENT_MAPPING = {
        "Calories": "calories",
        "Carbs": "carbohydrates",  # MFP uses "Carbs" not "Carbohydrates"
        "Fat": "fat",
        "Protein": "protein",
        "Sodium": "sodium",
        "Sugar": "sugar",
    }

    # Units for each nutrient
    NUTRIENT_UNITS = {
        "calories": "kcal",
        "carbohydrates": "g",
        "fat": "g",
        "protein": "g",
        "sodium": "mg",
        "sugar": "g",
    }

    # TSV column indices (no header row)
    COL_USER_ID = 0
    COL_DATE = 1
    COL_MEALS = 2
    COL_DAILY_TOTALS = 3

    def __init__(self, file_path: str, user_id: str = None, config: Optional[SourceConfig] = None):
        """
        Initialize MFP diary source.

        Args:
            file_path: Path to the TSV file
            user_id: User ID to assign to all records (if None, uses pipeline adapter's user_id)
            config: Optional source configuration
        """
        super().__init__(
            config
            or SourceConfig(
                name="mfp_diary",
                source_type="mfp_diary",
                enabled=True,
            )
        )
        self.file_path = Path(file_path)
        self.user_id = user_id  # User ID to assign to all records
        self._connected = False
        self._records: List[Dict[str, Any]] = []

    async def connect(self) -> bool:
        """Load and parse the TSV file (no header row)."""
        try:
            if not self.file_path.exists():
                return False

            self._records = []
            with open(self.file_path, "r", encoding="utf-8") as f:
                reader = csv.reader(f, delimiter="\t")
                for row in reader:
                    if len(row) >= 4:  # Ensure we have all columns
                        self._records.append(
                            {
                                "user_id": row[self.COL_USER_ID],
                                "date": row[self.COL_DATE],
                                "meals": row[self.COL_MEALS],
                                "daily_totals": row[self.COL_DAILY_TOTALS],
                            }
                        )

            self._connected = True
            return True
        except Exception as e:
            self._connected = False
            return False

    async def disconnect(self) -> None:
        """Clean up resources."""
        self._records = []
        self._connected = False

    async def fetch_data(
        self,
        user_id: str = None,
        start_date: datetime = None,
        end_date: datetime = None,
        metric_types: Optional[List[str]] = None,
    ) -> AsyncIterator[HealthRecord]:
        """
        Fetch nutrition data from MFP diary.

        Args:
            user_id: Optional user ID (ignored, uses ID from file)
            start_date: Optional start date filter
            end_date: Optional end date filter
            metric_types: Optional filter for specific metric types

        Yields:
            HealthRecord objects for each nutrient metric
        """
        if not self._connected:
            await self.connect()

        for row in self._records:
            try:
                records = self._parse_row(row)

                for record in records:
                    # Apply date filters if provided
                    if start_date and record.recorded_at < start_date:
                        continue
                    if end_date and record.recorded_at > end_date:
                        continue
                    # Apply metric type filter if provided
                    if metric_types and record.metric_type not in metric_types:
                        continue

                    yield record

            except Exception as e:
                # Skip malformed rows but log error
                continue

    async def stream_data(
        self,
        user_id: str,
        start_date: datetime,
        end_date: datetime,
    ) -> Generator[HealthRecord, None, None]:
        """
        Stream nutrition data from MFP diary.

        This method is required by the base class but we delegate to fetch_data.

        Args:
            user_id: User identifier (ignored, uses ID from file)
            start_date: Start of date range
            end_date: End of date range

        Yields:
            Health records one at a time
        """
        async for record in self.fetch_data(user_id, start_date, end_date):
            yield record

    def _parse_row(self, row: Dict[str, Any]) -> List[HealthRecord]:
        """
        Parse a single TSV row into multiple HealthRecord objects.

        Each row produces up to 6 records (one per nutrient).
        The daily_totals JSON has structure:
        {"total": [{"name": "Calories", "value": 2924}, ...], "goal": [...]}

        Args:
            row: Dictionary with user_id, date, meals, daily_totals

        Returns:
            List of HealthRecord objects
        """
        records = []

        # Parse date (format: YYYY-MM-DD)
        recorded_at = self._parse_mfp_date(row.get("date", ""))
        if not recorded_at:
            return records

        # Use configured user_id (ignore file's user_id like GenericFileSource)
        user_id = self.user_id or "unknown"

        # Parse daily_totals JSON
        daily_totals_str = row.get("daily_totals", "{}")
        try:
            daily_totals = json.loads(daily_totals_str)
        except json.JSONDecodeError:
            return records

        # Extract totals from the "total" array
        totals_list = daily_totals.get("total", [])
        if not isinstance(totals_list, list):
            return records

        # Convert to dict for easy lookup: {"Calories": 2924, "Carbs": 340, ...}
        totals_dict = {}
        for item in totals_list:
            if isinstance(item, dict) and "name" in item and "value" in item:
                totals_dict[item["name"]] = item["value"]

        # Create a record for each nutrient
        for mfp_key, metric_type in self.NUTRIENT_MAPPING.items():
            if mfp_key in totals_dict:
                value = totals_dict[mfp_key]

                # Handle string values (remove commas, convert to float)
                if isinstance(value, str):
                    value = value.replace(",", "")
                    try:
                        value = float(value)
                    except ValueError:
                        continue

                records.append(
                    HealthRecord(
                        user_id=user_id,
                        metric_type=metric_type,
                        value=float(value),
                        unit=self.NUTRIENT_UNITS[metric_type],
                        recorded_at=recorded_at,
                        source="myfitnesspal",
                        metadata={
                            "data_source": "mfp_diary",
                            "original_key": mfp_key,
                        },
                    )
                )

        return records

        return records

    def read_all_sync(
        self, user_id: str, metric_types: Optional[List[str]] = None
    ) -> List[HealthRecord]:
        """
        Synchronously read all records from TSV file.

        This is a convenience method for non-async contexts and provides
        consistency with GenericFileSource interface.

        Args:
            user_id: User identifier to assign to all records
            metric_types: Optional filter for specific metric types

        Returns:
            List of health records
        """
        # Temporarily set user_id for parsing
        original_user_id = self.user_id
        self.user_id = user_id

        records = []

        # Parse file if not already loaded
        if not self._records:
            with open(self.file_path, "r", encoding="utf-8") as f:
                reader = csv.reader(f, delimiter="\t")
                for row in reader:
                    if len(row) >= 4:
                        self._records.append(
                            {
                                "user_id": row[self.COL_USER_ID],
                                "date": row[self.COL_DATE],
                                "meals": row[self.COL_MEALS],
                                "daily_totals": row[self.COL_DAILY_TOTALS],
                            }
                        )

        # Parse all rows
        for row in self._records:
            parsed = self._parse_row(row)
            for record in parsed:
                if metric_types and record.metric_type not in metric_types:
                    continue
                records.append(record)

        # Restore original user_id
        self.user_id = original_user_id

        return records

    @staticmethod
    def _parse_mfp_date(date_str: str) -> Optional[datetime]:
        """
        Parse MFP date format (YYYY-MM-DD) and return UTC datetime.

        Args:
            date_str: Date string from MFP file

        Returns:
            timezone-aware datetime object or None if parsing fails
        """
        if not date_str:
            return None

        try:
            # Primary format: YYYY-MM-DD
            dt = datetime.strptime(date_str, "%Y-%m-%d")
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass

        try:
            # Fallback: d/m/yyyy format
            dt = datetime.strptime(date_str, "%d/%m/%Y")
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass

        return None

    async def health_check(self) -> bool:
        """Check if the source file exists and is readable."""
        return self.file_path.exists() and self.file_path.is_file()

    def _parse_food_item(self, dish: Dict[str, Any]) -> FoodItemData:
        """
        Parse a single food item (dish) from MFP meals JSON.

        MFP dish structure (actual format from Kaggle data):
        {
            "name": "my - McDonalds Espresso Pronto® Flat White, 2 TALL",
            "nutritions": [
                {"name": "Calories", "value": "412"},
                {"name": "Carbs", "value": "29"},
                {"name": "Fat", "value": "24"},
                {"name": "Protein", "value": "21"},
                {"name": "Sodium", "value": "258"},
                {"name": "Sugar", "value": "29"}
            ]
        }

        Args:
            dish: Dictionary with dish data

        Returns:
            FoodItemData object
        """
        # Parse name and serving from "name" field
        dish_str = dish.get("name", dish.get("dish", "Unknown"))
        name = dish_str
        serving_text = None

        # Try to split name and serving (e.g., "Greek Yogurt, 1 cup")
        if "," in dish_str:
            parts = dish_str.split(",", 1)
            name = parts[0].strip()
            serving_text = parts[1].strip() if len(parts) > 1 else None

        # Parse nutritions from list format
        nutritions = dish.get("nutritions", [])
        nutrition_dict = {}

        if isinstance(nutritions, list):
            for item in nutritions:
                if isinstance(item, dict) and "name" in item and "value" in item:
                    nutrition_dict[item["name"]] = self._parse_nutrient_value(item["value"])

        # Also support flat format (for backward compatibility)
        if not nutrition_dict:
            nutrition_dict = {
                "Calories": self._parse_nutrient_value(dish.get("Calories", 0)),
                "Carbs": self._parse_nutrient_value(dish.get("Carbs", 0)),
                "Fat": self._parse_nutrient_value(dish.get("Fat", 0)),
                "Protein": self._parse_nutrient_value(dish.get("Protein", 0)),
                "Sodium": self._parse_nutrient_value(dish.get("Sodium", 0)),
                "Sugar": self._parse_nutrient_value(dish.get("Sugar", 0)),
            }

        return FoodItemData(
            name=name,
            serving_text=serving_text,
            calories=nutrition_dict.get("Calories", 0.0),
            carbohydrates=nutrition_dict.get("Carbs", 0.0),
            fat=nutrition_dict.get("Fat", 0.0),
            protein=nutrition_dict.get("Protein", 0.0),
            sodium=nutrition_dict.get("Sodium", 0.0),
            sugar=nutrition_dict.get("Sugar", 0.0),
        )

    def _parse_meal(self, meal_type: str, dishes: List[Dict[str, Any]]) -> FoodMealData:
        """
        Parse a meal (breakfast, lunch, etc.) from MFP data.

        Args:
            meal_type: Type of meal (breakfast, lunch, dinner, snacks)
            dishes: List of dish dictionaries

        Returns:
            FoodMealData with items and totals
        """
        items = [self._parse_food_item(dish) for dish in dishes]

        # Calculate totals from items
        meal = FoodMealData(
            meal_type=meal_type,
            items=items,
            total_calories=sum(item.calories for item in items),
            total_carbohydrates=sum(item.carbohydrates for item in items),
            total_fat=sum(item.fat for item in items),
            total_protein=sum(item.protein for item in items),
            total_sodium=sum(item.sodium for item in items),
            total_sugar=sum(item.sugar for item in items),
        )

        return meal

    def _parse_goals(self, daily_totals: Dict[str, Any]) -> Dict[str, Optional[float]]:
        """
        Parse nutrition goals from daily_totals JSON.

        Args:
            daily_totals: Daily totals dictionary with "goal" key

        Returns:
            Dictionary of goal values by nutrient
        """
        goals = {}
        goals_list = daily_totals.get("goal", [])

        if isinstance(goals_list, list):
            for item in goals_list:
                if isinstance(item, dict) and "name" in item and "value" in item:
                    name = item["name"]
                    value = self._parse_nutrient_value(item["value"])

                    if name == "Calories":
                        goals["calorie_goal"] = value
                    elif name == "Carbs":
                        goals["carbohydrate_goal"] = value
                    elif name == "Fat":
                        goals["fat_goal"] = value
                    elif name == "Protein":
                        goals["protein_goal"] = value
                    elif name == "Sodium":
                        goals["sodium_goal"] = value
                    elif name == "Sugar":
                        goals["sugar_goal"] = value

        return goals

    def _parse_diary_entry(self, row: Dict[str, Any]) -> Optional[FoodDiaryData]:
        """
        Parse a full diary entry with meals and items.

        Args:
            row: Raw row from TSV file

        Returns:
            FoodDiaryData object or None if parsing fails
        """
        # Parse date
        recorded_at = self._parse_mfp_date(row.get("date", ""))
        if not recorded_at:
            return None

        user_id = self.user_id or "unknown"

        # Parse meals JSON
        meals_str = row.get("meals", "[]")
        try:
            meals_json = json.loads(meals_str)
        except json.JSONDecodeError:
            meals_json = []

        # Parse daily_totals JSON
        daily_totals_str = row.get("daily_totals", "{}")
        try:
            daily_totals = json.loads(daily_totals_str)
        except json.JSONDecodeError:
            daily_totals = {}

        # Parse meals - MFP structure is a list of meal objects:
        # [{"meal": "Breakfast", "dishes": [...], "sequence": 1}, ...]
        meals = []

        if isinstance(meals_json, list):
            for meal_obj in meals_json:
                if isinstance(meal_obj, dict):
                    meal_type = meal_obj.get("meal", "unknown").lower()
                    dishes = meal_obj.get("dishes", [])
                    if dishes and isinstance(dishes, list):
                        meal = self._parse_meal(meal_type, dishes)
                        if meal.items:  # Only add meals with items
                            meals.append(meal)
        elif isinstance(meals_json, dict):
            # Fallback: old format where meals is {"Breakfast": [...], ...}
            meal_types = ["Breakfast", "Lunch", "Dinner", "Snacks"]
            for meal_type in meal_types:
                dishes = meals_json.get(meal_type, [])
                if dishes and isinstance(dishes, list):
                    meal = self._parse_meal(meal_type.lower(), dishes)
                    if meal.items:
                        meals.append(meal)

        # Parse totals
        totals_dict = {}
        totals_list = daily_totals.get("total", [])
        if isinstance(totals_list, list):
            for item in totals_list:
                if isinstance(item, dict) and "name" in item and "value" in item:
                    totals_dict[item["name"]] = self._parse_nutrient_value(item["value"])

        # Parse goals
        goals = self._parse_goals(daily_totals)

        return FoodDiaryData(
            user_id=user_id,
            date=recorded_at,
            meals=meals,
            total_calories=totals_dict.get("Calories", 0.0),
            total_carbohydrates=totals_dict.get("Carbs", 0.0),
            total_fat=totals_dict.get("Fat", 0.0),
            total_protein=totals_dict.get("Protein", 0.0),
            total_sodium=totals_dict.get("Sodium", 0.0),
            total_sugar=totals_dict.get("Sugar", 0.0),
            calorie_goal=goals.get("calorie_goal"),
            carbohydrate_goal=goals.get("carbohydrate_goal"),
            fat_goal=goals.get("fat_goal"),
            protein_goal=goals.get("protein_goal"),
            sodium_goal=goals.get("sodium_goal"),
            sugar_goal=goals.get("sugar_goal"),
        )

    @staticmethod
    def _parse_nutrient_value(value: Any) -> float:
        """
        Parse a nutrient value from MFP data.

        Handles strings with commas, floats, ints.

        Args:
            value: Raw value from MFP JSON

        Returns:
            Float value
        """
        if value is None:
            return 0.0

        if isinstance(value, (int, float)):
            return float(value)

        if isinstance(value, str):
            # Remove commas and try to convert
            try:
                return float(value.replace(",", ""))
            except ValueError:
                return 0.0

        return 0.0

    def fetch_food_diaries(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[FoodDiaryData]:
        """
        Fetch all food diary entries with full meal and item details.

        This is the main method for getting food-level data (not just daily totals).

        Args:
            start_date: Optional start date filter
            end_date: Optional end date filter

        Returns:
            List of FoodDiaryData objects with nested meals and items
        """
        # Ensure file is loaded
        if not self._records:
            with open(self.file_path, "r", encoding="utf-8") as f:
                reader = csv.reader(f, delimiter="\t")
                for row in reader:
                    if len(row) >= 4:
                        self._records.append(
                            {
                                "user_id": row[self.COL_USER_ID],
                                "date": row[self.COL_DATE],
                                "meals": row[self.COL_MEALS],
                                "daily_totals": row[self.COL_DAILY_TOTALS],
                            }
                        )

        diaries = []
        for row in self._records:
            diary = self._parse_diary_entry(row)
            if diary is None:
                continue

            # Apply date filters
            if start_date and diary.date < start_date:
                continue
            if end_date and diary.date > end_date:
                continue

            diaries.append(diary)

        return diaries
