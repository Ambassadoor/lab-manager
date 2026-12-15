import re
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from django.db.models.functions import Lower
from django.http import Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_view, inline_serializer
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.users.models import User
from apps.users.permissions import role_at_least
from apps.users.serializers import validate_lipscomb_id

from ..filters import ContainerFilter
from ..schema import ERROR_DETAIL, STORAGE_CONFLICT
from ..models import Chemical, CheckoutEvent, Container, WeightReading
from ..serializers import (
    ChemicalSerializer,
    ChemicalWriteSerializer,
    CheckoutEventSerializer,
    CheckoutEventWriteSerializer,
    ContainerSerializer,
    ContainerListSerializer,
    ContainerWriteSerializer,
    IngredientSerializer,
    WeightReadingReadSerializer,
    WeightReadingSerializer,
)

_PADDED_CONTAINER_ID = re.compile(r"chem-0*(\d+)")

# Schema only, shared by check_out and check_in: the body is a bare list of
# container ids as scanned, and the answer wraps the created events.
SLUG_LIST = {"application/json": {"type": "array", "items": {"type": "string"}}}
CHECKOUT_EVENTS = inline_serializer(
    name="CheckoutEvents", fields={"events": CheckoutEventWriteSerializer(many=True)}
)


# Who is taking the containers on a check out: a Lipscomb ID that matches
# an account links that user; otherwise a name is needed, kept with the ID
# if one was given (so they can be linked later, once IDs can be looked up).
class CheckoutHolderSerializer(serializers.Serializer):
    lipscomb_id = serializers.CharField(required=False, allow_blank=True)
    name = serializers.CharField(required=False, allow_blank=True, max_length=150)

    def validate(self, attrs):
        raw_id = attrs.get("lipscomb_id", "").strip()
        lipscomb_id = validate_lipscomb_id(raw_id) if raw_id else None
        name = attrs.get("name", "").strip()
        user = User.objects.filter(lipscomb_id=lipscomb_id).first() if lipscomb_id else None
        if user is None and not name:
            raise serializers.ValidationError(
                f"No account has the ID {lipscomb_id}; give their name too."
                if lipscomb_id
                else "Give a Lipscomb ID or a name for who is taking it."
            )
        return {
            "holder": user,
            "holder_name": "" if user else name,
            "holder_lipscomb_id": lipscomb_id or "",
        }


class CheckOutSerializer(serializers.Serializer):
    # Container ids as scanned or typed
    containers = serializers.ListField(child=serializers.CharField(), allow_empty=False)
    holder = CheckoutHolderSerializer()


class DiscardSerializer(serializers.Serializer):
    # When it was thrown out; today if not given. Not in the future.
    date = serializers.DateField(required=False)

    def validate_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError("Can't be in the future.")
        return value


def _is_positive_number(value) -> bool:
    try:
        return Decimal(str(value)) > 0
    except InvalidOperation:
        return False


# A discarded container is gone from the shelves, so nothing can check it
# out, check it in or move it. Returns the refusal, or None if all are fine.
def refuse_discarded(containers):
    discarded = sorted(c.label for c in containers if c.date_discarded is not None)
    if not discarded:
        return None
    return Response(
        {"detail": f"Discarded, so it can't be used: {', '.join(discarded)}"},
        status=status.HTTP_400_BAD_REQUEST,
    )


# Turns any form a container id arrives in into its stored slug. Printed
# barcodes carry Container.label, which is uppercase and zero-padded to the
# width of the highest id ("CHEM-0292"), while the slug is "chem-292" — so
# without this, a scan misses every container with a shorter id. Anything
# that isn't a container id is only trimmed and lowercased.
def normalize_container_slug(raw) -> str:
    slug = str(raw).strip().lower()
    match = _PADDED_CONTAINER_ID.fullmatch(slug)
    return f"chem-{int(match.group(1))}" if match else slug


