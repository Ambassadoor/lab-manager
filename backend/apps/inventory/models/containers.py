from decimal import Decimal, DecimalException, ROUND_HALF_UP
from django.conf import settings
from django.db import models
from django.db.models import Max, Subquery
from django.utils import timezone
from simple_history.models import HistoricalRecords
from .base import TimeStampedModel
from .prefetches import sds_prefetch, events_prefetch, readings_prefetch
from .expressions import percent_remaining, GRAMS_PER_UNIT, ML_PER_UNIT


def highest_container_pk_subquery():
    """The highest container id, as a Subquery to annotate onto any queryset.

    It doesn't reference the outer query, so Postgres evaluates it once per
    query rather than once per row. Container.label pads to its width.
    """
    return Subquery(Container.objects.order_by("-pk").values("pk")[:1])


_MISSING = object()


class ContainerQuerySet(models.QuerySet):
    def active(self):
        """Containers still in the inventory: not marked discarded. The
        default manager deliberately includes discarded ones, so a scan, a
        link or the admin can still open them; lists apply this."""
        return self.filter(date_discarded__isnull=True)

    def for_list(self):
        return (
            self.select_related("location")
            .annotate(highest_pk=highest_container_pk_subquery())
            .prefetch_related(sds_prefetch())
        )

    def for_dashboard(self):
        return (
            self.active()
            .with_percent_remaining()
            .select_related("location")
            .annotate(highest_pk=highest_container_pk_subquery())
            .prefetch_related(events_prefetch(), sds_prefetch())
        )

    # Annotates percent_remaining_sql, which Container.percent_remaining then
    # returns. Not named percent_remaining: Django sets annotations as
    # attributes, and that name is a read-only property. Annotating twice
    # (restock soon on the dashboard's queryset) replaces the first one.
    def with_percent_remaining(self):
        return self.annotate(percent_remaining_sql=percent_remaining())

    def for_display(self):
        """Everything ContainerSerializer reads, loaded up front.

        Without this, serializing a list costs several queries per container
        (finding 5 in docs/Post-MVP-Code-Review.md). With it, the cost is a
        fixed handful of queries however many containers there are. Each
        Prefetch fetches only the newest row per container, using Postgres'
        DISTINCT ON, which keeps the first row of each container_id group
        in the given order. The orders match the fallback queries used when
        nothing was prefetched, so both paths return the same rows.
        """
        return (
            self.with_percent_remaining()
            .select_related("location", "discarded_by", "chemical")
            .annotate(highest_pk=highest_container_pk_subquery())
            .prefetch_related(
                readings_prefetch(),
                events_prefetch(),
                sds_prefetch(),
                "chemical__components",
                "chemical__storage_category",
            )
        )


