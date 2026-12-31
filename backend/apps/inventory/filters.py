import re

import django_filters as df
from django.db.models import Q, Subquery

from .models import (
    Chemical,
    CheckoutEvent,
    Container,
    LabelTemplate,
    Location,
    SDS,
    descendant_location_ids,
    most_recent_checkout_event_subquery,
)

from .services import get_expiring_soon, get_checked_out, get_restock_soon, get_recently_added

view_choices = (
    ("recently_added", "Recently Added"),
    ("restock_soon", "Restock Soon"),
    ("checked_out", "Checked Out"),
    ("expiring_soon", "Expired/Expiring Soon"),
)


class ContainerFilter(df.FilterSet):
    name = df.CharFilter(lookup_expr="icontains")
    manufacturer = df.CharFilter(lookup_expr="icontains")
    product_num = df.CharFilter(lookup_expr="icontains")
    date_received_after = df.DateFilter(field_name="date_received", lookup_expr="gte")
    date_received_before = df.DateFilter(field_name="date_received", lookup_expr="lte")
    expiration_date_after = df.DateFilter(field_name="expiration_date", lookup_expr="gte")
    expiration_date_before = df.DateFilter(field_name="expiration_date", lookup_expr="lte")
    is_opened = df.BooleanFilter(method="filter_is_opened")
    is_discarded = df.BooleanFilter(method="filter_is_discarded")
    has_estimated_usage = df.BooleanFilter(method="filter_has_estimated_usage")
    checkout_status = df.ChoiceFilter(
        choices=CheckoutEvent.ACTION_CHOICES, method="filter_checkout_status"
    )
    # A location and everything under it (the plain `location` filter is
    # that one location only)
    in_location = df.NumberFilter(method="filter_in_location")
    view = df.ChoiceFilter(choices=view_choices, method="filter_view")

    class Meta:
        model = Container
        # chemical/location (FK) and quantity_unit (choices field) get their
        # exact-match filters auto-generated from the model field type.
        fields = ["name", "manufacturer", "product_num", "chemical", "location", "quantity_unit"]

    def filter_in_location(self, queryset, name, value):
        return queryset.filter(location_id__in=descendant_location_ids(int(value)))

    def filter_is_opened(self, queryset, name, value):
        return queryset.filter(date_opened__isnull=not value)

    def filter_is_discarded(self, queryset, name, value):
        return queryset.filter(date_discarded__isnull=not value)

    def filter_has_estimated_usage(self, queryset, name, value):
        # Mirrors Container.has_estimated_usage — a non-positive tare_weight
        # is treated the same as "missing" (see migration
        # 0026_null_placeholder_zero_tare_weights).
        if value:
            return queryset.filter(tare_weight__gt=0)
        return queryset.filter(Q(tare_weight__isnull=True) | Q(tare_weight__lte=0))

    def filter_checkout_status(self, queryset, name, value):
        most_recent_action = most_recent_checkout_event_subquery("action")
        return queryset.annotate(most_recent_event_action=Subquery(most_recent_action)).filter(
            most_recent_event_action=value
        )

    def filter_view(self, queryset, name, value):
        match value:
            case "recently_added":
                queryset = get_recently_added(queryset)
            case "restock_soon":
                queryset = get_restock_soon(queryset)
            case "checked_out":
                queryset = get_checked_out(queryset)
            case "expiring_soon":
                queryset = get_expiring_soon(queryset)
        return queryset


class ChemicalFilter(df.FilterSet):
    name = df.CharFilter(lookup_expr="icontains")
    cas = df.CharFilter(lookup_expr="icontains")
    formula = df.CharFilter(lookup_expr="icontains")

    class Meta:
        model = Chemical
        # storage_category (FK) and is_organic (BooleanField) auto-generated.
        fields = ["name", "cas", "formula", "storage_category", "is_organic"]


class SDSFilter(df.FilterSet):
    container = df.NumberFilter(field_name="container_id")
    chemical = df.NumberFilter(field_name="container__chemical_id")
    manufacturer = df.CharFilter(field_name="container__manufacturer", lookup_expr="icontains")
    product_num = df.CharFilter(field_name="container__product_num", lookup_expr="icontains")
    search = df.CharFilter(method="filter_search")

    class Meta:
        model = SDS
        # revision_date/revision_number (exact match) auto-generated from
        # the model field types — used by the frontend's pre-submit
        # duplicate check (same chemical + revision date + # already on
        # file), not just the "existing SDS" suggestion list above.
        fields = [
            "container",
            "chemical",
            "manufacturer",
            "product_num",
            "revision_date",
            "revision_number",
            # Every row sharing one Drive file: a correction changes them all,
            # and the correction dialog says how many that is
            "drive_id",
        ]

    # One combined search box covers Chemical name, Product name, CAS #,
    # Product #, and Chem-ID (Container.label, e.g. "CHEM-1143") — matches
    # the single search-box pattern already used for Containers/Chemicals.
    def filter_search(self, queryset, name, value):
        q = (
            Q(container__chemical__name__icontains=value)
            | Q(container__name__icontains=value)
            | Q(container__chemical__cas__icontains=value)
            | Q(container__product_num__icontains=value)
        )
        match = re.fullmatch(r"(?:chem-)?0*(\d+)", value.strip(), re.IGNORECASE)
        if match:
            q |= Q(container_id=int(match.group(1)))
        return queryset.filter(q)


class LocationFilter(df.FilterSet):
    name = df.CharFilter(lookup_expr="icontains")

    class Meta:
        model = Location
        # type (FK) auto-generated. `parent` deliberately not exposed here —
        # LocationView.get_queryset() already forces parent=None for the
        # plain list action, so a parent filter would be a silent no-op there.
        fields = ["name", "type"]


class LabelTemplateFilter(df.FilterSet):
    class Meta:
        model = LabelTemplate
        # Both choices fields — exact-match filters auto-generated from the
        # model field type. `kind` is what the print flow's own lookup
        # (frontend printTemplates.ts) filters by.
        fields = ["kind", "media_width_mm"]
