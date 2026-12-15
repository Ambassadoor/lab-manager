import importlib
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.inventory.models import (
    Chemical,
    ChemicalStorageCategories,
    CheckoutEvent,
    Container,
    Location,
    LocationTypes,
    WeightReading,
)
from apps.inventory.views.containers import normalize_container_slug
from apps.users.models import User
from apps.users.permissions import role_at_least


@pytest.fixture
def user(db):
    # Top-tier role by default — these tests (transfer/move/weigh-in/filter
    # behavior, not permission enforcement itself) predate the role system
    # and should keep exercising that behavior unobstructed. Permission
    # enforcement itself is covered by TestRolePermissions below, which
    # builds its own users per-role rather than using this fixture.
    return User.objects.create_user(
        username="tester",
        email="tester@lipscomb.edu",
        password="pw12345!",
        role=User.Role.LAB_MANAGER,
    )


@pytest.fixture
def client(user):
    api_client = APIClient()
    api_client.force_authenticate(user=user)
    return api_client


# location_type/chemical/make_location/make_container/client_as now live in
# conftest.py, shared with test_sds.py/test_users.py.


@pytest.mark.django_db
class TestContainerTransfer:
    def test_moves_containers_to_the_new_location(self, client, make_location, make_container):
        origin = make_location("origin")
        destination = make_location("destination")
        c1 = make_container("c1", location=origin)
        c2 = make_container("c2", location=origin)

        response = client.patch(
            "/api/inventory/containers/transfer/",
            # Uppercased/whitespace-padded like a real barcode scan would be.
            {
                "containers": [{"slug": f" {c1.slug.upper()} "}, {"slug": c2.slug}],
                "location": destination.id,
            },
            format="json",
        )

        assert response.status_code == 200
        c1.refresh_from_db()
        c2.refresh_from_db()
        assert c1.location_id == destination.id
        assert c2.location_id == destination.id

    def test_rejects_unknown_slug_without_moving_anything(
        self, client, make_location, make_container
    ):
        origin = make_location("origin")
        destination = make_location("destination")
        c1 = make_container("c1", location=origin)

        response = client.patch(
            "/api/inventory/containers/transfer/",
            {
                "containers": [{"slug": c1.slug}, {"slug": "does-not-exist"}],
                "location": destination.id,
            },
            format="json",
        )

        assert response.status_code == 400
        assert "does-not-exist" in response.data["detail"]
        c1.refresh_from_db()
        assert c1.location_id == origin.id


@pytest.mark.django_db
class TestLocationMove:
    def test_reparents_locations_under_the_new_parent(self, client, make_location):
        old_parent = make_location("old-parent")
        new_parent = make_location("new-parent")
        child = make_location("child", parent=old_parent)

        response = client.patch(
            "/api/inventory/locations/move/",
            {
                "childLocations": [{"slug": child.barcode}],
                "parentLocation": new_parent.barcode.lower(),
            },
            format="json",
        )

        assert response.status_code == 200
        child.refresh_from_db()
        assert child.parent_id == new_parent.id

    def test_rejects_moving_a_location_under_its_own_descendant(self, client, make_location):
        grandparent = make_location("grandparent")
        parent = make_location("parent", parent=grandparent)
        child = make_location("child", parent=parent)

        response = client.patch(
            "/api/inventory/locations/move/",
            {
                "childLocations": [{"slug": grandparent.barcode}],
                "parentLocation": child.barcode,
            },
            format="json",
        )

        assert response.status_code == 400
        grandparent.refresh_from_db()
        assert grandparent.parent_id is None

    def test_rejects_unknown_parent_barcode(self, client, make_location):
        child = make_location("child")

        response = client.patch(
            "/api/inventory/locations/move/",
            {"childLocations": [{"slug": child.barcode}], "parentLocation": "loc-999999"},
            format="json",
        )

        assert response.status_code == 400


@pytest.mark.django_db
class TestLocationCreate:
    def test_single_name_returns_one_location(self, client, location_type):
        response = client.post(
            "/api/inventory/locations/",
            {"name": "Room 101", "type": location_type.id},
            format="json",
        )

        assert response.status_code == 201
        assert response.data["name"] == "Room 101"
        assert Location.objects.get(id=response.data["id"]).barcode == f"LOC-{response.data['id']}"

    def test_names_list_creates_every_sibling_under_the_parent(
        self, client, make_location, location_type
    ):
        parent = make_location("Cabinet")

        response = client.post(
            "/api/inventory/locations/",
            {
                "names": ["Shelf 1", "Shelf 2", "Shelf 3"],
                "type": location_type.id,
                "parent": parent.id,
            },
            format="json",
        )

        assert response.status_code == 201
        assert [loc["name"] for loc in response.data] == ["Shelf 1", "Shelf 2", "Shelf 3"]
        children = Location.objects.filter(parent=parent)
        assert children.count() == 3
        assert all(child.barcode == f"LOC-{child.id}" for child in children)

    def test_names_list_shares_one_new_type(self, client):
        response = client.post(
            "/api/inventory/locations/",
            {"names": ["Bin A", "Bin B"], "new_type": {"name": "Bin", "icon": "Inventory"}},
            format="json",
        )

        assert response.status_code == 201
        assert LocationTypes.objects.filter(slug="bin").count() == 1
        assert {loc["type"]["slug"] for loc in response.data} == {"bin"}

    def test_invalid_name_in_batch_creates_nothing(self, client, location_type):
        response = client.post(
            "/api/inventory/locations/",
            {"names": ["Good", ""], "type": location_type.id},
            format="json",
        )

        assert response.status_code == 400
        assert not Location.objects.filter(name="Good").exists()

    def test_empty_names_list_is_rejected(self, client, location_type):
        response = client.post(
            "/api/inventory/locations/",
            {"names": [], "type": location_type.id},
            format="json",
        )

        assert response.status_code == 400


