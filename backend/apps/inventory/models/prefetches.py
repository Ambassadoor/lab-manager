from django.db.models import Prefetch
from .sds import SDS
from .weight_readings import WeightReading
from .checkout_events import CheckoutEvent


def sds_prefetch():
    return Prefetch(
        "sds",
        queryset=SDS.objects.order_by("container_id", *SDS.NEWEST_FIRST).distinct("container_id"),
        to_attr="latest_sds_rows",
    )


def readings_prefetch():
    return Prefetch(
        "readings",
        queryset=WeightReading.objects.order_by(
            "container_id", *WeightReading.NEWEST_FIRST
        ).distinct("container_id"),
        to_attr="latest_readings",
    )


def events_prefetch():
    return Prefetch(
        "events",
        queryset=CheckoutEvent.objects.select_related("user", "holder")
        .order_by("container_id", *CheckoutEvent.NEWEST_FIRST)
        .distinct("container_id"),
        to_attr="latest_events",
    )
