import operator
import datetime

from datetime import timedelta
from functools import reduce
from apps.inventory.models.containers import Container
from django.db.models import Q
from django.utils import timezone
from decimal import Decimal, InvalidOperation
from apps.reports.operations import ValueKinds
from apps.reports.fields import container_filter_fields, FieldTypes
from apps.reports.registry import empty_rules

operators = {"or": operator.or_, "and": operator.and_}


def convert_to_q(field, operation, value=None):
    path = field.path

    lookup = next((op.lookup for op in field.operations if op.key == operation), None)
    # lookup = operations.get(property_type).get(operation)

    if operation in ["is_empty", "is_not_empty"]:
        rules = field.empty_when if field.empty_when is not None else empty_rules[field.type]
        q = reduce(operator.or_, [Q(**{f"{path}{k}": v}) for k, v in rules.items()])
        if operation == "is_not_empty":
            q = ~q

    elif field.type == FieldTypes.DATE:
        today = timezone.localdate()
        path = f"{path}{'__date' if field.datetime else ''}"
        if operation in ["older_than_days", "within_days"]:
            value = today - timedelta(days=value)
        if field.date_overrides is not None and operation in field.date_overrides:
            override = field.date_overrides[operation]
            rules = override["rules"]
            op = operators[override["operator"]]

            q = reduce(
                op,
                [Q(**{f"{path}{k}": value if v is None else v}) for k, v in rules.items()],
            )
        else:
            q = Q(**{f"{path}{lookup}": value})

    else:
        q = Q(**{f"{path}{lookup}": value})
    return q


def _is_valid_operator(definition):
    invalid_operators = []
    for condition in definition["conditions"]:
        current_field = next(
            (field for field in container_filter_fields if field.key == condition["field"]),
            None,
        )
        operation = condition["op"]
        allowed_operations = current_field.operations
        if operation not in [op.key for op in allowed_operations]:
            invalid_operators.append(
                f"{condition['field']} does not support the {condition['op']} operation."
            )
    if invalid_operators:
        raise ValueError(f"The following invalid operators were submitted: {invalid_operators}")

    return True


def _is_valid_field_key(definition):
    invalid_field_keys = []
    for condition in definition["conditions"]:
        current_field = next(
            (field for field in container_filter_fields if field.key == condition["field"]),
            None,
        )
        if not current_field:
            invalid_field_keys.append(condition["field"])
    if invalid_field_keys:
        raise ValueError(f"The following fields are not supported: {invalid_field_keys}")

    return True


def _check_choices(field, op, value):
    """`is` takes one of the field's choices, `is_any_of` a list of them.

    Without this, a value that isn't a choice silently matches nothing, and
    a string given to `is_any_of` is read as its letters ("mL" → IN ('m', 'L')).
    """
    allowed = [choice for choice, _label in field.choices]
    if op == "is_any_of":
        if not isinstance(value, list) or not value:
            raise ValueError(f"The value for {field.label} must be a list of choices")
        chosen = value
    else:
        chosen = [value]
    invalid = [str(v) for v in chosen if v not in allowed]
    if invalid:
        raise ValueError(
            f"{', '.join(invalid)} is not a choice for {field.label}. "
            f"Choose from: {', '.join(allowed)}"
        )


def _has_necessary_value(definition):
    missing_values = []
    for condition in definition["conditions"]:
        f, o, value = condition.get("field"), condition.get("op"), condition.get("value")
        field = next((ff for ff in container_filter_fields if ff.key == f), None)
        operation = next((op for op in field.operations if op.key == o))
        value_kind = operation.value_kind

        if value is None and value_kind is not ValueKinds.NONE:
            missing_values.append(field.label)
        else:
            match value_kind:
                case ValueKinds.TEXT:
                    if not isinstance(value, str):
                        raise ValueError(f"The value for {field.label} must be a str")
                case ValueKinds.NUMBER:
                    if field.type is FieldTypes.NUMBER:
                        try:
                            Decimal(value)
                        except (InvalidOperation, ValueError, TypeError):
                            raise ValueError(f"The value for {field.label} must be a number")
                    elif field.type is FieldTypes.DATE:
                        try:
                            num = Decimal(value)
                            if not num % 1 == 0 or isinstance(value, str):
                                raise ValueError
                        except (ValueError, TypeError, InvalidOperation):
                            raise ValueError(
                                f"The value for {field.label} must be a whole number when using {o}"
                            )
                        try:
                            # The same conversion convert_to_q makes; past about
                            # 2.7 million years, timedelta overflows
                            timedelta(days=int(num))
                        except OverflowError:
                            raise ValueError(f"{value} days is too many for {field.label}")
                case ValueKinds.DATE:
                    try:
                        datetime.date.fromisoformat(str(value))
                    except ValueError:
                        raise ValueError(f"The value for {field.label} must be a date")
                case ValueKinds.CHOICE:
                    _check_choices(field, o, value)
                    if not isinstance(value, str):
                        raise ValueError(
                            f"The value for {field.label} with the operation {o} must be a string"
                        )
                case ValueKinds.CHOICES:
                    _check_choices(field, o, value)
                    if not isinstance(value, list) or not all(isinstance(c, str) for c in value):
                        raise ValueError("The provided value must be a list of strings")
                case ValueKinds.NONE:
                    if value is not None:
                        raise ValueError(
                            f"No values should be provided for {field.label} when using {o}"
                        )
                case ValueKinds.BOOLEAN:
                    if not isinstance(value, bool):
                        raise ValueError("The provided value should be either True or False")
                case ValueKinds.LOCATION:
                    # TODO: Need to determine how were filtering by location and then create value check here
                    pass
    if missing_values:
        raise ValueError(f"The following fields are missing values: {missing_values}")

    return True


def run_query(definition):
    _is_valid_field_key(definition)
    _is_valid_operator(definition)
    _has_necessary_value(definition)
    queries = []
    annotations = {}
    active_only = True
    for condition in definition["conditions"]:
        if condition["field"] == "date_discarded":
            active_only = False
        field = next(field for field in container_filter_fields if field.key == condition["field"])
        if field.annotation is not None:
            annotations[field.path] = field.annotation()
        operation = condition.get("op")
        value = condition.get("value")

        query = convert_to_q(field, operation, value)
        queries.append(query)

    queryset = Container.objects.active() if active_only else Container.objects

    results = queryset.annotate(**annotations).filter(reduce(operator.and_, queries, Q()))

    return results