@pytest.mark.django_db
class TestWeighInBulk:
    def test_records_a_reading_and_checks_the_container_in(self, client, make_container):
        container = make_container("c1")

        response = client.post(
            "/api/inventory/containers/weigh_in_bulk/",
            {"checkin": [{"slug": container.slug.upper(), "weight": "12.3400"}]},
            format="json",
        )

        assert response.status_code == 201
        assert container.readings.count() == 1
        assert container.readings.first().weight == Decimal("12.3400")
        assert container.events.filter(action="in").exists()

    def test_links_the_check_in_to_the_most_recent_check_out(self, client, make_container):
        container = make_container("c1")

        checkout_response = client.post(
            "/api/inventory/containers/check_out/",
            {"containers": [container.slug], "holder": {"name": "Test Holder"}},
            format="json",
        )
        assert checkout_response.status_code == 201
        checkout_event_id = checkout_response.data["events"][0]["id"]

        response = client.post(
            "/api/inventory/containers/weigh_in_bulk/",
            {"checkin": [{"slug": container.slug, "weight": "5.0000"}]},
            format="json",
        )

        assert response.status_code == 201
        in_event = container.events.get(action="in")
        assert in_event.related_event_id == checkout_event_id

    def test_rejects_unknown_slug(self, client, make_container):
        response = client.post(
            "/api/inventory/containers/weigh_in_bulk/",
            {"checkin": [{"slug": "does-not-exist", "weight": "1.0"}]},
            format="json",
        )

        assert response.status_code == 400

    def test_backfills_tare_weight_when_container_has_none(self, client, make_container):
        container = make_container("c1")
        assert container.has_estimated_usage is False

        response = client.post(
            "/api/inventory/containers/weigh_in_bulk/",
            {"checkin": [{"slug": container.slug, "weight": "10.0000", "tare_weight": "3.5000"}]},
            format="json",
        )

        assert response.status_code == 201
        container.refresh_from_db()
        assert container.tare_weight == Decimal("3.5000")

    def test_does_not_overwrite_an_existing_tare_weight(self, client, make_container):
        container = make_container("c1", tare_weight=Decimal("12.0000"))

        response = client.post(
            "/api/inventory/containers/weigh_in_bulk/",
            {"checkin": [{"slug": container.slug, "weight": "10.0000", "tare_weight": "99.0000"}]},
            format="json",
        )

        assert response.status_code == 201
        container.refresh_from_db()
        assert container.tare_weight == Decimal("12.0000")


@pytest.mark.django_db
class TestContainerFilters:
    def test_filters_by_manufacturer_icontains(self, client, make_container):
        sigma = make_container("sigma-jar", manufacturer="Sigma-Aldrich")
        make_container("fisher-jar", manufacturer="Fisher Scientific")

        response = client.get("/api/inventory/containers/?manufacturer=sigma")

        assert response.status_code == 200
        slugs = {c["slug"] for c in response.data}
        assert slugs == {sigma.slug}

    def test_filters_by_chemical(self, client, chemical, make_container):
        acetone = Chemical.objects.create(name="Acetone", cas="67-64-1")
        water_container = make_container("water-jar")
        make_container("acetone-jar", chemical=acetone)

        response = client.get(f"/api/inventory/containers/?chemical={chemical.id}")

        assert response.status_code == 200
        slugs = {c["slug"] for c in response.data}
        assert slugs == {water_container.slug}

    def test_filters_by_location(self, client, make_location, make_container):
        shelf_a = make_location("shelf-a")
        shelf_b = make_location("shelf-b")
        on_a = make_container("on-a", location=shelf_a)
        make_container("on-b", location=shelf_b)

        response = client.get(f"/api/inventory/containers/?location={shelf_a.id}")

        assert response.status_code == 200
        slugs = {c["slug"] for c in response.data}
        assert slugs == {on_a.slug}

    def test_filters_by_quantity_unit(self, client, make_container):
        ml = make_container("ml-jar", quantity_unit="mL")
        make_container("kg-jar", quantity_unit="kg")

        response = client.get("/api/inventory/containers/?quantity_unit=mL")

        assert response.status_code == 200
        slugs = {c["slug"] for c in response.data}
        assert slugs == {ml.slug}

    def test_filters_by_is_opened(self, client, make_container):
        opened = make_container("opened-jar", date_opened=date(2026, 1, 1))
        make_container("unopened-jar")

        response = client.get("/api/inventory/containers/?is_opened=true")

        assert response.status_code == 200
        slugs = {c["slug"] for c in response.data}
        assert slugs == {opened.slug}

    def test_filters_by_is_discarded(self, client, make_container):
        make_container("kept-jar")
        discarded = make_container("discarded-jar", date_discarded=date(2026, 1, 1))

        response = client.get("/api/inventory/containers/?is_discarded=true")

        assert response.status_code == 200
        slugs = {c["slug"] for c in response.data}
        assert slugs == {discarded.slug}

    def test_filters_by_has_estimated_usage(self, client, make_container):
        # A zero tare_weight is treated the same as "missing" (matches
        # Container.has_estimated_usage — see migration
        # 0026_null_placeholder_zero_tare_weights).
        real_tare = make_container("real-tare-jar", tare_weight=Decimal("12.5000"))
        make_container("no-tare-jar")
        make_container("zero-tare-jar", tare_weight=Decimal("0.0000"))

        response = client.get("/api/inventory/containers/?has_estimated_usage=true")

        assert response.status_code == 200
        slugs = {c["slug"] for c in response.data}
        assert slugs == {real_tare.slug}

    def test_filters_by_checkout_status(self, client, make_container):
        checked_out = make_container("out-jar")
        checked_in = make_container("in-jar")

        client.post(
            "/api/inventory/containers/check_out/",
            {"containers": [checked_out.slug], "holder": {"name": "Test Holder"}},
            format="json",
        )
        client.post(
            "/api/inventory/containers/check_out/",
            {"containers": [checked_in.slug], "holder": {"name": "Test Holder"}},
            format="json",
        )
        client.post("/api/inventory/containers/check_in/", [checked_in.slug], format="json")

        response = client.get("/api/inventory/containers/?checkout_status=out")

        assert response.status_code == 200
        slugs = {c["slug"] for c in response.data}
        assert slugs == {checked_out.slug}

    def test_filters_by_date_received_range(self, client, make_container):
        early = make_container("early-jar", date_received=date(2025, 1, 1))
        make_container("late-jar", date_received=date(2026, 6, 1))

        response = client.get(
            "/api/inventory/containers/?date_received_after=2024-12-01&date_received_before=2025-06-01"
        )

        assert response.status_code == 200
        slugs = {c["slug"] for c in response.data}
        assert slugs == {early.slug}

    def test_search_matches_name(self, client, make_container):
        target = make_container("beaker-42")
        make_container("flask-7")

        response = client.get("/api/inventory/containers/?search=beaker")

        assert response.status_code == 200
        slugs = {c["slug"] for c in response.data}
        assert slugs == {target.slug}


