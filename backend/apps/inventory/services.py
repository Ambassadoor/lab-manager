from datetime import timedelta
from django.utils import timezone
from django.db.models import Subquery
from .models import most_recent_checkout_event_subquery

RESTOCK_PERCENT = 10


def get_recently_added(queryset):
    thirty_days_ago = timezone.localdate() - timedelta(days=30)
    recently_added = queryset.filter(
        date_received__isnull=False, date_received__gte=thirty_days_ago
    ).order_by("-date_received")

    return recently_added


def get_checked_out(queryset):
    checked_out = (
        queryset.annotate(
            most_recent_event=Subquery(most_recent_checkout_event_subquery("timestamp"))
        )
        .annotate(most_recent_event_action=Subquery(most_recent_checkout_event_subquery("action")))
        .order_by("-most_recent_event")
        .filter(most_recent_event_action="out")
    )

    return checked_out


# Lowest first. In SQL (ContainerQuerySet.with_percent_remaining), so it
# filters and sorts in the database and stays lazy for search and the other
# filters. A NULL percentage fails <=, so containers without enough data to
# compute one drop out. pk breaks ties.
def get_restock_soon(queryset):
    restock_soon = (
        queryset.with_percent_remaining()
        .filter(percent_remaining_sql__lte=RESTOCK_PERCENT)
        .order_by("percent_remaining_sql", "pk")
    )

    return restock_soon


def get_expiring_soon(queryset):
    thirty_days_from_now = timezone.localdate() + timedelta(days=30)
    expiring_soon = queryset.filter(
        expiration_date__isnull=False, expiration_date__lte=thirty_days_from_now
    ).order_by("expiration_date")

    return expiring_soon
