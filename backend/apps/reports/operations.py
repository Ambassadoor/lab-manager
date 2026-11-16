from enum import StrEnum, auto
from dataclasses import dataclass, asdict


class ValueKinds(StrEnum):
    TEXT = auto()
    NUMBER = auto()
    DATE = auto()
    CHOICE = auto()
    CHOICES = auto()
    NONE = auto()
    BOOLEAN = auto()
    LOCATION = auto()


@dataclass(frozen=True)
class Operation:
    key: str
    label: str
    value_kind: str
    name: str | None = None
    lookup: str | None = None

    def __post_init__(self):
        if not self.name:
            object.__setattr__(self, "name", self.key)

    def to_dict(self) -> dict:
        return asdict(self)


contains = Operation(
    key="contains", label="Contains", lookup="__icontains", value_kind=ValueKinds.TEXT
)

equals = Operation(key="equals", label="Is", lookup="__iexact", value_kind=ValueKinds.TEXT)

is_empty = Operation(key="is_empty", label="Is blank", value_kind=ValueKinds.NONE)

is_not_empty = Operation(key="is_not_empty", label="Is not Blank", value_kind=ValueKinds.NONE)

eq = Operation(key="eq", label="=", lookup="__exact", value_kind=ValueKinds.NUMBER)

lt = Operation(key="lt", label="<", lookup="__lt", value_kind=ValueKinds.NUMBER)

lte = Operation(key="lte", label="<=", lookup="__lte", value_kind=ValueKinds.NUMBER)

gt = Operation(key="gt", label=">", lookup="__gt", value_kind=ValueKinds.NUMBER)

gte = Operation(key="gte", label=">=", lookup="__gte", value_kind=ValueKinds.NUMBER)

before = Operation(key="before", label="Before", lookup="__lt", value_kind=ValueKinds.DATE)

after = Operation(key="after", label="After", lookup="__gt", value_kind=ValueKinds.DATE)

on = Operation(key="on", label="On", lookup="__exact", value_kind=ValueKinds.DATE)

older_than_days = Operation(
    key="older_than_days",
    label="More than ... days ago",
    lookup="__lt",
    value_kind=ValueKinds.NUMBER,
)

within_days = Operation(
    key="within_days",
    label="Within the last ... days",
    lookup="__gte",
    value_kind=ValueKinds.NUMBER,
)

is_choice_op = Operation(
    key="is",
    label="Is",
    lookup="__exact",
    name="choice_is",
    value_kind=ValueKinds.CHOICE,
)

is_any_of = Operation(
    key="is_any_of", label="Is any of", lookup="__in", value_kind=ValueKinds.CHOICES
)

is_bool_op = Operation(
    key="is",
    label="Is",
    lookup="__exact",
    name="bool_is",
    value_kind=ValueKinds.BOOLEAN,
)

# TODO: Fix the lookup for this
in_op = Operation(
    key="in",
    label="in",
    lookup="_location__full_text__icontains",
    value_kind=ValueKinds.LOCATION,
)

operations = {var.name: var for var in globals().values() if isinstance(var, Operation)}
