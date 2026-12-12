# 3Laurel identity map for the layered-plan customer list (2026-12-11)

Proposal, benchmark side only. It lets the unchanged frozen V2 reconciler read the 296-row customer list that PR #5208
(merged 11 December 2026) made the normal 3Laurel result. Each item is bound by where it is on the drawing. Values are never read by the
binder. Rules and scope: `ARCHITECTURE_REPORT.md`. The maps of 6 and 20 November stay as they are, for the older runs.

## Result on the new sealed run (63 benchmark items)

Development figures only. The project manifest is still `INCOMPLETE`, so no official score is published.

| | Old run, old map | New run, old map | New run, this map |
| --- | --- | --- | --- |
| Matched within tolerance | 45 | 0 | 53 |
| Matched, outside tolerance | 0 | 0 | 2 |
| Missed | 18 | 63 | 8 |
| Rows with no benchmark item | 17 | 296 | 241 |
| Share of items matched | 71.4 % | 0 % | 84.1 % |
| Same, counting unlisted rows against it | 56.3 % | 0 % | 17.4 % |

The last line falls because the new list also has opening counts, widths and heights, floor areas and net wall areas, and
the 3Laurel benchmark has no item for those. They are not shown to be wrong.

### Matched (53)

- External openings, 21 of 23: all four 1200 x 1810, four 1800 x 2410, two 600 x 1510 and two 1800 x 900 windows, the
  1800 x 610 and 1800 x 910 windows, the 1500, 2100 and 2700 sliding doors, the panel lift door, main entry, granny flat
  entry and garage side door.
- Internal openings, 18 of 18: 14 room doors and 4 robe or linen sliders. The old map had none of these.
- Floors, 7 of 7: bathroom, WC, laundry, granny flat ensuite/laundry, media, bed 2, bed 3.
- Wall tiles, 6 of 8: laundry D skirting, bathroom C shower, ensuite B and D returns, granny flat ensuite B and D returns.
- Ceilings, 1 of 7: garage (3.4 % under, because the benchmark uses the printed area and the run measures to the frame).

### Outside tolerance (2), still bound

| Item | Run m2 | Benchmark m2 | Why |
| --- | --- | --- | --- |
| Main ensuite rear shower wall | 3.570 | 4.296 | the window is deducted (owner ruling 4 December 2026, #4981) |
| Granny flat ensuite rear shower wall | 4.083 | 4.809 | same |

### Unbound, counted as missed (8)

| Item | Why |
| --- | --- |
| 600 x 1210 obscure window 01 and 02 | two windows with the same printed size, and the benchmark does not say which is which |
| Main house internal ceiling, granny flat internal ceiling | one benchmark surface is many measured rooms in the run; the reconciler pairs one row with one item |
| Main porch, granny flat porch, main alfresco, granny flat alfresco ceilings | the run has no row for areas without enclosing walls |

## The old map names three windows twice

The opening reconciliation report of #5208 shows that in three pairs of the old map both ids are records of one physical
window: 1200 x 1810 no. 02 and 03, 1800 x 2410 no. 02 and 04, and 600 x 1210 no. 01 and 02. Each pair was scored as two
matches. So the old map could not be carried over by following its ids, and it cannot say which 600 x 1210 window is
which. In the new map every binding names a different object.

## Limits

- Checked on main e08916474: the merged reader reissued the same 296 rows from the original PDF, and they reconcile the
  same way. The full whole-project handoff was not rerun on that commit.
- Object ids depend on the source digest, page and box. If a later change moves a measured box, rerun `collect`; the private test fails when an id is gone.
- The run's box for the granny flat ensuite D shower return also covers the toilet wall beside it. The row uses the figure
  printed for the shower, and it is the only tiled zone in that view, so the binding stands.
- Owner decision, 11 December 2026: keep the garage ceiling item bound to the measured garage ceiling. It is one ceiling
  in one room; the 3.4 % gap is the printed floor-table area against a measurement to the frame. The count stays at 53.
- Later on 11 December the customer list grew to 330 rows. The 296 rows here kept their ids and values, and the map gives
  the same 53, 2 and 8 on the new run. Rows with no benchmark item rise to 275, so the last table line becomes 15.7 %.
  The 34 new rows were not considered for binding.

## Run it

```powershell
python docs/engineering/3laurel_production_identity_map_20261211/bind_by_location.py bind
```

```powershell
$env:PLANREADER_3LAUREL_LAYERED_SEALED_RUN = "<path to the new au_qld_3laurel.json>"; python -m pytest -q tests/test_3laurel_layered_identity_map.py
```

Without the sealed run its test is skipped as `SEALED_RUN_NOT_RUN`, which is not a pass. `collect` needs the original PDF
and the new `verified_customer_rows.json`. For the four-project scorer, copy `identity_map.json` to the private maps folder
as `au_qld_3laurel.identity_map.json`.

## 12 December 2026: obscure windows bound

The frozen object universe now records the box of each `600 x 1210 asw obs` callout. This is a proposed amendment for
owner review, numbered left to right; see `../benchmark_identity_maps_20261211/README.md`. The two items are read from
it like the other windows, and `bind` binds each to the one row below its callout: 57 bound, 6 unbound (the six ceilings
this map does not cover). No other binding changed.
