import pickle
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import Mock

import pb_source_run_workers as workers
from pb_schedule_row_page_reuse import reusing_schedule_page_rows, trusted_schedule_page_rows
from pb_migration_contracts import EvidenceResolutionStatus

def test_schedule_rows_reuse_only_layout_and_reprove_every_word():
    from pb_schedule_opening_instance_binding_authority import _row_groups_for_page
    receipt = SimpleNamespace(page_id="1", geometry=(1, 2, 3, 4))
    text = Mock()
    text.observation_ids_with_receipt_page.side_effect = lambda *a: a[1]
    text.resolve_text.side_effect = lambda *a: SimpleNamespace(
        status=EvidenceResolutionStatus.CORROBORATED, trusted_text="D1", receipt=receipt)
    source = Mock()
    source.text_integrity_authority.return_value = text
    published = SimpleNamespace(text_observation_ids=("a",))
    selector = SimpleNamespace(document_id="d", revision_id="r", source_sha256="a"*64,
                               snapshot_id="s", schedule_page_id="1")
    group = Mock(side_effect=_row_groups_for_page)
    with reusing_schedule_page_rows():
        first = trusted_schedule_page_rows(source, published, selector, group)
        assert first[0][0]["text"] == "D1"
        second = trusted_schedule_page_rows(source, published, selector, group)
        assert second == first
        assert text.resolve_text.call_count == 2 and group.call_count == 1
        second[0][0]["bounds"].clear()
        assert trusted_schedule_page_rows(source, published, selector, group) == first
        receipt = SimpleNamespace(page_id="1", geometry=(5, 6, 7, 8))
        assert trusted_schedule_page_rows(source, published, selector, group) != first
        assert group.call_count == 2
        # A current proof rejection must be noticed even if the receipt object
        # itself did not change (e.g. source observation invalidation).
        text.resolve_text.side_effect = lambda *a: SimpleNamespace(
            status=EvidenceResolutionStatus.CONFLICT, trusted_text=None, receipt=receipt)
        assert trusted_schedule_page_rows(source, published, selector, group) == []
    trusted_schedule_page_rows(source, published, selector, group)
    assert text.resolve_text.call_count == 6 and group.call_count == 4

def test_worker_prefetch_limit_and_direct_delivery(tmp_path, monkeypatch):
    active = workers.SourceRunWorkers(tmp_path/"plan.pdf", "a"*64, 2)
    active._pool = Mock()
    active._pool.submit.side_effect = lambda *a: Future()
    active.read_pages(range(1, 100), finish_text=False)
    assert len(active._jobs) == 4
    assert active._pool.submit.call_count == 4
    assert active.take(("page", 99), ("decoded", "a"*64, 99)) is workers.MISSING
    requested, sibling = ("decoded", "a"*64, 1), ("visible", "a"*64, 1)
    future = Future()
    future.set_result({requested: pickle.dumps("exact"), sibling: pickle.dumps("x"*1000)})
    active._jobs[("page", 1)] = future
    monkeypatch.setattr(workers, "_MAX_BUFFER_BYTES", 16)
    assert active.take(("page", 1), requested) == "exact"
    assert active._jobs[("page", 1)] is workers._DELIVERED
    assert active.take(("page", 1), sibling) is workers.MISSING
    active.read_pages([5], finish_text=False)
    assert active._pool.submit.call_count == 5

def test_worker_sibling_budget_preserves_small_result(tmp_path, monkeypatch):
    active = workers.SourceRunWorkers(tmp_path/"plan.pdf", "a"*64, 1)
    future = Future()
    future.set_result({("a",): pickle.dumps(1), ("b",): pickle.dumps(2)})
    active._jobs[("page", 1)] = future
    assert active.take(("page", 1), ("a",)) == 1
    assert active.take(("page", 1), ("b",)) == 2
    assert not active._values

def _legacy_rows(words, tol, rotation=None):
    import math
    from pb_schedule_opening_instance_binding_authority import _geometry_points, _bbox_of_points
    usable = []
    for obs,text,geometry in words:
        points = _geometry_points(geometry)
        if rotation is not None:
            a,b,c,d,e,f = rotation
            points = tuple((a*x+c*y+e,b*x+d*y+f) for x,y in points)
        bbox = _bbox_of_points(points)
        if bbox is not None:
            usable.append((*bbox,text,obs))
    usable.sort(key=lambda item: ((item[1]+item[3])/2.0,item[0]))
    rows, centers = [], []
    for item in usable:
        center=(item[1]+item[3])/2.0
        best_index,best_delta=-1,math.inf
        for i,old in enumerate(centers):
            delta=abs(center-old)
            if delta <= tol and delta < best_delta:
                best_index,best_delta=i,delta
        if best_index<0:
            rows.append([item]);centers.append(center)
        else:
            rows[best_index].append(item)
            centers[best_index]=sum((r[1]+r[3])/2.0 for r in rows[best_index])/len(rows[best_index])
    out=[]
    for row in rows:
        row.sort(key=lambda i:i[0])
        out.append(({"text":"\t".join(i[4] for i in row),"bounds":[(i[0],i[2]) for i in row],
                     "center_y":sum((i[1]+i[3])/2.0 for i in row)/len(row)},tuple(i[5] for i in row)))
    return out

def test_ordered_row_search_matches_legacy_randomized_and_rotated():
    import random
    from pb_schedule_opening_instance_binding_authority import _row_groups_for_page
    rng=random.Random(131)
    for i in range(180):
        words=[]
        for n in range(rng.randrange(20,200)):
            x=rng.randrange(-30,400)
            y=rng.randrange(-300,300)+rng.choice([0,.001,.5,2,4])
            words.append((str(n),str(n),(x,y,x+7,y+3)))
        rng.shuffle(words)
        rotation=rng.choice([None,(0,1,-1,0,100,200),(-1,0,0,-1,0,0)])
        tol=rng.choice([0,.5,2,3,4,100,-1,float("inf")])
        assert _row_groups_for_page(words,tol=tol,rotation_matrix=rotation)==_legacy_rows(words,tol,rotation)

def test_ordered_row_search_exact_on_dense_ties_and_large_coordinates():
    from pb_schedule_opening_instance_binding_authority import _row_groups_for_page
    words=[(str(n),str(n),(n%8,2.0*(n//8),n%8+1,2.0*(n//8)+1)) for n in range(1000)]
    for tol in (0,1,2,3,5):
        assert _row_groups_for_page(words,tol=tol)==_legacy_rows(words,tol)
    huge=[(str(n),str(n),(0,1e16+2*n,1,1e16+2*n)) for n in range(200)]
    assert _row_groups_for_page(huge,tol=4)==_legacy_rows(huge,4)

def test_reclaim_frozen_cycles_at_cache_release(monkeypatch):
    import gc, weakref
    import tools.run_source_closed_project_handoff as handoff
    monkeypatch.delenv('PB_KEEP_CYCLIC_GC', raising=False)
    monkeypatch.setenv('PB_CYCLIC_GC_MODE', 'default')
    class Cycle:
        pass
    with handoff._bulk_source_gc_regime():
        cycle = Cycle()
        cycle.link = cycle
        ref = weakref.ref(cycle)
        handoff._settle_heap()
        del cycle
        gc.collect()
        assert ref() is not None
        handoff._gc_stage_boundary()
        assert ref() is None