@pytest.mark.django_db
class TestChemicalFilters:
    def test_filters_by_cas_icontains(self, client, chemical):
        acetone = Chemical.objects.create(name="Acetone", cas="67-64-1")

        response = client.get("/api/inventory/chemicals/?cas=67-64")

        assert response.status_code == 200
        ids = {c["id"] for c in response.data}
        assert ids == {acetone.id}

    def test_filters_by_name_icontains(self, client, chemical):
        response = client.get("/api/inventory/chemicals/?name=wat")

        assert response.status_code == 200
        ids = {c["id"] for c in response.data}
        assert ids == {chemical.id}

    def test_filters_by_storage_category(self, client, chemical):
        flammable = ChemicalStorageCategories.objects.create(
            shorthand="FLM", description="Flammable", help_text="Keep away from heat."
        )
        acetone = Chemical.objects.create(name="Acetone", cas="67-64-1", storage_category=flammable)

        response = client.get(f"/api/inventory/chemicals/?storage_category={flammable.id}")

        assert response.status_code == 200
        ids = {c["id"] for c in response.data}
        assert ids == {acetone.id}

    def test_filters_by_is_organic(self, client, chemical):
        acetone = Chemical.objects.create(name="Acetone", cas="67-64-1", is_organic=True)
        chemical.is_organic = False
        chemical.save()

        response = client.get("/api/inventory/chemicals/?is_organic=true")

        assert response.status_code == 200
        ids = {c["id"] for c in response.data}
        assert ids == {acetone.id}

    def test_search_matches_name(self, client, chemical):
        response = client.get("/api/inventory/chemicals/?search=wat")

        assert response.status_code == 200
        ids = {c["id"] for c in response.data}
        assert ids == {chemical.id}


@pytest.mark.django_db
class TestLocationFilters:
    def test_filters_by_name_icontains(self, client, make_location):
        room = make_location("chem-room")
        make_location("storage-closet")

        response = client.get("/api/inventory/locations/?name=chem")

        assert response.status_code == 200
        ids = {loc["id"] for loc in response.data}
        assert ids == {room.id}

    def test_filters_by_type(self, client, make_location, location_type):
        other_type = LocationTypes.objects.create(name="Cabinet", slug="cabinet")
        shelf = make_location("shelf-a")
        cabinet = Location.objects.create(name="cabinet-b", type=other_type)
        cabinet.barcode = f"LOC-{cabinet.id}"
        cabinet.save()

        response = client.get(f"/api/inventory/locations/?type={location_type.id}")

        assert response.status_code == 200
        ids = {loc["id"] for loc in response.data}
        assert shelf.id in ids
        assert cabinet.id not in ids

    def test_ordering_by_name_descending(self, client, make_location):
        make_location("aaa-first")
        make_location("zzz-last")

        response = client.get("/api/inventory/locations/?ordering=-name")

        assert response.status_code == 200
        names = [loc["name"] for loc in response.data]
        assert names.index("zzz-last") < names.index("aaa-first")


@pytest.mark.django_db
class TestLocationContainers:
    def test_includes_containers_from_all_descendant_locations(
        self, client, make_location, make_container
    ):
        root = make_location("root")
        child = make_location("child", parent=root)
        grandchild = make_location("grandchild", parent=child)
        sibling = make_location("sibling")

        in_root = make_container("in-root", location=root)
        in_child = make_container("in-child", location=child)
        in_grandchild = make_container("in-grandchild", location=grandchild)
        in_sibling = make_container("in-sibling", location=sibling)

        response = client.get(f"/api/inventory/locations/{root.id}/containers/")

        assert response.status_code == 200
        slugs = {c["slug"] for c in response.data["containers"]}
        assert slugs == {in_root.slug, in_child.slug, in_grandchild.slug}
        assert in_sibling.slug not in slugs

    def test_query_count_does_not_grow_with_tree_depth(self, client, make_location, make_container):
        # Regression guard for get_containers()'s old behavior: a recursive
        # obj.children.all() walk that fired one query per node visited, so
        # searching a subtree with many (even container-less) descendant
        # locations cost proportionally more queries than searching one
        # with none. The (id, parent_id) map + BFS version issues the same
        # fixed number of queries no matter how large that subtree is.
        #
        # The one container in each tree sits at a fixed-shape leaf — one
        # level below its own root, with no children of its own — kept
        # identical between the two trees on purpose: ContainerSerializer's
        # nested LocationSerializer separately walks each *result's own*
        # ancestor chain (full_path) and recursively serializes each
        # result's own descendant tree (children), both of which are
        # pre-existing costs unrelated to get_containers and would
        # otherwise contaminate this comparison. The extra 10-level chain
        # lives under deep_root but away from the container, so it's part
        # of the subtree get_containers must search, without changing the
        # shape of what actually gets serialized.
        shallow_root = make_location("shallow-root")
        shallow_leaf = make_location("shallow-leaf", parent=shallow_root)
        make_container("shallow-container", location=shallow_leaf)

        deep_root = make_location("deep-root")
        deep_leaf = make_location("deep-leaf", parent=deep_root)
        make_container("deep-container", location=deep_leaf)
        current = deep_root
        for i in range(10):
            current = make_location(f"level-{i}", parent=current)

        with CaptureQueriesContext(connection) as shallow_queries:
            shallow_response = client.get(f"/api/inventory/locations/{shallow_root.id}/containers/")
        with CaptureQueriesContext(connection) as deep_queries:
            deep_response = client.get(f"/api/inventory/locations/{deep_root.id}/containers/")

        assert shallow_response.status_code == 200
        assert deep_response.status_code == 200
        assert len(deep_queries) == len(shallow_queries)


