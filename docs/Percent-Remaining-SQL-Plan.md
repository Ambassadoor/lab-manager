# Plan: percent remaining in SQL

Status: planned, not started (14 December 2026).

## Why

`Container.percent_remaining` is a Python property. The database can't filter or sort on it, so `get_restock_soon` (`apps/inventory/services.py`) has to:

1. load every container with a reading and a tare weight above 0, which can be hundreds;
2. score each one in Python, which needs every container's latest reading loaded first;
3. query again with `pk__in=` and a `Case`/`When` to put the results in rank order.

This causes three problems:

- **Query count.** Through `GET /api/inventory/containers/?view=restock_soon`, step 2 runs one query per container, because `for_list()` doesn't prefetch readings. Measured: 8 queries for 3 containers, 17 for 12.
- **Order of work.** Step 1 runs while the filters are being applied, before `?search=` is applied, so every candidate is scored even when the search will discard most of them.
- **Complexity.** It needs the readings prefetch, the second query and the rank `Case`.

If the formula is a SQL expression, restock becomes a normal filter and `order_by`: lazy, no extra query per row, and it works with search.

## What already exists

The reports app already computes this in SQL, in `apps/reports/fields.py`:

- `last_weigh_in_subquery(field)`: the newest reading's `weight` or `recorded_at`.
- `_content_mass()`: `initial_content_mass` as a `Case`, built from `GRAMS_PER_UNIT` and `ML_PER_UNIT`, so the unit tables are still the only source of factors.
- `percent_remaining()`: `(latest weight - tare) / NullIf(content mass, 0) * 100`, rounded, and NULL when tare ≤ 0.

`tests/test_reports_query.py::test_percent_remaining_annotation_matches_the_property` checks the SQL against the property for 13 cases (each unit, volume with and without density, missing or zero quantity, tare and reading, and rounding half up).

So this plan moves that expression into the inventory app and uses it there. It doesn't write a new formula.

## Decisions

1. **The expression moves to inventory.** `reports` already imports from `inventory`; the reverse would create an import cycle. Put `last_weigh_in_subquery`, `_content_mass` and `percent_remaining` in a new `apps/inventory/models/expressions.py` (beside `prefetches.py`). `reports/fields.py` imports them from there.

2. **One annotation name, not `percent_remaining`.** Django sets each annotation as an attribute on the model instance, and `percent_remaining` is a read-only property, so assigning to it fails. Reports already uses `percent_remaining_sql`; keep that name so reports needs no changes.

3. **A queryset method.** `ContainerQuerySet.with_percent_remaining()` annotates `percent_remaining_sql`. Views and services call this method and never build the expression themselves.

4. **The property reads the annotation when it's there.** Same pattern as `_newest()` and the prefetches: if the instance has `percent_remaining_sql`, return it; otherwise compute in Python as now. A container loaded one at a time (after a save, in admin, in tests) still works, and list endpoints get the SQL value without making a query per row.

5. **The Python version stays, guarded by the parity test.** There are two definitions of the formula, so the parity test is what stops them drifting apart. This happened once already (the comment above the property describes it). Any change to the formula changes both, and the test fails until they match.

6. **The threshold becomes a constant.** `10` is written in `services.py` and again as `RESTOCK_PERCENT` in `ContainerView.tsx`. Add a `RESTOCK_PERCENT = 10` in the backend next to the queryset method. The frontend copy stays hand-kept, like `roles.ts`, with a comment pointing to the backend constant.

## Steps

Each step is one commit that passes tests on its own.

### 1. `refactor(inventory)`: move the expressions out of reports

- Create `apps/inventory/models/expressions.py` with the three functions, moved unchanged (with their docstrings).
- `reports/fields.py` imports them from there.
- Point the parity test's import at the new location.
- Nothing changes in behaviour: the reports and parity tests pass as they are.

### 2. `feat(inventory)`: `with_percent_remaining()` and the property

- Add `ContainerQuerySet.with_percent_remaining()`.
- Make the property return `self.percent_remaining_sql` when the instance has that attribute. Use `getattr` with a sentinel default, not `None`, because `None` is a real result of the annotation.
- Extend the parity test:
  - **Weight below tare:** for example tare 100, weight 99, quantity 200 g gives -0.5. Python's `ROUND_HALF_UP` and Postgres's `round(numeric)` both round half away from zero (to -1). This case proves it.
  - **The property via the annotation:** compare `Container.objects.with_percent_remaining()` (property reads the annotation) with a plain `Container.objects.all()` (property computes in Python), so both paths are covered.

### 3. `perf(inventory)`: restock soon in SQL

- Rewrite `get_restock_soon` as `with_percent_remaining()`, then `filter(percent_remaining_sql__lte=RESTOCK_PERCENT)` and `order_by("percent_remaining_sql", "pk")`.
  - `NULL <= 10` is not true in SQL, so containers with no value drop out without the explicit `is not None` check.
  - `pk` breaks ties, as the `order_by("pk")` on the candidates does now.
- Delete the candidates loop, `ranked_ids` and the rank `Case`.
- Check which prefetches are still needed:
  - **`for_list()`:** doesn't need `readings_prefetch()` (only add it if step 3 of the review was done first, then remove it here).
  - **`for_dashboard()`:** `InventoryDashboardSerializer` outputs `percent_remaining` but not `latest_reading`, so `with_percent_remaining()` can replace `readings_prefetch()` there.
  - **`for_display()`:** `ContainerSerializer` outputs `latest_reading` too, so the readings prefetch stays. Adding `with_percent_remaining()` there is optional, since the property already works from the prefetched reading.
- Add a test to `tests/test_list_query_counts.py`: `?view=restock_soon` uses the same number of queries for a small and a large set of containers.
- The existing restock tests in `tests/test_dashboard.py` should pass unchanged. They pin the formula and the lowest-first order.

### 4. `docs`: comments and the docs that describe the formula

- **`models/containers.py`, the comment above the property:**
  - It now has an SQL twin in `expressions.py`, kept equal by the parity test.
  - Remove the claim that it "can't reduce to a single SQL expression".
  - Remove the reference to `Containers.tsx` re-filtering on the client, which no longer exists.
- **`services.py`:** replace the long comment in `get_restock_soon` with one line pointing at the queryset method.
- **`serializers/containers.py`:** the `get_percent_remaining` comment says the property is "the one place this is computed"; update it.
- **`frontend/src/components/inventory/ContainerView.tsx`:** `RESTOCK_PERCENT`'s comment points at `Containers.tsx filterByView`, which is gone; point it at the backend constant.
- **`CLAUDE.md`, Data model, Container:** "`percent_remaining` is a computed property and the only definition of that formula" isn't true. Say it is defined in the property and in `with_percent_remaining()`, and that the parity test keeps them equal.
- **`docs/Post-MVP-Code-Review.md`:** update the status of finding 15 if the unit tables have fixed it, and the line about restock being computed in Python.

## Out of scope

- **A stored column.** Usage is derived from readings and never stored (CLAUDE.md), and `update()` / `bulk_update()` skip `save()`, so a stored percentage could go stale without anyone noticing.
- **The frontend's `percentRemaining()` in `components/shared/units.ts`.** It's a third copy of the formula, used to preview a weigh-in before it's saved. The browser can't call SQL, so it stays; its comment already says it must match the backend.
- **Exposing `percent_remaining` as a list column or an `?ordering=` field.** The annotation makes both easy later, but neither is needed for restock.

## Branch

`cp/perf/percent_remaining_sql`, from `develop`, after `cp/feature/show_more_container_detail` is merged, because it rewrites that branch's `services.py`.
