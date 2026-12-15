from drf_spectacular.openapi import AutoSchema
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import mixins, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ..models import Container
from ..serializers import InventoryDashboardSerializer
from ..services import get_expiring_soon, get_restock_soon, get_checked_out, get_recently_added


# drf-spectacular assumes a `list` action answers with an array of whatever
# serializer it's given. This one answers with a single object of three
# lists, so the schema must be told it isn't a list view.
class _SingleObjectSchema(AutoSchema):
    def _is_list_view(self, serializer=None):
        return False


# List only. As a ModelViewSet this also exposed create/update/destroy on
# Container at /dashboard/<pk>/ behind nothing but IsAuthenticated, bypassing
# ContainerView's role checks.
class DashboardView(mixins.ListModelMixin, GenericViewSet):
    # Discarded containers are gone from the shelves, so none of the cards
    # show them.
    queryset = Container.objects.for_dashboard()
    serializer_class = InventoryDashboardSerializer

    permission_classes = [IsAuthenticated]
    schema = _SingleObjectSchema()

    @extend_schema(
        responses=inline_serializer(
            name="Dashboard",
            fields={
                "recently_added": InventoryDashboardSerializer(many=True),
                "checked_out": InventoryDashboardSerializer(many=True),
                "restock_soon": InventoryDashboardSerializer(many=True),
                "expiring_soon": InventoryDashboardSerializer(many=True),
            },
        )
    )
    def list(self, request):
        recently_added = InventoryDashboardSerializer(
            get_recently_added(self.queryset), many=True
        ).data
        checked_out = InventoryDashboardSerializer(get_checked_out(self.queryset), many=True).data
        restock_soon = InventoryDashboardSerializer(get_restock_soon(self.queryset), many=True).data
        expiring_soon = InventoryDashboardSerializer(
            get_expiring_soon(self.queryset), many=True
        ).data

        return_dict = {
            "recently_added": recently_added,
            "checked_out": checked_out,
            "restock_soon": restock_soon,
            "expiring_soon": expiring_soon,
        }

        return Response(return_dict, status=status.HTTP_200_OK)
