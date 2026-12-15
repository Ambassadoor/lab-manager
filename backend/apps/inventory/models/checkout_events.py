from django.db import models
from django.db.models import OuterRef
from django.conf import settings


class CheckoutEvent(models.Model):
    ACTION_CHOICES = [("in", "Check In"), ("out", "Check Out")]
    NEWEST_FIRST = ("-timestamp", "-id")

    container = models.ForeignKey("Container", on_delete=models.CASCADE, related_name="events")
    action = models.CharField(max_length=3, choices=ACTION_CHOICES)
    # Set once, when the event is recorded, like WeightReading.recorded_at
    timestamp = models.DateTimeField(auto_now_add=True)
    # Who recorded the event: the logged-in Stockroom worker
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, related_name="events"
    )
    # Who took it (check outs since Oct 2026): a user matched by Lipscomb
    # ID, or for someone not in the system yet, their name and the ID if
    # they gave one, so they can be linked once IDs can be looked up.
    holder = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="held_checkouts",
    )
    holder_name = models.CharField(max_length=150, blank=True)
    holder_lipscomb_id = models.CharField(max_length=11, blank=True)
    related_event = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="check_in_event",
        unique=True,
    )

    @property
    def holder_display(self) -> str:
        """Who has it, for display: the holder, else the name given, else
        (events from before holders were recorded) whoever recorded it."""
        if self.holder is not None:
            return self.holder.full_name
        if self.holder_name:
            return self.holder_name
        return self.user.full_name

    def __str__(self):
        return f"{self.container.name}: {self.action}"


# Shared by DashboardView (checked_out card) and ContainerFilter.checkout_status
# (?checkout_status=out/in) — both need "this container's most recent
# CheckoutEvent.<field>", keyed for use with .annotate(Subquery(...)). Kept as
# one function so the "most recent" tiebreak (order_by("-timestamp")) can't
# drift between the two call sites.
def most_recent_checkout_event_subquery(field: str):
    return (
        CheckoutEvent.objects.filter(container_id=OuterRef("pk"))
        .order_by("-timestamp")
        .values(field)[:1]
    )