@pytest.mark.django_db
class TestLocationTreeSerialization:
    def test_nests_children_alphabetically_with_correct_full_path_and_type(
        self, client, make_location, location_type
    ):
        root = make_location("alpha-root")
        make_location("zebra-child", parent=root)
        beta_child = make_location("beta-child", parent=root)
        make_location("gamma-grandchild", parent=beta_child)

        response = client.get("/api/inventory/locations/")

        assert response.status_code == 200
        root_data = next(loc for loc in response.data if loc["name"] == "alpha-root")

        assert root_data["full_path"] == "alpha-root"
        assert root_data["type"]["name"] == location_type.name

        # Children.all() (the old recursive implementation) inherited
        # Location.Meta.ordering = ["name"] for free — the new map-based walk
        # has to reproduce that explicitly.
        child_names = [c["name"] for c in root_data["children"]]
        assert child_names == ["beta-child", "zebra-child"]

        beta_data = next(c for c in root_data["children"] if c["name"] == "beta-child")
        assert beta_data["full_path"] == "alpha-root beta-child"
        assert [c["name"] for c in beta_data["children"]] == ["gamma-grandchild"]
        assert beta_data["children"][0]["full_path"] == "alpha-root beta-child gamma-grandchild"

        zebra_data = next(c for c in root_data["children"] if c["name"] == "zebra-child")
        assert zebra_data["children"] == []

    def test_query_count_does_not_grow_with_tree_size(self, client, make_location):
        # Regression guard for the old to_representation, which re-instantiated
        # LocationSerializer (and re-queried full_path/children/type) at every
        # tree level — so listing cost more queries as the tree grew. Same
        # request, same transaction, before/after growing the tree: the fixed
        # version should cost exactly the same either way.
        root = make_location("root")

        with CaptureQueriesContext(connection) as first_queries:
            first_response = client.get("/api/inventory/locations/")
        assert first_response.status_code == 200

        current = root
        for i in range(10):
            current = make_location(f"level-{i}", parent=current)

        with CaptureQueriesContext(connection) as second_queries:
            second_response = client.get("/api/inventory/locations/")
        assert second_response.status_code == 200

        assert len(second_queries) == len(first_queries)


@pytest.mark.django_db
class TestLocationMenu:
    def test_returns_correct_full_path_for_nested_locations(self, client, make_location):
        root = make_location("alpha-root")
        make_location("beta-child", parent=root)

        response = client.get("/api/inventory/locations/menu/")

        assert response.status_code == 200
        paths = {loc["name"]: loc["full_path"] for loc in response.data}
        assert paths["alpha-root"] == "alpha-root"
        assert paths["beta-child"] == "alpha-root beta-child"

    def test_query_count_does_not_grow_with_location_count(self, client, make_location):
        root = make_location("root")

        with CaptureQueriesContext(connection) as first_queries:
            first_response = client.get("/api/inventory/locations/menu/")
        assert first_response.status_code == 200

        current = root
        for i in range(10):
            current = make_location(f"level-{i}", parent=current)

        with CaptureQueriesContext(connection) as second_queries:
            second_response = client.get("/api/inventory/locations/menu/")
        assert second_response.status_code == 200

        assert len(second_queries) == len(first_queries)


class TestRoleAtLeast:
    def test_denies_an_unauthenticated_request(self):
        permission = role_at_least(User.Role.LAB_ASSISTANT)()
        request = type("Request", (), {"user": AnonymousUser()})()
        assert permission.has_permission(request, view=None) is False

    @pytest.mark.django_db
    def test_denies_a_role_missing_from_role_rank(self):
        # Shouldn't happen given the model's `choices`, but role_at_least
        # shouldn't raise if it somehow does — it should just deny.
        user = User.objects.create_user(username="u", email="u@lipscomb.edu", password="pw12345!")
        user.role = "not-a-real-role"
        permission = role_at_least(User.Role.LAB_ASSISTANT)()
        request = type("Request", (), {"user": user})()
        assert permission.has_permission(request, view=None) is False


