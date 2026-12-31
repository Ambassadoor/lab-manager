from django.db import models
from django.conf import settings


class WeightReading(models.Model):
    # Newest first; id breaks ties between readings saved in the same instant.
    NEWEST_FIRST = ("-recorded_at", "-id")

    container = models.ForeignKey("Container", on_delete=models.CASCADE, related_name="readings")
    weight = models.DecimalField(max_digits=8, decimal_places=4)
    # Set once, when the reading is made (auto_now would reset it on every
    # save, rewriting history)
    recorded_at = models.DateTimeField(auto_now_add=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, related_name="readings"
    )

    def __str__(self):
        return f"{self.container.name}: {self.weight}"
