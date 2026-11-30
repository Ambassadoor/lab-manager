from rest_framework import serializers
from apps.reports.registry import FieldTypes
from apps.reports.operations import ValueKinds
from drf_spectacular.utils import extend_schema_field
from apps.inventory.models import Container


@extend_schema_field(
    {
        "oneOf": [
            {"type": "string"},
            {"type": "number"},
            {"type": "boolean"},
            {"type": "array", "items": {"type": "string"}},
        ]
    }
)
class ConditionValueField(serializers.JSONField):
    pass


class QueryConditionSerializer(serializers.Serializer):
    field = serializers.CharField()
    op = serializers.CharField()
    value = ConditionValueField(required=False, allow_null=True)


class QueryRequestSerializer(serializers.Serializer):
    conditions = QueryConditionSerializer(many=True)


class RegistryChoicesSerializer(serializers.Serializer):
    value = serializers.CharField()
    label = serializers.CharField()


class OperationsSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    value_kind = serializers.ChoiceField(choices=ValueKinds)


class RegistryResponseSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    type = serializers.ChoiceField(choices=FieldTypes)
    operations = OperationsSerializer(many=True)
    choices = RegistryChoicesSerializer(many=True)


class ReadOnlyModelSerializer(serializers.ModelSerializer):
    def get_fields(self, *args, **kwargs):
        fields = super().get_fields(*args, **kwargs)

        # Setting allow_null to true for all fields so missing values are returned null rather than skipped
        for field in fields.values():
            field.read_only = True
            field.allow_null = True
        return fields


class ContainerReportSerializer(ReadOnlyModelSerializer):
    created_at = serializers.DateTimeField(format="%Y-%m-%d")
    last_checkout = serializers.DateTimeField(format="%Y-%m-%d", source="latest_event.timestamp")
    last_weighed = serializers.DateTimeField(format="%Y-%m-%d", source="latest_reading.recorded_at")
    current_weight = serializers.DecimalField(
        max_digits=8, decimal_places=4, source="latest_reading.weight"
    )
    location = serializers.CharField(source="location.full_path")
    unit = serializers.CharField(source="quantity_unit")
    percent_remaining = serializers.FloatField()

    class Meta:
        model = Container
        fields = [
            "id",
            "slug",
            "label",
            "name",
            "manufacturer",
            "tare_weight",
            "date_received",
            "unit",
            "date_discarded",
            "created_at",
            "last_checkout",
            "last_weighed",
            "current_weight",
            "percent_remaining",
            "location",
        ]