@pytest.mark.django_db
class TestRolePermissions:
    def test_lab_assistant_can_read_but_not_write_or_delete(self, client_as, make_container):
        client = client_as(User.Role.LAB_ASSISTANT)
        container = make_container("c1")

        assert client.get("/api/inventory/containers/").status_code == 200
        assert (
            client.patch(
                f"/api/inventory/containers/{container.slug}/",
                {"manufacturer": "Acme"},
                format="json",
            ).status_code
            == 403
        )
        assert client.delete(f"/api/inventory/containers/{container.slug}/").status_code == 403
        assert (
            client.post(
                "/api/inventory/containers/check_out/",
                {"containers": [container.slug], "holder": {"name": "Test Holder"}},
                format="json",
            ).status_code
            == 403
        )

    def test_stockroom_can_write_and_delete_locations_but_not_containers(
        self, client_as, make_location, make_container
    ):
        client = client_as(User.Role.STOCKROOM)
        origin = make_location("origin")
        empty_location = make_location("empty")
        container = make_container("c1", location=origin)

        assert (
            client.post(
                "/api/inventory/containers/check_out/",
                {"containers": [container.slug], "holder": {"name": "Test Holder"}},
                format="json",
            ).status_code
            == 201
        )
        # Location delete has its own DB-level safeguard (ProtectedError for
        # a non-empty location), which is exactly why Stockroom gets it...
        assert client.delete(f"/api/inventory/locations/{empty_location.id}/").status_code == 204
        # ...while Container delete stays Manager/Admin-only.
        assert client.delete(f"/api/inventory/containers/{container.slug}/").status_code == 403

    def test_lab_assistant_can_read_locations_but_not_change_them(
        self, client_as, make_location, location_type
    ):
        # Finding 8: update and partial_update weren't gated, so any
        # logged-in user could rename or re-parent a location.
        client = client_as(User.Role.LAB_ASSISTANT)
        parent = make_location("parent")
        location = make_location("shelf")
        url = f"/api/inventory/locations/{location.id}/"

        for read in [
            "/api/inventory/locations/",
            url,
            "/api/inventory/locations/menu/",
            f"{url}containers/",
        ]:
            assert client.get(read).status_code == 200, read

        writes = [
            client.patch(url, {"name": "renamed"}, format="json"),
            client.put(
                url, {"name": "renamed", "type": location_type.id, "parent": None}, format="json"
            ),
            client.patch(url, {"parent": parent.id}, format="json"),
            client.post(
                "/api/inventory/locations/",
                {"name": "new", "type": location_type.id},
                format="json",
            ),
            client.post(
                f"{url}add_child/", {"name": "child", "type": location_type.id}, format="json"
            ),
            client.patch(
                "/api/inventory/locations/move/",
                {"childLocations": [{"slug": location.barcode}], "parentLocation": parent.barcode},
                format="json",
            ),
            client.delete(url),
        ]
        assert [r.status_code for r in writes] == [403] * len(writes)
        location.refresh_from_db()
        assert location.name == "shelf"
        assert location.parent is None

    def test_stockroom_can_rename_and_re_parent_a_location(self, client_as, make_location):
        client = client_as(User.Role.STOCKROOM)
        parent = make_location("parent")
        location = make_location("shelf")

        response = client.patch(
            f"/api/inventory/locations/{location.id}/",
            {"name": "renamed", "parent": parent.id},
            format="json",
        )

        assert response.status_code == 200
        location.refresh_from_db()
        assert (location.name, location.parent) == ("renamed", parent)

    def test_coordinator_can_delete_locations_but_not_containers_or_chemicals(
        self, client_as, make_location, make_container, chemical
    ):
        client = client_as(User.Role.COORDINATOR)
        empty_location = make_location("empty")
        container = make_container("c1")

        assert client.delete(f"/api/inventory/locations/{empty_location.id}/").status_code == 204
        assert client.delete(f"/api/inventory/containers/{container.slug}/").status_code == 403
        assert client.delete(f"/api/inventory/chemicals/{chemical.id}/").status_code == 403

    @pytest.mark.parametrize("role", [User.Role.LAB_MANAGER, User.Role.ADMIN])
    def test_lab_manager_and_admin_can_delete_containers_and_chemicals(
        self, client_as, make_container, role
    ):
        client = client_as(role)
        container = make_container("c1")
        # A chemical with no containers referencing it — deleting one that
        # does would hit a real FK constraint, unrelated to what's tested here.
        unused_chemical = Chemical.objects.create(name="Isopropanol", cas="67-63-0")

        assert client.delete(f"/api/inventory/containers/{container.slug}/").status_code == 204
        assert client.delete(f"/api/inventory/chemicals/{unused_chemical.id}/").status_code == 204


@pytest.mark.django_db
class TestContainerTareWeight:
    def test_detail_exposes_tare_weight(self, client, make_container):
        container = make_container("c1", tare_weight=Decimal("12.5000"))

        response = client.get(f"/api/inventory/containers/{container.slug}/")

        assert response.status_code == 200
        assert Decimal(response.data["tare_weight"]) == Decimal("12.5")

    def test_patch_sets_and_clears_tare_weight(self, client, make_container):
        container = make_container("c1")

        set_response = client.patch(
            f"/api/inventory/containers/{container.slug}/", {"tare_weight": "8.25"}, format="json"
        )
        assert set_response.status_code == 200
        container.refresh_from_db()
        assert container.tare_weight == Decimal("8.25")
        assert container.has_estimated_usage is True

        # The detail page sends null (not "") for a blanked field.
        clear_response = client.patch(
            f"/api/inventory/containers/{container.slug}/", {"tare_weight": None}, format="json"
        )
        assert clear_response.status_code == 200
        container.refresh_from_db()
        assert container.tare_weight is None
        assert container.has_estimated_usage is False