class Container(TimeStampedModel):
    QUANTITY_UNIT_CHOICES = [
        ("mL", "mL"),
        ("L", "L"),
        ("mg", "mg"),
        ("g", "g"),
        ("kg", "kg"),
    ]

    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)

    chemical = models.ForeignKey("Chemical", on_delete=models.DO_NOTHING, related_name="containers")

    location = models.ForeignKey("Location", on_delete=models.PROTECT, related_name="containers")
    barcode = models.CharField(max_length=80, unique=True, null=True, blank=True)

    manufacturer = models.CharField("manufacturer", max_length=50, null=True, blank=True)
    initial_quantity = models.IntegerField("quantity", null=True, blank=True)
    quantity_unit = models.CharField(
        "unit", max_length=2, choices=QUANTITY_UNIT_CHOICES, null=True, blank=True
    )
    product_num = models.CharField("product #", max_length=25, null=True, blank=True)
    date_received = models.DateField("received on", default=timezone.now, null=True, blank=True)
    date_opened = models.DateField("opened on", null=True, blank=True)
    date_discarded = models.DateField("discarded on", null=True, blank=True)
    # Who marked it discarded (Coordinator and up, ContainerView.discard)
    discarded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="discarded_containers",
    )
    # Four decimal places: densities are commonly given as 1.0493 g/mL.
    # Seven digits leaves room for the densest liquids (mercury, 13.534).
    density = models.DecimalField(
        "density/specific gravity",
        max_digits=7,
        decimal_places=4,
        null=True,
        blank=True,
    )
    expiration_date = models.DateField("expires on", null=True, blank=True)
    # The mass of the container when it was added to the database
    initial_weight = models.DecimalField(
        "initial weight", max_digits=8, decimal_places=4, null=True, blank=True
    )
    tare_weight = models.DecimalField(
        "container weight", max_digits=8, decimal_places=4, null=True, blank=True
    )

    objects = ContainerQuerySet.as_manager()
    # Every change, with who made it and the values before (container.history,
    # and the History button in admin). updated_at is left out: it changes
    # on every save, and history_date already says when.
    history = HistoricalRecords(excluded_fields=["updated_at"])

    @property
    def label(self) -> str:
        # Set by for_display() (or highest_container_pk_subquery() elsewhere)
        # so a list pays for this once, not once per container.
        highest_pk = getattr(self, "highest_pk", None)
        if highest_pk is None:
            highest_pk = Container.objects.aggregate(Max("pk"))["pk__max"]
        max_length = len(str(highest_pk))
        return f"CHEM-{self.id:0>{max_length}}"

    @property
    def is_opened(self) -> bool:
        return self.date_opened is not None

    @property
    def initial_content_mass(self) -> Decimal | None:
        """The original contents' mass in grams, the unit the balance
        weighs in: a mass quantity converted to grams, or a volume (mL, L)
        times its density (g/mL). None when it can't be known: no quantity
        or unit, or a volume with no density.
        """
        if self.initial_quantity is None or not self.quantity_unit:
            return None
        quantity = Decimal(self.initial_quantity)
        if self.quantity_unit in GRAMS_PER_UNIT:
            return quantity * GRAMS_PER_UNIT[self.quantity_unit]
        if self.quantity_unit in ML_PER_UNIT and self.density is not None:
            return quantity * ML_PER_UNIT[self.quantity_unit] * self.density
        return None

    @property
    def has_estimated_usage(self) -> bool:
        # A container's tare weight is the weight of the empty container —
        # physically always > 0. Treating a non-positive value the same as
        # "missing" guards against the exact placeholder-zero bug fixed in
        # migration 0026_null_placeholder_zero_tare_weights recurring (e.g.
        # from a future bulk import).
        return self.tare_weight is not None and self.tare_weight > 0

    @property
    def quantity(self) -> str:
        # Both fields are nullable — without these checks an f-string renders
        # a missing value as the literal "None" (e.g. "None None" in the grid).
        # `is None`, not falsiness, so a real quantity of 0 still displays.
        if self.initial_quantity is None:
            return ""
        if not self.quantity_unit:
            return str(self.initial_quantity)
        return f"{self.initial_quantity} {self.quantity_unit}"

    # The newest related row of each kind. for_display() prefetches these
    # for a whole list at once; without it, each is one query.
    def latest_reading(self):
        from .weight_readings import WeightReading

        return _newest(self, "latest_readings", self.readings, WeightReading.NEWEST_FIRST)

    def latest_event(self):
        from .checkout_events import CheckoutEvent

        return _newest(self, "latest_events", self.events, CheckoutEvent.NEWEST_FIRST)

    def latest_sds(self):
        from .sds import SDS

        return _newest(self, "latest_sds_rows", self.sds, SDS.NEWEST_FIRST)

    # Defined twice: here, and as SQL in expressions.percent_remaining(), so
    # lists can filter and sort on it (restock soon, reports). The two must
    # give the same result; test_percent_remaining_annotation_matches_the_property
    # in tests/test_reports_query.py checks they do. Change both together. A
    # dashboard query once used its own formula and undercounted how empty
    # containers were, which is why there is a test rather than trust.
    @property
    def percent_remaining(self):
        """Percentage of the container's original chemical content still
        present, based on its most recent weight reading:
        (current weight - tare weight) / initial content mass * 100. None
        when there isn't enough data yet to compute a meaningful value (no
        reading, no real tare weight, or no derivable content mass).

        A container loaded through with_percent_remaining() returns the
        annotated SQL value, with no query. Otherwise it's computed here,
        which costs a query unless the latest reading was prefetched.
        """
        # A sentinel, not None: None is a real result of the annotation
        percent = getattr(self, "percent_remaining_sql", _MISSING)
        if percent is not _MISSING:
            return percent
        if self.initial_content_mass is None:
            return None
        if self.tare_weight is None or self.tare_weight <= 0:
            return None
        latest = self.latest_reading()
        if latest is None:
            return None
        try:
            mass = self.initial_content_mass
            current_weight = Decimal(str(latest.weight))
            tare_weight = Decimal(str(self.tare_weight))
            result = ((current_weight - tare_weight) / mass) * 100
            return result.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        except DecimalException:
            return None

    def __str__(self):
        return self.name


def _newest(container, prefetched_attr, related_manager, ordering):
    prefetched = getattr(container, prefetched_attr, None)
    if prefetched is not None:
        return prefetched[0] if prefetched else None
    return related_manager.order_by(*ordering).first()
