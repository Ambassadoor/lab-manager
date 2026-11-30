from apps.reports.fields import container_filter_fields
from apps.reports.operations import operations
from apps.reports.fields import FieldTypes

type_operations = {}
for op in operations.values():
    if op.value_kind.value not in type_operations.keys():
        type_operations[op.value_kind.value] = [op]
    else:
        type_operations[op.value_kind.value].append(op)

empty_rules = {
    FieldTypes.TEXT: {"__isnull": True, "__iexact": ""},
    FieldTypes.NUMBER: {"__isnull": True},
    FieldTypes.DATE: {"__isnull": True},
    FieldTypes.CHOICE: {"__isnull": True},
    FieldTypes.BOOLEAN: {"__isnull": True},
    # TODO: Need to set a default Location empty ruleset once the lookup for it is decided
}


def _check_registry(fields, operations):
    missing_keys = []
    for name, member in FieldTypes.__members__.items():
        if member.value not in operations:
            missing_keys.append(name)
    if missing_keys:
        raise KeyError(f"type_operations missing key(s): {missing_keys}")

    seen = set()
    duplicates = []

    for f in fields:
        if f.key in seen:
            duplicates.append(f.key)
        else:
            seen.add(f.key)
    if duplicates:
        raise ValueError(
            f"Fields must have unique keys. The following duplicates were found: {duplicates}"
        )


_check_registry(container_filter_fields, type_operations)


def return_registry():
    formatted = []
    for f in container_filter_fields:
        formatted.append(
            {
                "key": f.key,
                "label": f.label,
                "type": f.type,
                "operations": [op.to_dict() for op in f.operations],
                "choices": [{"value": value, "label": label} for value, label in f.choices]
                if f.choices
                else [],
            }
        )
    return formatted
