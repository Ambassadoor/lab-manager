from rest_framework import serializers
from apps.reports.registry import FieldTypes
from apps.reports.operations import ValueKinds
from drf_spectacular.utils import extend_schema_field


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