@pytest.mark.django_db
class TestStorageCategories:
    # Rows come from migration 0032 (the Flinn storage pattern), which the
    # test database runs like any other migration.

    def test_migration_covers_every_flinn_code(self):
        migration = importlib.import_module(
            "apps.inventory.migrations.0032_flinn_storage_categories"
        )
        expected = {f"O{n}" for n in range(1, 11)} | {f"I{n}" for n in range(1, 12)}

        assert set(migration.FLINN_CATEGORIES) == expected

    def test_list_includes_full_description_and_families(self, client):
        response = client.get("/api/inventory/chemical_storage_categories/")

        assert response.status_code == 200
        by_code = {c["shorthand"]: c for c in response.json()}
        assert "Ketones" in by_code["O4"]["families"]
        assert "Nitric Acid" in by_code["I9"]["families"]
        # Longer than the old 50-char limit allowed
        assert by_code["I6"]["description"].endswith("Peroxides, Hydrogen Peroxide")
        assert by_code["I11"]["description"] == "Inorganic Miscellaneous"


@pytest.mark.django_db
class TestChemicalWrites:
    # Edits used to go through ChemicalSerializer, whose depth = 1 makes
    # storage_category read-only: the PATCH returned 200 and changed nothing
    # (issue #94). Creates responded without an id (issue #113).

    def test_patch_changes_storage_category(self, client, chemical):
        category = ChemicalStorageCategories.objects.get(shorthand="I1")

        response = client.patch(
            f"/api/inventory/chemicals/{chemical.id}/",
            {"storage_category": category.id},
            format="json",
        )

        assert response.status_code == 200
        chemical.refresh_from_db()
        assert chemical.storage_category == category
        assert response.json()["storage_category"]["shorthand"] == "I1"

    def test_patch_with_the_edit_forms_blank_fields_clears_them(self, client, chemical):
        chemical.storage_category = ChemicalStorageCategories.objects.get(shorthand="I1")
        chemical.molecular_weight = Decimal("18.015")
        chemical.save()

        # What ChemicalEditForm sends for empty fields
        response = client.patch(
            f"/api/inventory/chemicals/{chemical.id}/",
            {
                "name": chemical.name,
                "cas": chemical.cas,
                "molecular_weight": "",
                "formula": "",
                "storage_category": "",
            },
            format="json",
        )

        assert response.status_code == 200
        chemical.refresh_from_db()
        assert chemical.storage_category is None
        assert chemical.molecular_weight is None

    def test_responses_are_the_full_chemical(self, client):
        category = ChemicalStorageCategories.objects.get(shorthand="O4")

        created = client.post(
            "/api/inventory/chemicals/",
            {"name": "Acetone", "cas": "67-64-1", "storage_category": category.id},
            format="json",
        )
        assert created.status_code == 201
        body = created.json()
        assert body["id"] == Chemical.objects.get(cas="67-64-1").id
        assert body["storage_category"]["shorthand"] == "O4"
        assert body["sds"] == []
        assert body["components"] == []

        updated = client.patch(
            f"/api/inventory/chemicals/{body['id']}/", {"name": "Acetone (ACS)"}, format="json"
        )
        assert updated.status_code == 200
        assert updated.json()["id"] == body["id"]
        assert updated.json()["name"] == "Acetone (ACS)"


@pytest.mark.django_db
class TestCheckCas:
    def test_without_cas_numbers_matches_nothing(self, client, chemical):
        # Used to return None from the view, which DRF turns into a 500.
        for url in [
            "/api/inventory/chemicals/check_cas/",
            "/api/inventory/chemicals/check_cas/?cas=",
        ]:
            response = client.get(url)

            assert response.status_code == 200
            assert response.json() == {"mixtures": [], "chemicals": []}

    def test_finds_a_chemical_by_cas(self, client, chemical):
        response = client.get(f"/api/inventory/chemicals/check_cas/?cas={chemical.cas}")

        assert response.status_code == 200
        assert [c["id"] for c in response.json()["chemicals"]] == [chemical.id]


class TestNormalizeContainerSlug:
    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("chem-292", "chem-292"),
            ("CHEM-292", "chem-292"),
            ("CHEM-0292", "chem-292"),
            ("  Chem-00292 ", "chem-292"),
            ("chem-1000", "chem-1000"),
            ("chem-0", "chem-0"),
            # Not a container id: only trimmed and lowercased
            (" Does-Not-Exist ", "does-not-exist"),
            ("LOC-0012", "loc-0012"),
        ],
    )
    def test_maps_every_scanned_form_to_the_stored_slug(self, raw, expected):
        assert normalize_container_slug(raw) == expected


