from decimal import Decimal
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
from django.db.models.functions import NullIf, Round

# Container.quantity_unit to grams (mass) or millilitres (volume)
GRAMS_PER_UNIT = {"mg": Decimal("0.001"), "g": Decimal(1), "kg": Decimal(1000)}
ML_PER_UNIT = {"mL": Decimal(1), "L": Decimal(1000)}


def last_weigh_in_subquery(field: str):
    from apps.inventory.models import WeightReading

    return Subquery(
        WeightReading.objects.filter(container_id=OuterRef("pk"))
        .order_by(*WeightReading.NEWEST_FIRST)
        .values(field)[:1]
    )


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
    """Container.percent_remaining as SQL, so lists can filter and sort on
    it. Used through ContainerQuerySet.with_percent_remaining() (restock
    soon, the dashboard) and by the reports app.

    (latest weight - tare) / content mass * 100, rounded to a whole number.
    NULL wherever the property returns None. tests/test_reports_query.py
    checks the two agree; change both together.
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


def _decimal(expression):
    return ExpressionWrapper(expression, output_field=DecimalField())