# Schema only: create builds its response with ContainerSerializer, and an
# edit that moves a container can 409 (see _storage_conflict_response).
@extend_schema_view(
    create=extend_schema(responses={201: ContainerSerializer}),
    update=extend_schema(responses={200: ContainerWriteSerializer, 409: STORAGE_CONFLICT}),
    partial_update=extend_schema(responses={200: ContainerWriteSerializer, 409: STORAGE_CONFLICT}),
)
class ContainerView(ModelViewSet):
    queryset = Container.objects.all()
    filterset_class = ContainerFilter
    search_fields = [
        "name",
        "manufacturer",
        "product_num",
        "slug",
        "chemical__name",
        "chemical__cas",
    ]
    ordering_fields = [
        "id",
        "name",
        "date_received",
        "expiration_date",
        "manufacturer",
        "quantity_unit",
        "chemical__name",
        "location__name",
    ]
    lookup_field = "slug"

    permission_classes = [IsAuthenticated]

    # Deleting a container is Manager/Admin-only, unchanged from before roles
    # were fleshed out — containers get marked discarded rather than
    # deleted in normal operation, which (and undoing it) is Coordinator and
    # up. Every other write (creating/editing a container, checking in/out,
    # weighing in, transferring) needs at least Stockroom; plain reads
    # (list/retrieve/is_discarded/is_valid) stay open to any authenticated
    # role, Lab Assistant included.
    WRITE_ACTIONS = {
        "create",
        "update",
        "partial_update",
        "check_out",
        "check_in",
        "weigh_in_bulk",
        "transfer",
    }

    def get_permissions(self):
        if self.action == "destroy":
            return [role_at_least(User.Role.LAB_MANAGER)()]
        if self.action in {"discard", "restore"}:
            return [role_at_least(User.Role.COORDINATOR)()]
        # weigh_in is a combined GET/POST action (fetch history vs. record a
        # reading) — only its write side needs gating.
        if self.action == "weigh_in" and self.request.method == "POST":
            return [role_at_least(User.Role.STOCKROOM)()]
        if self.action in self.WRITE_ACTIONS:
            return [role_at_least(User.Role.STOCKROOM)()]
        return super().get_permissions()

    # Determine which serialize to use
    def get_serializer_class(self):
        if self.action in ["create", "update", "partial_update", "metadata"]:
            return ContainerWriteSerializer
        elif self.action in ["check_out", "check_in"]:
            return CheckoutEventSerializer
        elif self.action == "list":
            return ContainerListSerializer
        else:
            return ContainerSerializer

    # Reads load everything ContainerSerializer needs in a fixed number of
    # queries (finding 5). Writes and custom actions don't serialize a list,
    # so they keep the plain queryset.
    #
    # The list hides discarded containers unless ?is_discarded= asks about
    # them (true: only discarded, false: only active). Retrieve doesn't, so
    # a scan or link still opens one.
    def get_queryset(self):
        # Ordering by "id" here so that view filters preserve their custom ordering
        queryset = super().get_queryset().order_by("id")
        if self.action == "list" and "is_discarded" not in self.request.query_params:
            queryset = queryset.active()
        if self.action == "list":
            queryset = queryset.for_list()
        if self.action == "retrieve":
            return queryset.for_display()
        return queryset

    # Detail routes (/containers/<slug>/...) accept a scanned label too.
    def get_object(self):
        self.kwargs["slug"] = normalize_container_slug(self.kwargs["slug"])
        return super().get_object()

    # Chemical storage compatibility (see ../storage_rules.py) is advisory,
    # not enforced at the DB level — a request that sets/changes a
    # container's location and would trigger a warning gets a 409 instead
    # of saving, unless it explicitly says to proceed anyway. The frontend
    # shows the warnings in a confirmation dialog and, if the user
    # confirms, resubmits the identical request with this flag set.
    @staticmethod
    def _confirmed_storage_conflicts(request):
        return bool(request.data.get("confirm_storage_conflicts"))

    @staticmethod
    def _storage_conflict_response(warnings):
        return Response(
            {"warnings": warnings, "requires_confirmation": True},
            status=status.HTTP_409_CONFLICT,
        )

    # Validates if a container has been discarded. Also reports
    # has_estimated_usage — checked at exactly the same point a barcode scan
    # already validates the container in WeighIn.tsx, so the frontend can
    # decide whether to show its tare-weight backfill field without a
    # second round trip.
    @extend_schema(
        responses=inline_serializer(
            name="ContainerDiscardStatus",
            fields={
                "is_discarded": serializers.BooleanField(required=False),
                "has_estimated_usage": serializers.BooleanField(required=False),
                # Only {"is_valid": false}, when the container doesn't exist
                "is_valid": serializers.BooleanField(required=False),
            },
        )
    )
    @action(detail=True, methods=["get"])
    def is_discarded(self, request, slug=None):
        try:
            q = self.get_object()
            return Response(
                {
                    "is_discarded": q.date_discarded is not None,
                    "has_estimated_usage": q.has_estimated_usage,
                },
                status=status.HTTP_200_OK,
            )
        except Http404:
            return Response({"is_valid": False}, status=status.HTTP_200_OK)

    # Marks a container discarded (Coordinator and up). It leaves every list
    # (see get_queryset) but keeps its history, and can be restored.
    @extend_schema(
        request=DiscardSerializer,
        responses={200: ContainerSerializer, 400: ERROR_DETAIL},
    )
    @action(detail=True, methods=["post"])
    def discard(self, request, slug=None):
        container = self.get_object()
        if container.date_discarded is not None:
            return Response(
                {
                    "detail": f"{container.label} was already discarded on {container.date_discarded}."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = DiscardSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        container.date_discarded = serializer.validated_data.get("date", timezone.localdate())
        container.discarded_by = request.user
        container.save(update_fields=["date_discarded", "discarded_by", "updated_at"])
        return Response(self._displayed(container))

    # Undoes discard, for a container marked discarded by mistake
    @extend_schema(request=None, responses={200: ContainerSerializer, 400: ERROR_DETAIL})
    @action(detail=True, methods=["post"])
    def restore(self, request, slug=None):
        container = self.get_object()
        if container.date_discarded is None:
            return Response(
                {"detail": f"{container.label} isn't discarded."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        container.date_discarded = None
        container.discarded_by = None
        container.save(update_fields=["date_discarded", "discarded_by", "updated_at"])
        return Response(self._displayed(container))

    @staticmethod
    def _displayed(container):
        return ContainerSerializer(Container.objects.for_display().get(pk=container.pk)).data

    # Creates checkout events for the provided containers
    @extend_schema(
        request=CheckOutSerializer,
        # 400: ERROR_DETAIL for an unknown or discarded container, or a
        # field-keyed validation error for the body
        responses={201: CHECKOUT_EVENTS, 400: OpenApiTypes.OBJECT},
    )
    @action(detail=False, methods=["POST"])
    def check_out(self, request):
        body = CheckOutSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        holder = body.validated_data["holder"]
        containers = []
        for slug in body.validated_data["containers"]:
            try:
                containers.append(Container.objects.get(slug=normalize_container_slug(slug)))
            except Container.DoesNotExist:
                return Response(
                    {"detail": f"Container not found: {slug}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        refused = refuse_discarded(containers)
        if refused:
            return refused

        events = [
            {
                "container": c.id,
                "action": "out",
                "holder": holder["holder"].id if holder["holder"] else None,
                "holder_name": holder["holder_name"],
                "holder_lipscomb_id": holder["holder_lipscomb_id"],
            }
            for c in containers
        ]
        serializer = CheckoutEventWriteSerializer(
            data=events, many=True, context={"request": request}
        )
        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response({"events": serializer.data}, status=status.HTTP_201_CREATED)

    # Creates check in events for the provided containers
    @extend_schema(request=SLUG_LIST, responses={201: CHECKOUT_EVENTS, 400: ERROR_DETAIL})
    @action(detail=False, methods=["POST"])
    def check_in(self, request):
        containers = []
        for slug in request.data:
            try:
                containers.append(Container.objects.get(slug=normalize_container_slug(slug)))
            except Container.DoesNotExist:
                return Response(
                    {"detail": f"Container not found: {slug}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        refused = refuse_discarded(containers)
        if refused:
            return refused

        events = []
        for container in containers:
            # Adds a relation to the most recent event only if it is a checkout
            # event that hasn't already been checked in (a "related_event" is
            # only ever set on "in" events, so checking it on the "out" event
            # itself is a no-op — we need the reverse `check_in_event` relation).
            last_check_out = container.events.filter(action="out").order_by("-timestamp").first()
            if (
                last_check_out is not None
                and CheckoutEvent.objects.filter(related_event=last_check_out).exists()
            ):
                last_check_out = None
            events.append(
                {
                    "container": container.id,
                    "action": "in",
                    "related_event": last_check_out.id if last_check_out is not None else None,
                }
            )
        serializer = CheckoutEventWriteSerializer(
            data=events, many=True, context={"request": request}
        )
        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response({"events": serializer.data}, status=status.HTTP_201_CREATED)

    # Returns if the provided container is valid or not
    @extend_schema(
        responses=inline_serializer(
            name="ContainerValidity", fields={"is_valid": serializers.BooleanField()}
        )
    )
    @action(detail=True, methods=["GET"])
    def is_valid(self, request, slug=None):
        try:
            self.get_object()
            return Response({"is_valid": True}, status=status.HTTP_200_OK)
        except Http404:
            return Response({"is_valid": False}, status=status.HTTP_200_OK)

    # Same as UpdateModelMixin.update() (which this would otherwise use
    # unmodified — covers both PUT and PATCH, since partial_update() just
    # calls this with partial=True), with one addition: a location
    # change that trips a storage-compatibility warning 409s instead of
    # saving, unless the request already confirmed it wants to proceed.
    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        if serializer.storage_warnings and not self._confirmed_storage_conflicts(request):
            return self._storage_conflict_response(serializer.storage_warnings)
        self.perform_update(serializer)

        if getattr(instance, "_prefetched_objects_cache", None):
            instance._prefetched_objects_cache = {}

        return Response(serializer.data)

    # Creates new Mixture, chemicals, and containers
    @transaction.atomic
    def create(self, request):
        chemicals = Chemical.objects.all()

        data = request.data

        # Creates a new parent chemical if one does not exist already
        if data.get("multiple_cas"):
            if data.get("mixture_id") != "":
                chemical = Chemical.objects.get(pk=data.get("mixture_id"))
            else:
                mixture_data = {
                    "name": data.get("mixture_name"),
                    "molecular_weight": data.get("mixture_molecular_weight"),
                    "storage_category": data.get("mixture_storage_category"),
                }
                chemical_serializer = ChemicalSerializer(data=mixture_data)
                chemical_serializer.is_valid(raise_exception=True)
                chemical = chemical_serializer.save()
            # Gets or creates children chemicals creates ingredients for the parent chemical
            request_chems = data.get("chemicals")
            for chem in request_chems:
                serializer = ChemicalSerializer(data=chem)
                try:
                    c = chemicals.get(cas=chem.get("cas"))
                except Chemical.DoesNotExist:
                    serializer.is_valid(raise_exception=True)
                    c = serializer.save()

                ingredient_data = {"mixture": chemical.id, "ingredient": c.id}

                ingredient = IngredientSerializer(data=ingredient_data)
                ingredient.is_valid(raise_exception=True)
                ingredient.save()

        else:
            # Handles creating a single chemical if only one cas# was provided
            request_chems = data.get("chemicals")
            if not request_chems:
                raise ValidationError({"chemicals": ["Provide at least one chemical."]})
            request_chem = request_chems[0]
            cas = request_chem.get("cas")
            chemical = chemicals.filter(cas=cas).first() if cas else None
            if chemical is None:
                # Through the serializer rather than assigning fields by hand:
                # it turns the form's blank molecular weight / storage
                # category ("") into NULL instead of crashing on them, and
                # runs the CAS check-digit validation.
                chemical_serializer = ChemicalWriteSerializer(
                    data={
                        "name": request_chem.get("name"),
                        "cas": cas,
                        "molecular_weight": request_chem.get("molecular_weight"),
                        "storage_category": request_chem.get("storage_category"),
                    }
                )
                chemical_serializer.is_valid(raise_exception=True)
                chemical = chemical_serializer.save()
        # Creates the new container
        new_container = {
            "name": data.get("name"),
            "chemical": chemical.id,
            "location": data.get("location"),
            "manufacturer": data.get("manufacturer"),
            "initial_quantity": data.get("initial_quantity"),
            "quantity_unit": data.get("quantity_unit"),
            "product_num": data.get("product_num"),
            "date_received": data.get("date_received"),
            "density": data.get("density"),
            "expiration_date": data.get("expiration_date"),
            "initial_weight": data.get("initial_weight"),
            "tare_weight": data.get("tare_weight"),
        }
        serializer = ContainerWriteSerializer(data=new_container)
        serializer.is_valid(raise_exception=True)
        if serializer.storage_warnings and not self._confirmed_storage_conflicts(request):
            return self._storage_conflict_response(serializer.storage_warnings)
        container = serializer.save()
        container.slug = f"chem-{container.id}"
        container.save()
        wr = {
            "container": container.id,
            "weight": container.initial_weight,
        }

        wr_serializer = WeightReadingSerializer(data=wr, context={"request": request})
        wr_serializer.is_valid(raise_exception=True)
        wr_serializer.save()

        # Not resetting IDs on failure: this whole method runs inside
        # @transaction.atomic, so a failed create already rolls back every
        # row it touched. The only thing that survives a rollback is
        # Postgres's auto-increment sequence counter — sequence increments
        # are deliberately non-transactional, to avoid every insert
        # contending on the same lock — so a run of failed creates can leave
        # gaps in the numeric part of Container.label. Resetting the
        # sequence to close that gap would mean mutating shared state
        # outside the transaction, which races against any concurrent
        # insert; the gap is cosmetic and not worth that risk.
        return Response(ContainerSerializer(container).data, status=status.HTTP_201_CREATED)

    # Creates new weigh in event
    @extend_schema(methods=["GET"], responses=WeightReadingReadSerializer(many=True))
    @extend_schema(
        methods=["POST"],
        request=inline_serializer(
            name="WeighIn",
            fields={"weight": serializers.DecimalField(max_digits=8, decimal_places=4)},
        ),
        responses={201: WeightReadingSerializer},
    )
    @action(detail=True, methods=["GET", "POST"])
    def weigh_in(self, request, slug=None):
        container = self.get_object()

        if request.method == "POST":
            data = request.data

            weigh_in = {
                "container": container.id,
                "weight": data.get("weight"),
            }

            serializer = WeightReadingSerializer(data=weigh_in, context={"request": request})
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)

        elif request.method == "GET":
            events = container.readings
            serializer = WeightReadingReadSerializer(events, many=True)
            return Response(serializer.data, status=status.HTTP_200_OK)

    @extend_schema(
        request=inline_serializer(
            name="ContainerTransfer",
            fields={
                "containers": inline_serializer(
                    name="ContainerSlug", fields={"slug": serializers.CharField()}, many=True
                ),
                "location": serializers.IntegerField(),
                "confirm_storage_conflicts": serializers.BooleanField(required=False),
            },
        ),
        responses={
            200: ContainerSerializer(many=True),
            400: ERROR_DETAIL,
            409: STORAGE_CONFLICT,
        },
    )
    @action(detail=False, methods=["PATCH"])
    @transaction.atomic
    def transfer(self, request):
        processed = []
        data = request.data
        # Barcodes encode Container.label (uppercase and zero-padded, e.g.
        # "CHEM-0292"), but the slug is "chem-292" — a raw slug__in match
        # against scanned input would false-negative on every scan.
        slugs = [normalize_container_slug(c["slug"]) for c in data["containers"]]
        location = data["location"]
        containers = list(
            Container.objects.annotate(slug_lower=Lower("slug"))
            .filter(slug_lower__in=slugs)
            .select_related("chemical")
        )
        missing = set(slugs) - {c.slug_lower for c in containers}
        if missing:
            return Response(
                {"detail": f"Container(s) not found: {', '.join(sorted(missing))}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        refused = refuse_discarded(containers)
        if refused:
            return refused
        # Validate every container before saving any of them — collecting
        # all of the batch's storage warnings up front means one combined
        # confirmation covers the whole transfer, and (since a mid-loop
        # 409 return wouldn't roll back containers already saved earlier
        # in the same loop, unlike an exception) nothing gets partially
        # moved while the rest is still waiting on confirmation.
        container_serializers = []
        for item in containers:
            # The batch's *other* containers aren't in the DB at this
            # location yet, so check_storage_conflicts (which only looks
            # at what's already saved there) can't see them on its own —
            # passed explicitly so the batch is also checked against
            # itself, not just against what's already in the location.
            # Same chemical as `item` is included harmlessly: no rule
            # here ever treats a chemical as conflicting with itself.
            also_placing = [other.chemical for other in containers if other.id != item.id]
            serializer = ContainerWriteSerializer(
                instance=item,
                data={"location": location},
                partial=True,
                context={"also_placing": also_placing},
            )
            serializer.is_valid(raise_exception=True)
            container_serializers.append(serializer)

        all_warnings = []
        for serializer in container_serializers:
            all_warnings.extend(serializer.storage_warnings)
        if all_warnings and not self._confirmed_storage_conflicts(request):
            # dict.fromkeys — dedupes while keeping first-seen order,
            # since transferring several containers of the same kind to
            # the same location can otherwise repeat an identical warning
            # once per container.
            return self._storage_conflict_response(list(dict.fromkeys(all_warnings)))

        for serializer in container_serializers:
            processed.append(serializer.save())
        return Response(ContainerSerializer(processed, many=True).data, status=status.HTTP_200_OK)

    # Records a weight reading and checks in a batch of containers in one
    # atomic request — consolidates what used to be two separate actions
    # (weigh_in per container, check_in as a bulk slug list) into the single
    # form flow the frontend's WeighIn page presents.
    @extend_schema(
        request=inline_serializer(
            name="WeighInBulk",
            fields={
                "checkin": inline_serializer(
                    name="WeighInBulkRow",
                    fields={
                        "slug": serializers.CharField(),
                        "weight": serializers.DecimalField(max_digits=8, decimal_places=4),
                        # Only for a container without a real tare weight yet
                        "tare_weight": serializers.DecimalField(
                            max_digits=8, decimal_places=4, required=False, allow_null=True
                        ),
                    },
                    many=True,
                )
            },
        ),
        responses={
            201: inline_serializer(
                name="WeighInBulkResult",
                fields={
                    "readings": WeightReadingSerializer(many=True),
                    "events": CheckoutEventWriteSerializer(many=True),
                },
            ),
            400: ERROR_DETAIL,
        },
    )
    @action(detail=False, methods=["POST"], url_path="weigh_in_bulk")
    @transaction.atomic
    def weigh_in_bulk(self, request):
        data = request.data
        checkin = data["checkin"]
        # See transfer above for why scanned ids are normalized first.
        slugs = [normalize_container_slug(c["slug"]) for c in checkin]
        weights_by_slug = {normalize_container_slug(c["slug"]): c["weight"] for c in checkin}
        # Optional per-item backfill for containers that don't have a real
        # tare weight yet (see Container.has_estimated_usage) — the
        # frontend only ever sends this for a container it already knows
        # needs one, but it's re-checked against has_estimated_usage below
        # regardless, rather than trusted blindly.
        tare_weights_by_slug = {
            normalize_container_slug(c["slug"]): c["tare_weight"]
            for c in checkin
            if c.get("tare_weight") not in (None, "")
        }
        containers = list(
            Container.objects.annotate(slug_lower=Lower("slug")).filter(slug_lower__in=slugs)
        )
        missing = set(slugs) - {c.slug_lower for c in containers}
        if missing:
            return Response(
                {"detail": f"Container(s) not found: {', '.join(sorted(missing))}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        refused = refuse_discarded(containers)
        if refused:
            return refused
        # An empty container always weighs something; 0 or less is a typo
        # (and would read as "no tare" anyway, see has_estimated_usage)
        bad_tares = sorted(
            c.label
            for c in containers
            if c.slug_lower in tare_weights_by_slug
            and not _is_positive_number(tare_weights_by_slug[c.slug_lower])
        )
        if bad_tares:
            return Response(
                {"detail": f"Tare weight must be more than 0 g: {', '.join(bad_tares)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        readings_data = []
        events_data = []
        for container in containers:
            readings_data.append(
                {"container": container.id, "weight": weights_by_slug[container.slug_lower]}
            )
            # Only attach to the most recent checkout if it hasn't already been
            # checked in (see check_in above for why related_event__exact=None
            # on the "out" event itself is a no-op).
            last_check_out = container.events.filter(action="out").order_by("-timestamp").first()
            if (
                last_check_out is not None
                and CheckoutEvent.objects.filter(related_event=last_check_out).exists()
            ):
                last_check_out = None
            events_data.append(
                {
                    "container": container.id,
                    "action": "in",
                    "related_event": last_check_out.id if last_check_out is not None else None,
                }
            )

            tare_weight = tare_weights_by_slug.get(container.slug_lower)
            if tare_weight is not None and not container.has_estimated_usage:
                tare_serializer = ContainerWriteSerializer(
                    instance=container, data={"tare_weight": tare_weight}, partial=True
                )
                tare_serializer.is_valid(raise_exception=True)
                tare_serializer.save()

        reading_serializer = WeightReadingSerializer(
            data=readings_data, many=True, context={"request": request}
        )
        reading_serializer.is_valid(raise_exception=True)
        reading_serializer.save()

        event_serializer = CheckoutEventWriteSerializer(
            data=events_data, many=True, context={"request": request}
        )
        event_serializer.is_valid(raise_exception=True)
        event_serializer.save()

        return Response(
            {"readings": reading_serializer.data, "events": event_serializer.data},
            status=status.HTTP_201_CREATED,
        )


class WeightReadingView(ModelViewSet):
    queryset = WeightReading.objects.all()
    serializer_class = WeightReadingSerializer

    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        if self.action == "destroy":
            return [role_at_least(User.Role.LAB_MANAGER)()]
        if self.action in {"create", "update", "partial_update"}:
            return [role_at_least(User.Role.STOCKROOM)()]
        return super().get_permissions()