# Regression tests: Container.label is zero-padded to the width of the
# highest id ("CHEM-0292") and that's what gets printed in the barcode, but
# the slug is "chem-292" — so a scan was "not found" for every container
# with a shorter id than the newest one.
@pytest.mark.django_db
class TestScannedContainerIds:
    @pytest.fixture
    def container(self, make_container):
        container = make_container("tmp")
        # Same slug ContainerView.create() assigns
        container.slug = f"chem-{container.id}"
        container.save()
        return container

    @pytest.fixture
    def padded(self, container):
        return f"CHEM-{container.id:06d}"

    def test_the_label_the_app_prints_is_accepted(self, client, container, make_container):
        # A much higher id elsewhere is what makes this container's own
        # label zero-padded.
        make_container("newest", id=container.id + 1000)
        assert container.label.startswith("CHEM-0")

        response = client.post(
            "/api/inventory/containers/check_out/",
            {"containers": [container.label], "holder": {"name": "Test Holder"}},
            format="json",
        )

        assert response.status_code == 201
        assert CheckoutEvent.objects.filter(container=container, action="out").exists()

    def test_check_out_and_check_in_accept_a_padded_id(self, client, container, padded):
        out = client.post(
            "/api/inventory/containers/check_out/",
            {"containers": [padded], "holder": {"name": "Test Holder"}},
            format="json",
        )
        back = client.post("/api/inventory/containers/check_in/", [padded], format="json")

        assert out.status_code == 201
        assert back.status_code == 201
        assert list(
            CheckoutEvent.objects.filter(container=container)
            .order_by("id")
            .values_list("action", flat=True)
        ) == ["out", "in"]

    def test_transfer_accepts_a_padded_id(self, client, container, padded, make_location):
        destination = make_location("destination")

        response = client.patch(
            "/api/inventory/containers/transfer/",
            {"containers": [{"slug": padded}], "location": destination.id},
            format="json",
        )

        assert response.status_code == 200
        container.refresh_from_db()
        assert container.location_id == destination.id

    def test_weigh_in_bulk_accepts_a_padded_id(self, client, container, padded):
        response = client.post(
            "/api/inventory/containers/weigh_in_bulk/",
            {"checkin": [{"slug": padded, "weight": "42.5", "tare_weight": "10"}]},
            format="json",
        )

        assert response.status_code == 201
        assert WeightReading.objects.get(container=container).weight == Decimal("42.5")
        container.refresh_from_db()
        assert container.tare_weight == Decimal("10")

    def test_detail_routes_accept_a_padded_id(self, client, container, padded):
        response = client.get(f"/api/inventory/containers/{padded}/is_discarded/")

        assert response.status_code == 200
        assert response.data["is_discarded"] is False

    @pytest.mark.parametrize("action", ["check_out", "check_in"])
    def test_unknown_id_is_a_400(self, client, action):
        # check_in used to answer 200 with the body `400`: the status code
        # was passed as the response data.
        response = client.post(
            f"/api/inventory/containers/{action}/", ["chem-999999"], format="json"
        )

        assert response.status_code == 400


# Regression tests: a container for a chemical not yet on file went through
# hand-assigned fields, so the form's blank molecular weight or storage
# category ("") crashed with a 500 instead of saving as empty.
@pytest.mark.django_db
class TestContainerCreate:
    NEW_CAS = "67-63-0"

    @pytest.fixture
    def payload(self, make_location):
        location = make_location("shelf")

        def _make(chemical, **overrides):
            data = {
                "name": "Isopropanol, 500 mL",
                "multiple_cas": False,
                "chemicals": [chemical],
                "mixture_id": "",
                "location": location.id,
                "manufacturer": "Acme",
                "initial_quantity": 100,
                "quantity_unit": "g",
                "product_num": "P-1",
                "date_received": "2026-09-01",
                "density": "",
                "expiration_date": None,
                "initial_weight": "150",
                "tare_weight": "50",
            }
            data.update(overrides)
            return data

        return _make

    def test_new_chemical_with_blank_optional_fields(self, client, payload):
        # Exactly what the form sends when both fields are left empty
        chemical = {
            "cas": self.NEW_CAS,
            "name": "Isopropanol",
            "molecular_weight": "",
            "storage_category": "",
        }

        response = client.post("/api/inventory/containers/", payload(chemical), format="json")

        assert response.status_code == 201
        created = Chemical.objects.get(cas=self.NEW_CAS)
        assert created.name == "Isopropanol"
        assert created.molecular_weight is None
        assert created.storage_category is None
        container = Container.objects.get(chemical=created)
        assert response.data["slug"] == container.slug == f"chem-{container.id}"
        assert WeightReading.objects.get(container=container).weight == Decimal("150")

    def test_density_keeps_four_decimal_places(self, client, payload):
        # Issue #111: density was limited to two decimal places, so a
        # common value like 1.0493 was rejected.
        chemical = {"cas": self.NEW_CAS, "name": "Isopropanol"}

        response = client.post(
            "/api/inventory/containers/",
            payload(chemical, density="1.0493", quantity_unit="mL"),
            format="json",
        )

        assert response.status_code == 201
        assert Container.objects.get(slug=response.data["slug"]).density == Decimal("1.0493")

    def test_density_beyond_four_decimal_places_is_a_field_error(self, client, payload):
        chemical = {"cas": self.NEW_CAS, "name": "Isopropanol"}

        response = client.post(
            "/api/inventory/containers/",
            payload(chemical, density="1.04935", quantity_unit="mL"),
            format="json",
        )

        assert response.status_code == 400
        assert "density" in response.json()

    def test_new_chemical_keeps_the_fields_that_are_filled_in(self, client, payload):
        category = ChemicalStorageCategories.objects.get(shorthand="O2")
        chemical = {
            "cas": self.NEW_CAS,
            "name": "Isopropanol",
            "molecular_weight": "60.096",
            "storage_category": category.id,
        }

        response = client.post("/api/inventory/containers/", payload(chemical), format="json")

        assert response.status_code == 201
        created = Chemical.objects.get(cas=self.NEW_CAS)
        assert created.molecular_weight == Decimal("60.096")
        assert created.storage_category == category

    def test_existing_chemical_is_reused_unchanged(self, client, payload, chemical):
        submitted = {
            "cas": chemical.cas,
            "name": "A different name",
            "molecular_weight": "",
            "storage_category": "",
        }

        response = client.post("/api/inventory/containers/", payload(submitted), format="json")

        assert response.status_code == 201
        assert response.data["chemical"]["id"] == chemical.id
        assert Chemical.objects.filter(cas=chemical.cas).count() == 1
        chemical.refresh_from_db()
        assert chemical.name == "Water"

    def test_invalid_cas_is_rejected_and_nothing_is_saved(self, client, payload):
        chemical = {
            "cas": "67-63-9",  # wrong check digit
            "name": "Isopropanol",
            "molecular_weight": "",
            "storage_category": "",
        }

        response = client.post("/api/inventory/containers/", payload(chemical), format="json")

        assert response.status_code == 400
        assert "cas" in response.data
        assert not Chemical.objects.filter(name="Isopropanol").exists()
        assert not Container.objects.exists()

    def test_a_failed_container_does_not_leave_its_new_chemical_behind(self, client, payload):
        chemical = {
            "cas": self.NEW_CAS,
            "name": "Isopropanol",
            "molecular_weight": "",
            "storage_category": "",
        }

        response = client.post(
            "/api/inventory/containers/", payload(chemical, location=999999), format="json"
        )

        assert response.status_code == 400
        assert not Chemical.objects.filter(cas=self.NEW_CAS).exists()

    def test_missing_chemicals_is_a_400(self, client, payload):
        data = payload({})
        data["chemicals"] = []

        response = client.post("/api/inventory/containers/", data, format="json")

        assert response.status_code == 400
        assert "chemicals" in response.data

    # Finding 9 in docs/Post-MVP-Code-Review.md: a new mixture and its new
    # ingredients went through ChemicalSerializer, whose storage_category was
    # read-only (depth = 1), so the category was dropped and storage warnings
    # never fired for them. Once that field became a nested serializer, the
    # same path rejected every value the form sends.
    def mixture_payload(self, payload, chemical, mixture_category):
        new_ingredient = {
            "cas": self.NEW_CAS,
            "name": "Isopropanol",
            "molecular_weight": "",
            "storage_category": ChemicalStorageCategories.objects.get(shorthand="O2").id,
        }
        existing_ingredient = {
            "cas": chemical.cas,
            "name": chemical.name,
            "molecular_weight": "",
            "storage_category": "",
        }
        return payload(
            new_ingredient,
            name="70% Isopropanol",
            multiple_cas=True,
            chemicals=[new_ingredient, existing_ingredient],
            mixture_name="70% Isopropanol",
            mixture_molecular_weight="",
            mixture_storage_category=mixture_category,
        )

    def test_new_mixture_and_new_ingredient_keep_their_storage_categories(
        self, client, payload, chemical
    ):
        category = ChemicalStorageCategories.objects.get(shorthand="O4")

        response = client.post(
            "/api/inventory/containers/",
            self.mixture_payload(payload, chemical, category.id),
            format="json",
        )

        assert response.status_code == 201
        mixture = Chemical.objects.get(name="70% Isopropanol")
        assert mixture.cas is None
        assert mixture.storage_category == category
        new_ingredient = Chemical.objects.get(cas=self.NEW_CAS)
        assert new_ingredient.storage_category.shorthand == "O2"
        assert set(mixture.components.all()) == {new_ingredient, chemical}
        assert Container.objects.get(slug=response.data["slug"]).chemical == mixture

    def test_new_mixture_with_no_storage_category(self, client, payload, chemical):
        # "" is what the form sends when the field is left empty
        response = client.post(
            "/api/inventory/containers/",
            self.mixture_payload(payload, chemical, ""),
            format="json",
        )

        assert response.status_code == 201
        assert Chemical.objects.get(name="70% Isopropanol").storage_category is None

    def test_existing_ingredient_is_reused_unchanged(self, client, payload, chemical):
        category = ChemicalStorageCategories.objects.get(shorthand="O4")

        response = client.post(
            "/api/inventory/containers/",
            self.mixture_payload(payload, chemical, category.id),
            format="json",
        )

        assert response.status_code == 201
        assert Chemical.objects.filter(cas=chemical.cas).count() == 1
        chemical.refresh_from_db()
        assert chemical.storage_category is None


