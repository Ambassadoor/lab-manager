from .base import TimeStampedModel
from django.db import models
from django.contrib.postgres.fields import ArrayField
from simple_history.models import HistoricalRecords


class GHSPictogram(models.TextChoices):
    FLAMMABLE = "flammable", "Flammable"
    OXIDIZING = "oxidizing", "Oxidizing"
    COMPRESSED_GAS = "compressed_gas", "Compressed Gas"
    CORROSIVE = "corrosive", "Corrosive"
    TOXIC = "toxic", "Acute Toxicity"
    HARMFUL = "harmful", "Irritant / Harmful"
    HEALTH_HAZARD = "health_hazard", "Health Hazard"
    EXPLOSIVE = "explosive", "Explosive"
    ENVIRONMENT = "environment", "Environmental Hazard"


class SDS(TimeStampedModel):
    # "Newest" for display. revision_number is text, so "10" sorts below
    # "9" (finding 16 in the code review); NULL revision dates sort first.
    NEWEST_FIRST = ("-revision_date", "-revision_number", "-id")

    # A safety data sheet is specific to a container's actual product (a
    # given chemical from two manufacturers can have two different SDS
    # documents) — not the Chemical in general. A Chemical's "all SDS" view
    # (ChemicalSerializer.get_sds) aggregates across its containers instead
    # of this being a direct FK to Chemical.
    container = models.ForeignKey("Container", on_delete=models.CASCADE, related_name="sds")
    file_name = models.CharField(max_length=255)
    drive_id = models.CharField(max_length=100)
    revision_date = models.DateField(null=True, blank=True)
    # Text, not a number — real-world SDS revision labels aren't always
    # plain integers (the source data this was reconciled against uses
    # "6.7", "8.2" style decimal versioning), so this holds whatever the
    # manufacturer actually calls it rather than lossily coercing it.
    revision_number = models.CharField(max_length=20, null=True, blank=True)
    ghs_pictograms = ArrayField(
        models.CharField(max_length=20, choices=GHSPictogram.choices),
        default=list,
        blank=True,
    )
    # Reserved for a later, separate feature: pushing the file on to a
    # university-wide EHS system (a requirement independent of this
    # project). Not set by anything in this app today.
    is_uploaded = models.BooleanField(default=False)

    # Every change, as on Container: corrections and replacements included
    history = HistoricalRecords(excluded_fields=["updated_at"])

    def __str__(self):
        return self.file_name
