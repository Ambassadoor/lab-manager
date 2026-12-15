from datetime import timedelta
from django.utils import timezone
from django.db.models import Subquery, Case, When, IntegerField
from .models import most_recent_checkout_event_subquery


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


def get_restock_soon(queryset):
    # percent_remaining isn't a plain DB column — see
    # Container.percent_remaining's docstring for why it can't reduce to
    # a single SQL expression (this replaced a version that tried
    # anyway, with a formula quietly different from the real one).
    # Narrowed to containers that could plausibly qualify before
    # evaluating the property, so this isn't done for every container
    # in the database. for_dashboard prefetches each candidate's latest
    # reading, so scoring them costs no query per container.
    candidates = (
        queryset.filter(readings__isnull=False, tare_weight__gt=0)
        .distinct()
        # Ties on percent_remaining keep this order, so which containers
        # make the top five doesn't depend on unspecified row order.
        .order_by("pk")
    )
    scored = [(c, c.percent_remaining) for c in candidates]
    low_on_stock = sorted(
        (pair for pair in scored if pair[1] is not None and pair[1] <= 10),
        key=lambda pair: pair[1],
    )
    restock_soon = [c for c, _ in low_on_stock]
    ranked_ids = [c.id for c in restock_soon]

    position = Case(
        *[When(pk=pk, then=i) for i, pk in enumerate(ranked_ids)], output_field=IntegerField()
    )
    return queryset.filter(pk__in=ranked_ids).annotate(rank=position).order_by("rank")


def get_expiring_soon(queryset):
    thirty_days_from_now = timezone.localdate() + timedelta(days=30)
    expiring_soon = queryset.filter(
        expiration_date__isnull=False, expiration_date__lte=thirty_days_from_now
    ).order_by("expiration_date")

    return expiring_soon