@pytest.mark.django_db
class TestInLocationFilter:
    def test_includes_every_level_below(self, client_as, make_container, make_location):
        building = make_location("Building")
        room = make_location("Room", parent=building)
        shelf = make_location("Shelf", parent=room)
        elsewhere = make_location("Elsewhere")
        make_container("in-building", location=building)
        make_container("on-shelf", location=shelf)
        make_container("elsewhere", location=elsewhere)
        reader = client_as("lab_assistant")

        response = reader.get(f"/api/inventory/containers/?in_location={building.id}")

        assert response.status_code == 200
        assert {c["slug"] for c in response.data} == {"in-building", "on-shelf"}
        shelf_only = reader.get(f"/api/inventory/containers/?in_location={shelf.id}")
        assert {c["slug"] for c in shelf_only.data} == {"on-shelf"}

    def test_combines_with_search_and_discarded(self, client_as, make_container, make_location):
        room = make_location("Room")
        make_container("acetone", location=room)
        make_container("ethanol", location=room)
        make_container("old-acetone", location=room, date_discarded=date(2026, 1, 1))
        make_container("acetone-2")
        reader = client_as("lab_assistant")

        response = reader.get(f"/api/inventory/containers/?in_location={room.id}&search=acetone")
        assert {c["slug"] for c in response.data} == {"acetone"}

        response = reader.get(
            f"/api/inventory/containers/?in_location={room.id}&search=acetone&is_discarded=true"
        )
        assert {c["slug"] for c in response.data} == {"old-acetone"}


@pytest.mark.django_db
class TestWeighInTareValidation:
    @pytest.mark.parametrize("tare", ["0", "-5", "abc"])
    def test_rejects_a_tare_of_zero_or_less(self, client_as, make_container, tare):
        make_container("jar")

        response = client_as("stockroom").post(
            "/api/inventory/containers/weigh_in_bulk/",
            {"checkin": [{"slug": "jar", "weight": "500", "tare_weight": tare}]},
            format="json",
        )

        assert response.status_code == 400
        assert "Tare weight" in response.data["detail"]

    def test_accepts_a_positive_tare(self, client_as, make_container):
        make_container("jar")

        response = client_as("stockroom").post(
            "/api/inventory/containers/weigh_in_bulk/",
            {"checkin": [{"slug": "jar", "weight": "500", "tare_weight": "212.5"}]},
            format="json",
        )

        assert response.status_code == 201
        assert str(Container.objects.get(slug="jar").tare_weight) == "212.5000"
