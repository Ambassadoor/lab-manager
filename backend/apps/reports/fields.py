from functools import partial
from dataclasses import dataclass, field
from apps.inventory.models.containers import GRAMS_PER_UNIT, ML_PER_UNIT
from django.db.models.functions import NullIf, Round
from enum import StrEnum, auto

from apps.inventory.models import Container, most_recent_checkout_event_subquery, WeightReading
from django.db.models import (
    Case,
    DecimalField,
    ExpressionWrapper,
    F,
    OuterRef,
    Subquery,
    Value,
    When,
)

from apps.reports.operations import operations, Operation


class FieldTypes(StrEnum):
    TEXT = auto()
    NUMBER = auto()
    DATE = auto()
    CHOICE = auto()
    BOOLEAN = auto()
    LOCATION = auto()


allowed_operations = {
    FieldTypes.TEXT: ["contains", "equals", "is_empty", "is_not_empty"],
    FieldTypes.NUMBER: ["eq", "lt", "lte", "gt", "gte", "is_empty", "is_not_empty"],
    FieldTypes.DATE: [
        "before",
        "after",
        "on",
        "older_than_days",
        "within_days",
        "is_empty",
        "is_not_empty",
    ],
    FieldTypes.CHOICE: ["choice_is", "is_any_of", "is_empty", "is_not_empty"],
    FieldTypes.BOOLEAN: ["bool_is", "is_empty", "is_not_empty"],
    FieldTypes.LOCATION: ["in", "is_empty", "is_not_empty"],
}


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    path: str
    type: FieldTypes
    choices: list = field(default_factory=list)
    nullable: bool = False
    empty_when: dict | None = None
    date_overrides: dict | None = None
    datetime: bool = False
    annotation: callable | None = None

    @property
    def operations(self) -> list[Operation]:
        return [op for op in operations.values() if op.name in allowed_operations.get(self.type)]


# The creation order of the fields currently dictates the order of the table columns
# Either create them in the desired order or add a order property later

container_name = Field(
    key="name",
    label="Name",
    nullable=False,
    path="name",
    type=FieldTypes.TEXT,
)

container_manufacturer = Field(
    key="manufacturer",
    label="Manufacturer",
    nullable=True,
    path="manufacturer",
    type=FieldTypes.TEXT,
)

container_tare_weight = Field(
    key="tare_weight",
    label="Tare Weight",
    nullable=True,
    path="tare_weight",
    type=FieldTypes.NUMBER,
    empty_when={"__isnull": True, "__lte": 0},
)

container_unit = Field(
    key="unit",
    label="Unit",
    nullable=True,
    path="quantity_unit",
    type=FieldTypes.CHOICE,
    choices=Container.QUANTITY_UNIT_CHOICES,
)

# Null = received before inventory tracking began
container_date_received = Field(
    key="date_received",
    label="Date Received",
    nullable=True,
    path="date_received",
    type=FieldTypes.DATE,
    date_overrides={
        "older_than_days": {"rules": {"__lt": None, "__isnull": True}, "operator": "or"},
        "before": {"rules": {"__lt": None, "__isnull": True}, "operator": "or"},
    },
)

container_date_discarded = Field(
    key="date_discarded",
    label="Date Discarded",
    nullable=True,
    path="date_discarded",
    type=FieldTypes.DATE,
)

container_date_created = Field(
    key="created_at",
    label="Date Created",
    nullable=True,
    path="created_at",
    type=FieldTypes.DATE,
    datetime=True,
)

container_last_checkout = Field(
    key="last_checkout",
    label="Last Time Checked Out",
    nullable=True,
    path="last_checkout",
    type=FieldTypes.DATE,
    datetime=True,
    date_overrides={
        "older_than_days": {"rules": {"__lt": None, "__isnull": True}, "operator": "or"}
    },
    annotation=lambda: Subquery(most_recent_checkout_event_subquery("timestamp")),
)


def last_weigh_in_subquery(field: str):
    return Subquery(
        WeightReading.objects.filter(container_id=OuterRef("pk"))
        .order_by(*WeightReading.NEWEST_FIRST)
        .values(field)[:1]
    )


container_last_weighed = Field(
    key="last_weighed",
    label="Last Time Weighed",
    nullable=True,
    path="last_weighed",
    type=FieldTypes.DATE,
    datetime=True,
    annotation=partial(last_weigh_in_subquery, "recorded_at"),
)

container_current_weight = Field(
    key="current_weight",
    label="Current Weight",
    nullable=True,
    path="current_weight",
    type=FieldTypes.NUMBER,
    empty_when={"__isnull": True},
    annotation=partial(last_weigh_in_subquery, "weight"),
)


def _decimal(expression):
    return ExpressionWrapper(expression, output_field=DecimalField())


def _content_mass():
    """Container.initial_content_mass as SQL: the original contents in grams.

    A mass unit is multiplied by its factor from GRAMS_PER_UNIT; a volume by
    its factor from ML_PER_UNIT and then by the density. A row matching no
    When (no unit) gets the Case's default, NULL, and a missing quantity or
    density makes the product NULL, the same cases where the property
    returns None.
    """
    # initial_quantity is an integer and the factors are decimals; Django
    # won't guess the type of mixed arithmetic, so ExpressionWrapper states it
    by_mass = [
        When(quantity_unit=unit, then=_decimal(F("initial_quantity") * Value(factor)))
        for unit, factor in GRAMS_PER_UNIT.items()
    ]
    by_volume = [
        When(
            quantity_unit=unit,
            then=_decimal(F("initial_quantity") * Value(factor) * F("density")),
        )
        for unit, factor in ML_PER_UNIT.items()
    ]
    return Case(*by_mass, *by_volume, output_field=DecimalField())


def percent_remaining():
    """Container.percent_remaining as SQL, so reports can filter on it.

    (latest weight - tare) / content mass * 100, rounded to a whole number.
    NULL wherever the property returns None. tests/test_reports_query.py
    checks the two agree.
    """
    latest_weight = last_weigh_in_subquery("weight")
    # Postgres raises an error on division by zero rather than returning
    # NULL; NullIf turns a zero content mass into NULL first
    content_mass = NullIf(_content_mass(), Value(0))
    percent = _decimal((latest_weight - F("tare_weight")) / content_mass * Value(100))
    return Case(
        # A tare of 0 or less counts as missing (Container.has_estimated_usage)
        When(tare_weight__lte=0, then=Value(None)),
        default=Round(percent),
        output_field=DecimalField(),
    )


container_percent_remaining = Field(
    key="percent_remaining",
    label="Percent Remaining",
    nullable=True,
    # Not "percent_remaining": Django sets each annotation as an attribute on
    # the returned containers, and that name is Container's read-only property
    path="percent_remaining_sql",
    type=FieldTypes.NUMBER,
    annotation=percent_remaining,
)

container_filter_fields = [var for var in globals().values() if isinstance(var, Field)]
