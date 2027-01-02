"""Ordered source-native candidate geometry: no wall mutation after hash binding."""
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
import re
from pathlib import Path
import fitz
from shapely.geometry import Polygon, box
from pb_next_wall_ring_preview import _closed_union
from pb_source_layer_roles import source_wall_layer_role, layer_words
from pb_shared_native_vector_inventory import shared_native_inventory_scope
from pb_source_floor_plan_page_scope import _owned_pdf_scope_cache


# This is the controller contract, not another geometry or measurement engine.
# Each source modality must complete the same checkpoints in the same order.
CONTROLLER_VERSION = "residential-geometry-review-v3"
REVIEW_STAGES = (
    "isolated_plan_selected",
    "exterior_source_review_checked",
    "wall_inventory_and_hashes_locked",
    "opening_candidates_collected",
    "bounded_region_candidates_formed",
)
PRODUCER_STAGES = {
    "native_vector": (
        "exterior_candidate_checked",
        "native_wall_inventory_and_hashes_locked",
        "typed_openings_and_open_frames",
        "bounded_regions_and_shared_spaces",
    ),
    "tiled_raster_underlay": (
        "raster_inside_face_paint_witness_checked",
        "raster_wall_candidates_and_hashes_locked",
        "source_symbol_thresholds_and_contact_recovery",
        "bounded_regions_and_shared_spaces",
    ),
    "outlined_vector_cad": (
        "outlined_vector_scale_and_walls_checked",
        "outlined_vector_wall_inventory_locked",
        "outlined_vector_openings_and_faces_collected",
        "bounded_regions_and_shared_spaces",
    ),
}
# These are explicit handoff gates, not executed stubs. They cannot run on
# candidate topology. Their existing producers remain owned by their lanes.
DOWNSTREAM_STAGES = (
    "physical_geometry_authentication",
    "metric_dimensions_and_heights",
    "material_and_finish_boundaries",
    "independent_quantity_issuers",
    "costing_and_customer_publication",
    "vr_integration",
)


class _PageStageOrder:
    def __init__(self, source_digest, page_index, route, progress):
        self.source_digest = source_digest
        self.page_index = page_index
        self.route = route
        self.progress = progress
        self.raw = []
        self.selected = False

    def select(self):
        self.selected = True

    def done(self, stage):
        expected = PRODUCER_STAGES[self.route]
        if not self.selected or len(self.raw) >= len(expected) or stage != expected[len(self.raw)]:
            raise ValueError("ordered_geometry_stage_sequence_violation")
        self.raw.append(stage)
        self.progress(f"Page {self.page_index+1}: {stage}")

    def require_identity(self, row):
        if (not isinstance(row, dict)
                or row.get("source_sha256") != self.source_digest
                or type(row.get("page_index")) is not int
                or row.get("page_index") != self.page_index):
            raise ValueError("ordered_geometry_source_identity_mismatch")

    def require_candidate(self, row):
        self.require_identity(row)
        if row.get("status") != "CANDIDATE":
            raise ValueError(row.get("reason") or "ordered_geometry_candidate_unavailable")
        if (tuple(self.raw) != PRODUCER_STAGES[self.route]
                or tuple(row.get("stage_order", ())) != tuple(self.raw)):
            raise ValueError("ordered_geometry_stage_receipt_incomplete_or_inconsistent")
        if (row.get("quantity_authorized") is not False
                or row.get("commercial_publishable") is not False
                or row.get("physical_exterior_authenticated", False) is not False
                or row.get("physical_wall_authenticated", False) is not False):
            raise ValueError("ordered_geometry_candidate_authority_violation")
        digest = row.get("wall_inventory_sha256", "")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("ordered_geometry_wall_lock_digest_missing")

    def receipt(self, *, accepted, reason=None):
        completed = REVIEW_STAGES[:1+len(self.raw)] if self.selected else ()
        next_stage = REVIEW_STAGES[len(completed)] if len(completed) < len(REVIEW_STAGES) else None
        return {
            "controller": CONTROLLER_VERSION,
            "source_sha256": self.source_digest,
            "page_index": self.page_index,
            "source_route": self.route,
            "completed_review_stages": list(completed),
            "next_review_stage": next_stage,
            "accepted_candidate": accepted,
            "stop_reason": reason,
            "downstream_stages": [
                {"stage": stage, "status": "BLOCKED",
                 "reason": "authenticated_geometry_required_before_measurement"}
                if stage != "vr_integration" else
                {"stage": stage, "status": "DEFERRED", "reason": "owner_deferred_vr"}
                for stage in DOWNSTREAM_STAGES
            ],
        }


def _wall_inventory_digest(baseline):
    if not baseline.get("walls") and not baseline.get("fills"):
        raise ValueError("ordered_geometry_wall_inventory_empty")
    return sha256(json.dumps(baseline["walls"]+baseline["fills"],sort_keys=True).encode()).hexdigest()


def polygon(row):
    return Polygon(row['polygon_pdf_pts'], row.get('interior_hole_rings_pdf_pts', ()))


def shape(p):
    return dict(polygon_pdf_pts=list(p.exterior.coords)[:-1],
                interior_hole_rings_pdf_pts=[list(h.coords)[:-1] for h in p.interiors])


def native_lines(words):
    groups = defaultdict(list)
    for w in words:
        groups[w[5], w[6]].append(w)
    for ws in groups.values():
        yield (' '.join(str(w[4]) for w in sorted(ws,key=lambda w:w[7])),
               box(min(w[0] for w in ws), min(w[1] for w in ws), max(w[2] for w in ws), max(w[3] for w in ws)))


def open_frames(rows, words, wall_ids, outer, scale, occupied):
    """Printed height x width, unique aligned original wall ends, no leaf overlap.

    These are topological zone thresholds, not solid walls or physical doors.
    Never add a threshold merely because two walls have an unlabelled gap.
    """
    if not scale or scale <= 0:
        return []
    bands = defaultdict(list)
    for i, r in enumerate(rows):
        if i not in wall_ids or source_wall_layer_role(r.get('layer')) != 'internal' or not r.get('fill') or max(r['fill'][:3]) >= .3:
            continue
        x0,y0,x1,y1 = q = tuple(r['rect'])
        if x1<=x0 or y1<=y0: continue
        for axis in (0,1):
            n=1-axis
            bands[axis,round(q[n],1),round(q[n+2],1)].append((i,q))
    lines=list(native_lines(words)); found={}
    for text, label in lines:
        m=re.fullmatch(r'([\d,]+)\s+[xX×]\s*([\d,]*)', text)
        if not m or not 1800<=int(m[1].replace(',',''))<=3000: continue
        widths=[(int(m[2].replace(',','')),label)] if m[2] else [(int(t.replace(',','')),label.union(p).envelope) for t,p in lines if re.fullmatch(r'[\d,]+',t) and label.distance(p)<1 and abs(p.centroid.x-label.centroid.x)<7 and p.centroid.y>label.centroid.y]
        for mm, labelbox in widths:
            if not 600<=mm<=2000: continue
            candidates={}
            for (axis,_,__), items in bands.items():
                n=1-axis
                for i,a in items:
                    for j,z in items:
                        lo,hi=a[axis+2],z[axis]; l,h=max(a[n],z[n]),min(a[n+2],z[n+2])
                        if hi<=lo or h-l<.8 or abs((hi-lo)*scale-mm)>3 or abs(a[n]-z[n])>.05 or abs(a[n+2]-z[n+2])>.05: continue
                        bounds=(lo,l,hi,h) if axis==0 else (l,lo,h,hi); q=box(*bounds)
                        lc=labelbox.centroid.coords[0][axis]
                        if abs(lc-(lo+hi)/2)>max(3,(hi-lo)*.18) or labelbox.distance(q)>1 or not outer.covers(q) or any(q.intersection(p).area>.25*q.area for p in occupied): continue
                        candidates[tuple(round(v,4) for v in bounds)]=(i,j,bounds)
            if len(candidates)==1:
                k,(i,j,bounds)=next(iter(candidates.items()))
                found[k]=dict(kind='open_frame',bounds_pdf_pts=bounds,native_path_ids=[i,j],printed_width_mm=mm,source_callout_bounds=labelbox.bounds)
    return list(found.values())


def collect_openings(rows, words, baseline):
    from pb_source_window_footprint_continuity import detect_exterior_window_footprint_bridges
    from pb_source_swing_door_footprint_continuity import detect_exterior_swing_door_footprint_bridges
    from pb_source_sliding_door_footprint_continuity import detect_exterior_sliding_door_footprint_bridges
    from pb_source_garage_door_footprint_continuity import detect_exterior_garage_door_footprint_bridges
    from pb_source_internal_swing_room_barrier import detect_source_internal_swing_room_barriers
    from pb_source_native_cavity_slider_jamb_shadow import match_source_native_cavity_sliders
    outer=polygon(baseline['approved_exterior']); marks=[]; page=baseline['page_index']
    def add(kind,bounds,ids):
        q=box(*bounds)
        if q.area>0 and outer.buffer(.1).covers(q):
            marks.append(dict(kind=kind,bounds_pdf_pts=list(bounds),native_path_ids=list(ids)))
    for kind, fn in [('window',detect_exterior_window_footprint_bridges),('swing',detect_exterior_swing_door_footprint_bridges),('sliding',detect_exterior_sliding_door_footprint_bridges),('garage',detect_exterior_garage_door_footprint_bridges),('swing',detect_source_internal_swing_room_barriers)]:
        for obj in fn(rows,words,page_index=page):
            r=obj.to_dict(); add(kind,r['bounds_pdf_pts'],[v for k,v in r.items() if k.endswith('_path_id') and type(v) is int])
    for obj in match_source_native_cavity_sliders(rows,words,page_index=page):
        r=obj.to_dict(); lo,hi=r['clear_interval_pdf_pts']; a,z=r['band_pdf_pts']; add('cavity',(lo,a,hi,z) if r['horizontal'] else (a,lo,z,hi),r['host_path_ids']+r['jamb_path_ids']+[r['leaf_path_id']])
    for r in baseline['openings']:
        if r['kind']=='sliding_leaf_frame_closure': add('robe_slider',r['bounds_pdf_pts'],r['native_path_indices'])
    scale=baseline['dimension_reference_stage']['scale']; marks+=open_frames(rows,words,{r['native_path_index'] for r in baseline['walls']},outer,scale.get('mm_per_pt') if scale.get('status')=='CONSENSUS' else None,[box(*r['bounds_pdf_pts']) for r in marks])
    for i,r in enumerate(marks): r['opening_id']=f'aperture-{i+1:03d}';r['physical_opening_authenticated']=False
    return marks


def form_fixed_rooms(baseline, marks, rows, words):
    """Keep every bounded region, even if its literal room label is absent."""
    outer=polygon(baseline['approved_exterior']); domain=outer.envelope.buffer(5)
    wall_rows=baseline['walls']+baseline['fills']; before=sha256(json.dumps(wall_rows,sort_keys=True).encode()).hexdigest()
    apertures=[box(*r['bounds_pdf_pts']) for r in marks]
    barrier=_closed_union([polygon(r) for r in wall_rows]+apertures)
    free=domain.difference(barrier)
    rooms=sorted([p for p in getattr(free,'geoms',[free]) if p.geom_type=='Polygon' and p.area>0 and not p.boundary.intersects(domain.boundary.buffer(.01)) and outer.buffer(.1).covers(p)],key=lambda p:p.bounds)
    labels=list(baseline['room_labels']); known={(r['label'],tuple(r['bbox_pdf_pts'])) for r in labels}
    for text,p in native_lines(words):
        if text in ('KIT','WIP','MASTER BED','LIN','BR') and (text,p.bounds) not in known and outer.covers(p.centroid): labels.append(dict(label=text,bbox_pdf_pts=p.bounds))
    assigned=defaultdict(list); missed=[]
    for r in labels:
        hits=[i for i,p in enumerate(rooms) if p.covers(box(*r['bbox_pdf_pts']).centroid)]
        if len(hits)==1: assigned[hits[0]].append(r['label'])
        else: missed.append(r)
    links=[[j for j,a in enumerate(apertures) if p.boundary.intersection(a.buffer(.1)).length>1] for p in rooms]
    scale=baseline['dimension_reference_stage']['scale'].get('mm_per_pt') or 0
    regions=[]
    for i,p in enumerate(rooms):
        names=assigned[i]; adjacent={name for j in range(len(rooms)) if i!=j and set(links[i]).intersection(links[j]) for name in assigned[j]}
        fixture_ids=[j for j,r in enumerate(rows) if {'plumbing','fixture'}<=set(layer_words(r.get('layer'))) and r.get('rect') is not None and p.covers(box(*r['rect']).centroid)]
        text=[str(w[4]).upper() for w in words if p.covers(box(*w[:4]).centroid)]
        if names: role='named_region'; name=' / '.join(names)
        elif fixture_ids and 'ROLL' in text and len(links[i])==1 and 'ENS' in adjacent: role='fixture_supported_wc_candidate'; name='Ensuite toilet'
        elif not fixture_ids and len(links[i])>=3 and any(marks[j]['kind']=='open_frame' for j in links[i]) and len(adjacent)>=2: role='circulation_candidate'; name='Laundry hall' if 'LAUNDRY' in adjacent else 'Bathroom / WC hall' if {'WC','BATH'}<=adjacent else 'Hallway'
        elif scale and p.buffer(-150/scale).is_empty: role='narrow_void_review'; name='Narrow residual — review'
        else: role='unclassified_enclosed_region'; name='Unlabelled region — review'
        regions.append(dict(shape(p),region_id=f'region-{i+1:03d}',labels=names,display_name=name,role=role,opening_ids=[marks[j]['opening_id'] for j in links[i]],fixture_native_path_ids=fixture_ids,adjacent_labels=sorted(adjacent),physical_room_authenticated=False))
    assert before==sha256(json.dumps(wall_rows,sort_keys=True).encode()).hexdigest()
    return dict(status='CANDIDATE',wall_inventory_sha256=before,wall_count=len(wall_rows),regions=regions,unbound_labels=missed,quantity_authorized=False,commercial_publishable=False)


def complete_fixed_wall_stage(pdf_path, baseline, *, progress=lambda stage:None):
    from pb_shared_native_vector_inventory import shared_native_drawings, shared_native_words
    data=Path(pdf_path).read_bytes()
    if sha256(data).hexdigest()!=baseline['source_sha256']: raise ValueError('source_digest_mismatch')
    with fitz.open(stream=data,filetype='pdf') as doc:
        page=doc[baseline['page_index']]; rows=list(shared_native_drawings(page)); words=list(shared_native_words(page))
        marks=collect_openings(rows,words,baseline)
        progress('typed_openings_and_open_frames')
        result=dict(form_fixed_rooms(baseline,marks,rows,words),openings=marks,source_sha256=baseline['source_sha256'],page_index=baseline['page_index'])
        progress('bounded_regions_and_shared_spaces')
        return result


def _one_plan_at_a_time(source,report,*,progress=lambda stage:None):
    """CL02: where one sheet carries several floor plans, measure each on its own, at its own scale and as its own storey."""
    from pb_sheet_drawing_isolation import find_floor_plans, on_original_pages, one_plan_per_page
    from pb_sheet_orientation import with_original_digest
    from pb_source_floor_plan_page_scope import FLOOR_PLAN
    from tempfile import TemporaryDirectory
    pages=[p['page_index'] for p in report['page_selection'] if p['classification']==FLOOR_PLAN]
    with fitz.open(source) as doc: plans={n:a for n in pages if (a:=find_floor_plans(doc[n]))}
    if not plans: return report
    progress(f'Set apart the floor plans on {len(plans)} sheet(s)')
    payload=Path(source).read_bytes(); split,holds=one_plan_per_page(payload,plans)
    with TemporaryDirectory(prefix='one-plan-per-page-') as folder:
        copy=Path(folder)/'plans.pdf'; copy.write_bytes(split)
        from pb_residential_plan_corrections import plans_set_apart
        with plans_set_apart({i:(n,k+1) for i,(n,k) in holds.items()}): report=_run_upright_geometry(copy,progress=progress)
    digest=sha256(split).hexdigest()
    for page in report['pages']:
        if page['page_index'] in holds:
            n,k=holds[page['page_index']]
            page['plan_on_sheet']=dict(plans[n][k],number=k+1,of=len(plans[n]))
    report=with_original_digest(on_original_pages(report,holds),digest,sha256(payload).hexdigest())
    report['floor_plans_set_apart']={'basis':'blank_paper_between_named_floor_plans','split_copy_sha256':digest,
                                     'sheets':[{'page_index':n,'floor_plans':[dict(a) for a in plans[n]]} for n in sorted(plans)]}
    return report


def _run_with_british_sheets(source,*,expected_source_sha256=None,progress=lambda stage:None):
    """A British A1 sheet holds the whole job: its floor plans are read from a temporary copy that gives each a page of its own."""
    from pb_imperial_sheets import country_of_the_plans
    from pb_plans_on_a_full_sheet import british_sheets_taken_apart
    from pb_sheet_drawing_isolation import on_original_pages
    from pb_sheet_orientation import with_original_digest
    from tempfile import TemporaryDirectory
    plain=dict(expected_source_sha256=expected_source_sha256,progress=progress)
    if country_of_the_plans()!='GB': return _run_in_millimetres(source,**plain)
    payload=Path(source).read_bytes(); digest=sha256(payload).hexdigest()
    apart,holds,without=british_sheets_taken_apart(payload)
    if not holds: return _run_in_millimetres(source,**plain)
    if expected_source_sha256 is not None and expected_source_sha256!=digest: raise ValueError('registered_source_digest_mismatch')
    progress(f'Set apart the floor plans on {len({n for n,_k in holds.values()})} sheet(s)')
    with TemporaryDirectory(prefix='one-plan-per-page-') as folder:
        copy=Path(folder)/'plans.pdf'; copy.write_bytes(apart)
        report=_run_in_millimetres(copy,progress=progress)
    # the sheet without its plans was added for its elevations; the sheet itself is listed by its plans
    report['page_selection']=[p for p in report['page_selection'] if p['page_index'] not in without]
    report=with_original_digest(on_original_pages(report,holds),sha256(apart).hexdigest(),digest)
    report['floor_plans_set_apart']={'basis':'titled_drawings_on_a_full_sheet','split_copy_sha256':sha256(apart).hexdigest(),
                                     'sheets':[{'page_index':n,'floor_plans':sum(m==n for at,(m,_k) in holds.items() if at not in without)} for n in sorted({m for m,_k in holds.values()})]}
    return report


def _run_in_millimetres(source,*,expected_source_sha256=None,progress=lambda stage:None):
    """Sheets drawn in feet and inches are read from a temporary copy with the same sizes written in millimetres."""
    from contextlib import nullcontext
    from pb_imperial_sheets import country_of_the_plans, set_drawn_in_feet, sheets_in_millimetres
    from pb_sheet_orientation import with_original_digest
    from tempfile import TemporaryDirectory
    payload=Path(source).read_bytes(); digest=sha256(payload).hexdigest()
    metric,changed=sheets_in_millimetres(payload,country_of_the_plans())
    in_feet=any(c['sizes_written_in_mm'] for c in changed.values())
    if not changed: return _run_with_the_plan_on_its_own(source,expected_source_sha256=expected_source_sha256,progress=progress)
    if expected_source_sha256 is not None and expected_source_sha256!=digest: raise ValueError('registered_source_digest_mismatch')
    progress(f'Write the feet and inches on {len(changed)} sheet(s) in millimetres' if in_feet else f'Put the room names on {len(changed)} sheet(s) in known words')
    with TemporaryDirectory(prefix='feet-in-millimetres-') as folder:
        copy=Path(folder)/'millimetres.pdf'; copy.write_bytes(metric)
        with set_drawn_in_feet() if in_feet else nullcontext(): report=_run_with_the_plan_on_its_own(copy,progress=progress)
    copy_digest=sha256(metric).hexdigest(); report=with_original_digest(report,copy_digest,digest)
    names={known:said for n in sorted(changed) for known,said in changed[n].get('room_names',{}).items()}
    if names: report['room_names_on_plan']=names
    if in_feet: report['drawn_in_feet']={'basis':'printed_feet_and_inches_written_in_millimetres','metric_copy_sha256':copy_digest,
                             'sheets':[{'page_index':n,'sizes_written_in_mm':changed[n]['sizes_written_in_mm']} for n in sorted(changed)]}
    return report


def _run_with_the_plan_on_its_own(source,*,expected_source_sha256=None,progress=lambda stage:None):
    """CL02: where a plan shares its sheet with another drawing, trace it from a copy without that drawing."""
    from pb_sheet_drawing_isolation import find_other_drawings, isolated_pdf, isolation_record
    from pb_sheet_orientation import with_original_digest
    from tempfile import TemporaryDirectory
    report=_run_upright_geometry(source,expected_source_sha256=expected_source_sha256,progress=progress)
    blocked=[p['page_index'] for p in report['pages'] if p.get('reason')=='mixed_sheet_requires_isolation']
    with fitz.open(source) as doc: areas={n:a for n in blocked if (a:=find_other_drawings(doc[n]))}
    if not areas: return _one_plan_at_a_time(source,report,progress=progress)
    progress(f'Set apart the other drawings on {len(areas)} sheet(s)')
    payload=Path(source).read_bytes(); isolated=isolated_pdf(payload,areas)
    with TemporaryDirectory(prefix='plan-on-its-own-') as folder:
        copy=Path(folder)/'isolated.pdf'; copy.write_bytes(isolated)
        report=_one_plan_at_a_time(copy,_run_upright_geometry(copy,progress=progress),progress=progress)
    record=isolation_record(isolated,areas)
    report=with_original_digest(report,record['isolated_copy_sha256'],sha256(payload).hexdigest())
    report['sheet_drawing_isolation']=record
    return report


def _run_with_scans_as_lines(source,*,expected_source_sha256=None,progress=lambda stage:None):
    """Scanned drawings, by now upright, are redrawn as lines in a temporary copy and the reading runs on that."""
    from pb_residential_scan_redraw import pages_from_scans, scans_redrawn
    from pb_sheet_orientation import with_original_digest
    from tempfile import TemporaryDirectory
    payload=Path(source).read_bytes(); digest=sha256(payload).hexdigest()
    def _reader():
        from pb_parallel_ocr_reads import shared_reader
        return shared_reader()
    try: redrawn,drawn=scans_redrawn(payload,_reader,progress=progress)
    except (ImportError,RuntimeError,ValueError,OSError): redrawn,drawn=payload,{}   # the sheets that are not scans are read either way
    if not drawn: return _run_with_british_sheets(source,expected_source_sha256=expected_source_sha256,progress=progress)
    if expected_source_sha256 is not None and expected_source_sha256!=digest: raise ValueError('registered_source_digest_mismatch')
    with TemporaryDirectory(prefix='scans-as-lines-') as folder:
        copy=Path(folder)/'redrawn.pdf'; copy.write_bytes(redrawn)
        with pages_from_scans(drawn,payload): report=_run_with_british_sheets(copy,progress=progress)
    copy_digest=sha256(redrawn).hexdigest(); report=with_original_digest(report,copy_digest,digest)
    report['scans_redrawn']={'basis':'ink_of_the_picture_redrawn_as_lines','redrawn_copy_sha256':copy_digest,
                             'sheets':[{'page_index':n,**drawn[n]} for n in sorted(drawn)]}
    return report


@shared_native_inventory_scope()
@_owned_pdf_scope_cache()
def run_ordered_geometry(pdf_path, *, expected_source_sha256=None, progress=lambda stage:None):
    from pb_page_traces_kept import tracing
    with tracing(sha256(Path(pdf_path).read_bytes()).hexdigest()):
        return _run_registered_document(pdf_path,expected_source_sha256=expected_source_sha256,progress=progress)


_PLANS_NAMED=ContextVar('floor_plans_named',default=frozenset())


@contextmanager
def floor_plans_named(page_indices):
    """Pages the estimator says are the floor plans, used only in a set where no sheet says it is one."""
    token=_PLANS_NAMED.set(frozenset(int(i) for i in page_indices or ()))
    try: yield
    finally: _PLANS_NAMED.reset(token)


def _run_registered_document(pdf_path, *, expected_source_sha256=None, progress=lambda stage:None):
    """A document of one sheet that names itself nothing is taken as the floor plan it was uploaded as."""
    from pb_source_floor_plan_page_scope import UNPROVEN
    report=_run_document_as_filed(pdf_path,expected_source_sha256=expected_source_sha256,progress=progress)
    chosen=report['page_selection']
    if _PLANS_NAMED.get() or len(chosen)!=1 or chosen[0]['classification']!=UNPROVEN: return report
    progress('Read the only sheet as the floor plan')
    with floor_plans_named([0]): again=_run_document_as_filed(pdf_path,expected_source_sha256=expected_source_sha256,progress=progress)
    return again if any(p.get('status')=='CANDIDATE' for p in again['pages']) else report


def _run_document_as_filed(pdf_path, *, expected_source_sha256=None, progress=lambda stage:None):
    """The ordered review of one document, whichever way its sheets were filed (CL04).

    Sheets that read sideways, upside down or slightly tilted are traced from an upright copy made in a temporary folder. The report
    names the registered original as its source and records each turn with the map back to the original page.
    """
    from pb_sheet_orientation import native_turns, orientation_record, outlined_turns, page_skews, upright_pdf, with_original_digest
    from pb_source_floor_plan_page_scope import FLOOR_PLAN
    from tempfile import TemporaryDirectory
    source=Path(pdf_path); payload=source.read_bytes(); digest=sha256(payload).hexdigest()
    if expected_source_sha256 is not None and expected_source_sha256!=digest: raise ValueError('registered_source_digest_mismatch')
    with fitz.open(source) as doc: turns=native_turns(doc); skews=page_skews(doc)
    if not turns and not skews:
        report=_run_with_scans_as_lines(source,expected_source_sha256=digest,progress=progress)
        if any(p['classification']==FLOOR_PLAN for p in report['page_selection']): return report
        # No floor plan was found: drawn lettering may be lying on its side, which no text can show.
        progress('Check which way the drawn lettering reads')
        with fitz.open(stream=payload,filetype='pdf') as doc: turns=outlined_turns(doc)
        if not turns: return report
    elif skews and not turns:
        with fitz.open(stream=upright_pdf(payload,{},skews),filetype='pdf') as doc: turns=outlined_turns(doc)
    progress(f'Turn {len({*turns,*skews})} sheet(s) upright')
    upright=upright_pdf(payload,turns,skews)
    with TemporaryDirectory(prefix='upright-sheets-') as folder:
        copy=Path(folder)/'upright.pdf'; copy.write_bytes(upright)
        report=_run_with_scans_as_lines(copy,progress=progress)
    if sha256(source.read_bytes()).hexdigest()!=digest: raise ValueError('source_changed_during_pipeline')
    record=orientation_record(payload,upright,turns,skews)
    report=with_original_digest(report,record['upright_copy_sha256'],digest)
    report['sheet_orientation']=record
    return report


def storeys_of_the_set(reports,page_titles,payload):
    """Which storey each floor plan is and what stands on it, dwelling by dwelling where the set draws several."""
    storeys={}
    try:
        from pb_residential_storey_footprints import (may_be_storeys_of_one_building, other_versions, outbuilding_name, outbuildings, plans_by_home, sheet_home, sheet_title_lines,
                                                      stacked_storeys, storeys_by_their_outer_walls)
        plans=[r for r in reports if r.get('status')=='CANDIDATE' and r.get('regions')]
        # a shed or pool house has its own roof and slab and stands on nothing of the house
        apart=outbuildings({int(r['page_index']):page_titles.get(int(r['page_index'])) for r in plans})
        for r in plans:
            if int(r['page_index']) in apart: r['separate_building']=outbuilding_name(page_titles[int(r['page_index'])])
        plans=[r for r in plans if int(r['page_index']) not in apart]
        # each dwelling of the set stands on its own, and so does another version of the same house
        groups=[[int(r['page_index']) for r in plans]]
        if len(plans)>1:
            with fitz.open(stream=payload,filetype='pdf') as home_doc:
                lines={i:sheet_title_lines(home_doc[i]) for i in groups[0]}
            versions=other_versions(lines)
            groups=[*([i] for i in versions),*plans_by_home({i:sheet_home(t) for i,t in lines.items() if i not in versions})]
        for group in groups:
            here=[r for r in plans if int(r['page_index']) in group]
            storeys.update(stacked_storeys(here))
        # a second look once one building of the set has shown that its plans stand apart as their titles do
        for group,layout_known in [*((g,False) for g in groups),*((g,True) for g in groups)]:
            if layout_known and not any(s.get('stacked_by')=='outer_walls_and_titles' for s in storeys.values()): break
            here=[r for r in plans if int(r['page_index']) in group]
            unproven=[i for i in group if storeys.get(i,{}).get('stacking_unproven')]
            if not unproven: continue
            from pb_source_floor_plan_page_scope import drawn_floor_plan_title
            titles=page_titles
            from pb_residential_storey_footprints import sheets_drawn_twice
            with fitz.open(stream=payload,filetype='pdf') as title_doc:
                from pb_residential_shared_sheet_lines import sheet_frame, sheet_lines
                from pb_residential_storey_footprints import sheet_storey_title
                storey_titles=[titles.get(i) or drawn_floor_plan_title(title_doc[i]) for i in unproven]
                storey_titles=[sheet_storey_title((title_doc[i].get_text() or '').splitlines()) or t for i,t in zip(unproven,storey_titles)]
                twice=sheets_drawn_twice([(i,title_doc[i].get_text()) for i in unproven])
                others=[i for i in range(len(title_doc)) if i not in {int(r['page_index']) for r in plans}]
                seen={}
                def _lines_on(lower,upper):
                    if 'frame' not in seen:
                        some=others[::max(1,len(others)//4)][:4]
                        seen['frame']=sheet_frame(sheet_lines(title_doc[i]) for i in some)
                    for i in (lower,upper):
                        if i not in seen: seen[i]=sheet_lines(title_doc[i])
                    return seen[lower],seen[upper],seen['frame']
                from pb_residential_storey_footprints import level_lines, lifts_named, names_a_floor_under_level_one, numbered_treads, title_place
                def _lifts_on(i): return lifts_named(title_doc[i])
                from pb_residential_storey_footprints import storey_span as _span, titles_read_together
                together=dict(zip(unproven,storey_titles)); standing_here=here
                if any(_span(t) is None for t in together.values()):
                    lettering={int(r['page_index']):[*(title_doc[int(r['page_index'])].get_text() or '').splitlines(),*(str(w[4]) for w in r.get('ocr_words') or () if len(w)>4)] for r in here}
                    found=titles_read_together(lettering,together)
                    if len(found)>1 and all(_span(t) is not None for t in found.values()):
                        together=found; standing_here=[r for r in here if int(r['page_index']) in found]
                by_walls=storeys_by_their_outer_walls(standing_here,together,drawn_twice=tuple(twice),lines_on=_lines_on,lifts_on=_lifts_on,
                                                     title_on=lambda i:title_place(title_doc[i]),layout_known=layout_known,
                                                     level_lines_on=lambda i:level_lines(title_doc[i]),numbers_on=lambda i:numbered_treads(title_doc[i]),
                                                     level_one_is_the_ground=lambda:not names_a_floor_under_level_one([p.get_text() for p in title_doc]))
            if may_be_storeys_of_one_building(storey_titles):
                from pb_residential_storey_footprints import stand_on_the_ground_alone
                with fitz.open(stream=payload,filetype='pdf') as own_doc:
                    alone=stand_on_the_ground_alone(here,{
                        int(r['page_index']):'\n'.join([own_doc[int(r['page_index'])].get_text() or '',*(str(w[4]) for w in r.get('ocr_words') or () if len(w)>4)]) for r in here}) if not by_walls else set()
                for i in unproven:
                    if i not in alone: storeys[i]['may_count_twice']=True
            storeys.update(by_walls)
        for group in groups:                     # one plan to a home, and nothing says whether the homes stand beside or on each other
            if len(groups)>1 and len(group)==1: storeys.setdefault(group[0],{'stacking_unproven':True})
        for group in groups:
            standing=[storeys[i] for i in group if 'level' in storeys.get(i,{})]
            for s in standing: s['storeys_in_building']=len(standing)
            lowest=min(standing,key=lambda s:s['level'],default=None)
            if lowest is not None: lowest['floor_plans_above']=[i for i in group if storeys.get(i,{}).get('level',0)>lowest['level']]
            if len(groups)>1:
                for i in group:
                    if i in storeys: storeys[i]['building']=group[0]
        from pb_residential_storey_footprints import draws_several_storeys, mark_shared_stairs, sheet_storey_title, storey_span
        mark_shared_stairs(reports,storeys)
        with fitz.open(stream=payload,filetype='pdf') as storey_doc:
            for i,s in storeys.items():          # a basement has ground over the part past the floor above, however its place was found
                if s.get('storey_above') and not s.get('storey_below') and not s.get('under_ground'):
                    span=storey_span(sheet_storey_title((storey_doc[i].get_text() or '').splitlines()) or page_titles.get(i))
                    if span and span[1]<=-1: s['under_ground']=True
            for r in reports:
                if r.get('status')=='CANDIDATE' and draws_several_storeys(r,storey_doc[r['page_index']].get_text()):
                    storeys.setdefault(int(r['page_index']),{})['may_count_twice']=True
            from pb_residential_floor_rise import level_of_the_floor, rises_on_elevations, rises_to_the_next_floor
            from pb_residential_numbered_storey_heights import storeys_and_sizes
            spans={int(r['page_index']):storey_span(sheet_storey_title((storey_doc[r['page_index']].get_text() or '').splitlines()) or page_titles.get(int(r['page_index']))) for r in plans}
            if len(plans)>1 or any(spans.values()):
                here={int(r['page_index']):(spans[int(r['page_index'])],level_of_the_floor(storey_doc[r['page_index']].get_text('words'),r['regions'])) for r in plans}
                drawn=[storeys_and_sizes(storey_doc[i])[0] for i in range(len(storey_doc)) if i not in here]
                for i,rise in {**rises_on_elevations([s for s in drawn if s],spans),**rises_to_the_next_floor(here)}.items():
                    storeys.setdefault(i,{})['rise_to_next_floor_mm']=rise
    except (ValueError,KeyError,TypeError,IndexError,AttributeError) as exc:
        raise RuntimeError('ordered_geometry_storey_reconciliation_failed') from exc
    return storeys


def _run_upright_geometry(pdf_path, *, expected_source_sha256=None, progress=lambda stage:None):
    """Automatic document classification, then one locked pipeline per plan.

    Review candidates only: no fallback to a guessed envelope or old takeoff.
    """
    from pb_source_floor_plan_page_scope import _classify_owned_pdf_scope, FLOOR_PLAN
    from pb_new_source_trace_preview import source_native_trace_preview
    from pb_geometry_approved_interior import trace_approved_interior, structural_plan_with_legend_only
    from pb_new_source_modality_router import classify_source_page_modality
    from pb_shared_native_vector_inventory import shared_native_drawings, shared_native_words
    from pb_residential_candidate_review import register_candidate_evidence, collect_candidate_evidence
    from copy import deepcopy
    import pb_page_traces_kept as page_traces
    source=Path(pdf_path); payload=source.read_bytes(); digest=sha256(payload).hexdigest()
    if expected_source_sha256 is not None and expected_source_sha256!=digest: raise ValueError('registered_source_digest_mismatch')
    progress('Select structural and dimension pages')
    source_scope=_classify_owned_pdf_scope(payload)
    with fitz.open(stream=payload,filetype='pdf') as doc:
        decisions=tuple(source_scope.decisions)
        named=_PLANS_NAMED.get()
        if named and not any(d.classification==FLOOR_PLAN for d in decisions):
            from dataclasses import replace
            decisions=tuple(replace(d,classification=FLOOR_PLAN,reason_code='floor_plan_named_by_the_estimator') if d.page_index in named else d for d in decisions)
            source_scope=replace(source_scope,decisions=decisions)
        if sorted(d.page_index for d in decisions) != list(range(len(doc))):
            raise ValueError('ordered_geometry_document_page_scope_invalid')
        routes={}
        for d in decisions:
            if d.classification!=FLOOR_PLAN: continue
            page_d=doc[d.page_index]
            vec_cnt=len(shared_native_drawings(page_d))
            mod_route=classify_source_page_modality(page_d,vector_path_count=vec_cnt,residential_format_review=True).route
            if mod_route=='native_vector' and len(shared_native_words(page_d))<20 and vec_cnt>=800:
                mod_route='outlined_vector_cad'
            routes[d.page_index]=mod_route
    shared_ocr=None
    registration=None
    def _read_sheets_ahead(page_index):
        """Start the OCR this page, the next plan and their height sheets will ask for, so it runs while walls are traced."""
        nonlocal registration
        from pb_parallel_ocr_reads import ParallelReader
        if not isinstance(shared_ocr,ParallelReader): return
        try:
            from pb_residential_heights_ceilings import OUTLINED_PAGE_MAX_NATIVE_WORDS,height_sheet_images,ocr_page_already_read
            from pb_residential_ingestion_suite import plan_sheet_images
            from pb_residential_opening_heights import SCHEDULE_MIN_NATIVE_WORDS,is_schedule_sheet
            with fitz.open(source) as doc:
                later=[d.page_index for d in decisions if d.page_index>page_index and routes.get(d.page_index)=='outlined_vector_cad']
                for i in [page_index,*later[:1]]:
                    shared_ocr.begin([part[2] for part in plan_sheet_images(doc[i])])
                if registration is None:
                    registration=register_candidate_evidence(source,digest,source_scope)
                sheets={l['target_page_index'] for l in registration.get('cross_sheet_links',())
                        if l.get('floor_plan_page_index')==page_index and l.get('target_role') in ('elevation','section','schedule')}
                schedules={int(s['page_index']) for s in registration.get('sheets',()) if is_schedule_sheet(s)}
                for i in sorted(sheets|schedules):
                    few=SCHEDULE_MIN_NATIVE_WORDS if i in schedules else OUTLINED_PAGE_MAX_NATIVE_WORDS
                    if len(shared_native_words(doc[i]))<few and not ocr_page_already_read(source,doc[i],shared_ocr):
                        shared_ocr.begin(height_sheet_images(doc[i]))
        except (ValueError,RuntimeError,OSError,AttributeError,TypeError,KeyError):
            pass  # reading ahead only saves time; every read still happens where it is needed
    waking=None
    def _wake_the_reader(page_index):
        """Load the text reader and begin this plan's lettering while the strict tracer has its turn: it hands most plans on.

        The sheet is drawn here, on this thread; only the reader itself runs beside the tracing. Same pixels, same reading.
        """
        nonlocal waking
        if shared_ocr is not None or waking is not None: return
        try:
            from pb_parallel_ocr_reads import parallel_reader
            from pb_residential_ingestion_suite import plan_sheet_images
            with fitz.open(source) as doc: images=[part[2] for part in plan_sheet_images(doc[page_index])]
        except (ValueError,RuntimeError,OSError,ImportError):
            return
        def wake():
            reader=parallel_reader()             # None on a small host: it loads its one reader only when that is needed
            if reader is not None: reader.begin(images)
            return reader
        from concurrent.futures import ThreadPoolExecutor
        worker=ThreadPoolExecutor(max_workers=1)
        waking=worker.submit(wake)
        worker.shutdown(wait=False)
    def _reader_awake():
        """The reader begun beside the tracing, once it is ready; None when there is none."""
        nonlocal waking,shared_ocr
        if waking is not None:
            begun,waking=waking,None
            try: shared_ocr=begun.result()
            except Exception: pass  # asked for again where it is needed
        return shared_ocr
    def _outlined_review(page_index,stages,beside_other_views=False):
        nonlocal shared_ocr
        from pb_residential_ingestion_suite import trace_outlined_vector_floor_plan
        _reader_awake()
        if shared_ocr is None:
            try:
                from pb_parallel_ocr_reads import shared_reader
                shared_ocr=shared_reader()
            except Exception:
                shared_ocr=None
        _read_sheets_ahead(page_index)
        traced=trace_outlined_vector_floor_plan(source,page_index,ocr_engine=shared_ocr,**({'beside_other_views':True} if beside_other_views else {}))
        stages.require_identity(traced)
        if traced.get('status')!='CANDIDATE' or not traced.get('mm_per_pt'):
            raise ValueError(traced.get('reason') or 'outlined_vector_cad_unavailable')
        stages.done('outlined_vector_scale_and_walls_checked')
        stages.done('outlined_vector_wall_inventory_locked')
        stages.done('outlined_vector_openings_and_faces_collected')
        stages.done('bounded_regions_and_shared_spaces')
        result=dict(traced,stage_order=list(stages.raw),review_only=True)
        stages.require_candidate(result)
        scale_val=float(result['mm_per_pt'])
        fig_witnesses=[
            {'id':f'outlined-face-{i}','value_mm':round(float(m['dimensions_mm'][0]),1),'bbox_pdf_pts':None,'bound_wall_id':rid}
            for i,(rid,m) in enumerate((result.get('figured_room_matches') or {}).items())
            if m.get('dimensions_mm')
        ]
        if not fig_witnesses:
            fig_witnesses=[{'id':'outlined-scale-ratio','value_mm':float(result.get('scale_ratio') or 100)*10.0,'bbox_pdf_pts':None,'bound_wall_id':'scale_bar'}]
        dimension_stage={
            'status':'CANDIDATE',
            'scale':{'status':'CONSENSUS','mm_per_pt':scale_val,'scale_ratio':result.get('scale_ratio'),'basis':'outlined_vector_scale_authenticated'},
            'figures':fig_witnesses,
            'reference_lines':[{'id':f['id'],'axis':'horizontal','value_mm':f['value_mm'],'bound_wall_id':f['bound_wall_id']} for f in fig_witnesses],
        }
        return result,dimension_stage
    reports=[]
    awaiting_evidence=[]
    registration_error=None
    for d in decisions:
        if d.classification!=FLOOR_PLAN: continue
        route=routes[d.page_index]
        stages=_PageStageOrder(digest,d.page_index,route,progress)
        # A bound floor plan accompanied only by its legend is not a second
        # physical drawing. All real mixed drawing types remain blocked.
        # A plan drawn with its own elevations is read by itself where its part of the sheet can be told from theirs.
        beside_views=not structural_plan_with_legend_only(d)
        if beside_views and route=='native_vector':                  # only the review reader can part them
            route=routes[d.page_index]='outlined_vector_cad'
            stages=_PageStageOrder(digest,d.page_index,route,progress)
        if beside_views and route!='outlined_vector_cad':
            reason='mixed_sheet_requires_isolation'
            reports.append(dict(page_index=d.page_index,status='ABSTAINED',reason=reason,
                                stage_order=[],pipeline_receipt=stages.receipt(accepted=False,reason=reason)))
            continue
        stages.select()
        try:
            if route not in PRODUCER_STAGES:
                raise ValueError('ordered_geometry_source_route_unsupported')
            progress(f'Page {d.page_index+1}: clean source and trace exterior')
            with fitz.open(stream=payload,filetype='pdf') as key_doc: trace_key=page_traces.key_for(key_doc,d.page_index,route)
            traced_before=page_traces.find(trace_key,digest)
            if traced_before is not None:
                result,dimension_stage,done_route,done_stages,source_route=traced_before
                stages=_PageStageOrder(digest,d.page_index,done_route,progress)
                stages.select()
                for stage in done_stages: stages.done(stage)
                stages.require_candidate(result)
                routes[d.page_index]=source_route
            elif route=='tiled_raster_underlay':
                trace,_=source_native_trace_preview(source,d.page_index,include_preview_png=False,raster_ordered_review=True,
                    raster_review_progress=stages.done)
                stages.require_identity(trace)
                result=trace.get('raster_ordered_geometry_review') or dict(status='ABSTAINED',reason='raster_ordered_review_unavailable')
                result=dict(result,source_sha256=digest,page_index=d.page_index,review_only=True)
                stages.require_candidate(result)
                dimension_stage=trace.get("dimension_reference_stage")
            elif route=='outlined_vector_cad':
                result,dimension_stage=_outlined_review(d.page_index,stages,beside_views)
            else:
                dimension_review=None
                if route=='native_vector': _wake_the_reader(d.page_index)
                try:
                    exterior,_=source_native_trace_preview(source,d.page_index,exterior_only=True,include_preview_png=False)
                    stages.require_identity(exterior)
                    if exterior.get('native_preflight_status')!='CANDIDATE':
                        dimension_review=exterior.get('ring_dimension_review')
                        reason=exterior.get('reason')
                        if not isinstance(reason,str) or not reason:
                            reason='native_preflight_reason_missing'
                        raise ValueError(f'exterior_preflight:{reason}')
                    # Only the historical exterior replay validator can admit the
                    # interior. Its callback records actual acceptance, not launch.
                    baseline=trace_approved_interior(source,exterior,progress=progress,
                        on_exterior_replayed=lambda:stages.done('exterior_candidate_checked'))
                    stages.require_identity(baseline)
                    if baseline.get('status')!='CANDIDATE' or baseline.get('quantity_authorized') is not False or baseline.get('commercial_publishable') is not False:
                        raise ValueError('ordered_geometry_wall_inventory_unavailable')
                    locked=_wall_inventory_digest(baseline)
                    stages.done('native_wall_inventory_and_hashes_locked')
                    result=complete_fixed_wall_stage(source,baseline,progress=stages.done)
                    if locked!=_wall_inventory_digest(baseline) or locked!=result.get('wall_inventory_sha256'):
                        raise ValueError('ordered_geometry_wall_inventory_changed')
                    result.update(exterior=exterior,baseline=baseline,stage_order=list(stages.raw))
                    stages.require_candidate(result)
                    dimension_stage=baseline.get('dimension_reference_stage')
                except ValueError as native_exc:
                    # CL01: a vector floor plan the strict native exterior gate
                    # cannot admit is re-read by the CAD review tracer (keyed room
                    # legends, drawn openings, wall envelope). Review-only; the
                    # native abstention reason is kept on the result.
                    if route!='native_vector':
                        raise
                    fallback=_PageStageOrder(digest,d.page_index,'outlined_vector_cad',progress)
                    fallback.select()
                    try:
                        result,dimension_stage=_outlined_review(d.page_index,fallback)
                    except ValueError as review_exc:
                        # say why the sheet gave no rooms, not why the strict route passed it on; a broken safeguard is always named
                        if str(native_exc).startswith('ordered_geometry_'): raise native_exc
                        raise ValueError(str(review_exc) or str(native_exc)) from native_exc
                    stages=fallback
                    routes[d.page_index]='native_vector_to_cad_review'
                    result['native_route_abstained_reason']=str(native_exc)
                    result['source_route_fallback']='native_vector_to_cad_review'
                    if dimension_review is not None:
                        result['native_exterior_dimension_review']=dimension_review
            if traced_before is None:
                page_traces.keep(trace_key,digest,(result,dimension_stage,stages.route,list(stages.raw),routes[d.page_index]))
            result['pipeline_receipt']=stages.receipt(accepted=True)
            reports.append(result)
            awaiting_evidence.append((len(reports)-1,d,stages,result,dimension_stage))
        except (ValueError,RuntimeError,OSError) as exc:
            reason=str(exc)
            reports.append(dict(page_index=d.page_index,status='ABSTAINED',reason=reason,stage_order=list(stages.raw),
                                quantity_authorized=False,commercial_publishable=False,
                                pipeline_receipt=stages.receipt(accepted=False,reason=reason)))
    from pb_residential_scale_unprinted import sheets_to_leave_out
    unsized=sheets_to_leave_out(reports)
    for slot,d,stages,_result,_dimensions in awaiting_evidence:
        if d.page_index in unsized:
            reason='outlined_vector_scale_unauthenticated'
            reports[slot]=dict(page_index=d.page_index,status='ABSTAINED',reason=reason,stage_order=list(stages.raw),
                               quantity_authorized=False,commercial_publishable=False,
                               pipeline_receipt=stages.receipt(accepted=False,reason=reason))
    awaiting_evidence=[e for e in awaiting_evidence if e[1].page_index not in unsized]
    # Evidence waits until every storey is traced: a lower roof stops where the storey above stands on it.
    storeys=storeys_of_the_set(reports,{d.page_index:getattr(d,'title',None) for d in decisions},payload)
    for r in reports:                       # where each storey stands over the lowest, for the 3D model of the whole building
        s=storeys.get(int(r['page_index'])) or {}
        if r.get('status')=='CANDIDATE' and s.get('level') is not None and s.get('shift_to_lowest_pts') is not None:
            r['storey_standing']=dict(level=int(s['level']),building=str(s.get('building') or ''),shift_to_lowest_pts=[round(float(v),3) for v in s['shift_to_lowest_pts']])
    from pb_residential_storeys_on_one_sheet import storeys_on_this_sheet
    with fitz.open(stream=payload,filetype='pdf') as sheet_doc:
        for r in reports:                   # two storeys of one house beside each other on the sheet: one slab and one roof, not two
            if r.get('status')!='CANDIDATE' or not (r.get('exterior_wall_envelope') or {}).get('other_outer_rings_pdf_pts'): continue
            if 'level' in (storeys.get(int(r['page_index'])) or {}): continue
            native=sheet_doc[r['page_index']].get_text('words')
            beside=storeys_on_this_sheet(r,[*native,*(r.get('ocr_words') or ())])
            if not beside: continue
            r['storeys_on_this_sheet']=beside
            if beside['shift_upper_to_lower_pts']:
                for k in ('may_count_twice','stacking_unproven'): storeys.get(int(r['page_index']),{}).pop(k,None)
    opening_heights=None
    for slot,d,stages,result,dimension_stage in awaiting_evidence:
        try:
            # The sole geometry controller remains the producer. A failed
            # diagnostic donor cannot discard an accepted locked geometry.
            try:
                if registration is None:
                    if registration_error is not None:
                        raise ValueError(registration_error)
                    try:
                        registration=register_candidate_evidence(source,digest,source_scope)
                    except (ValueError,RuntimeError,OSError,AttributeError,TypeError,KeyError) as exc:
                        registration_error=str(exc)
                        raise
                if opening_heights is None:
                    from pb_residential_opening_heights import OpeningHeightReader
                    opening_heights=OpeningHeightReader(source,reports,storeys,registration)
                original_geometry=sha256(json.dumps([result.get('openings'),result.get('regions'),result.get('wall_inventory_sha256')],sort_keys=True).encode()).hexdigest()
                sidecar=collect_candidate_evidence(source,digest,deepcopy(result),deepcopy(dimension_stage),deepcopy(registration),
                    storey=storeys.get(d.page_index),opening_heights=opening_heights,
                    progress=lambda stage:progress(f'Page {d.page_index+1}: {stage}'))
                if original_geometry!=sha256(json.dumps([result.get('openings'),result.get('regions'),result.get('wall_inventory_sha256')],sort_keys=True).encode()).hexdigest():
                    raise RuntimeError('residential_evidence_mutated_locked_geometry')
                if (sidecar.get('source_sha256')!=digest or sidecar.get('page_index')!=d.page_index
                        or sidecar.get('quantity_authorized') is not False or sidecar.get('commercial_publishable') is not False):
                    raise ValueError('residential_evidence_receipt_identity_or_authority_mismatch')
                result['residential_review']=sidecar
            except (ValueError,RuntimeError,OSError,AttributeError,TypeError,KeyError) as exc:
                if str(exc)=='residential_evidence_mutated_locked_geometry':
                    raise
                result['residential_review']=dict(status='ABSTAINED',reason=str(exc),quantity_authorized=False,commercial_publishable=False)
        except (ValueError,RuntimeError,OSError) as exc:
            reason=str(exc)
            reports[slot]=dict(page_index=d.page_index,status='ABSTAINED',reason=reason,stage_order=list(stages.raw),
                               quantity_authorized=False,commercial_publishable=False,
                               pipeline_receipt=stages.receipt(accepted=False,reason=reason))
    if hasattr(_reader_awake(),'forget_ahead'): shared_ocr.forget_ahead()
    if sha256(source.read_bytes()).hexdigest()!=digest: raise ValueError('source_changed_during_pipeline')
    selected=[r['page_index'] for r in reports]
    out_report=dict(source_sha256=digest,pages=reports,drawing_set_registration=registration,quantity_authorized=False,commercial_publishable=False,
                    controller=CONTROLLER_VERSION,
                    page_selection=[dict(page_index=d.page_index,classification=d.classification,
                                         selected=d.page_index in selected,source_route=routes.get(d.page_index),
                                         **({'reason_code':d.reason_code} if getattr(d,'reason_code',None)=='floor_plan_named_by_the_estimator' else {}))
                                    for d in decisions])
    from pb_residential_storey_footprints import other_versions, sheet_title_lines, sheets_drawn_twice
    read=[r for r in reports if r.get('status')=='CANDIDATE']
    if len(read)>1:
        with fitz.open(source) as doc:
            twice={**sheets_drawn_twice([(r['page_index'],doc[r['page_index']].get_text()) for r in read]),
                   **other_versions({r['page_index']:sheet_title_lines(doc[r['page_index']]) for r in read})}
        for r in read:
            if r['page_index'] in twice: r['already_drawn_on']=twice[r['page_index']]
        from pb_residential_electrical_counts import listed_once_for_the_building
        from pb_residential_takeoff_schedule import points_listed_on_each_plan
        listed_once_for_the_building(read)
        from pb_residential_outside_works import site_work_listed_once
        site_work_listed_once([r for r in read if not r.get("already_drawn_on")])
        taken=[(r.get('residential_review') or {}).get('unified_nine_trade_takeoff') or {} for r in read]
        listed=[t for t in taken if t.get('schedule') and ((t.get('complete_trades') or {}).get('electrical_and_plumbing') or {}).get('electrical')]
        wired=[t['complete_trades']['electrical_and_plumbing']['electrical'] for t in listed]
        points_listed_on_each_plan([t['schedule'] for t in listed],[w.get('source_pages') or () if w.get('total_fixture_count') else () for w in wired])
    first=next((s for r in read if not r.get('already_drawn_on')
                for s in [((r.get('residential_review') or {}).get('unified_nine_trade_takeoff') or {}).get('schedule')] if s),None)
    if first:
        from pb_residential_demolition import add_demolition, demolition_of_the_set
        def _read_image(image):
            nonlocal shared_ocr
            if shared_ocr is None:
                from pb_parallel_ocr_reads import shared_reader
                shared_ocr=shared_reader()
            return shared_ocr(image)
        try:
            with fitz.open(source) as doc: add_demolition(first,demolition_of_the_set(doc,_read_image))
        except (ValueError,RuntimeError,OSError,ImportError): pass  # an extra; the floor plans are read either way
    try:
        from pb_residential_complete_trades import aggregate_multistorey_building_takeoff
        out_report['multistorey_rollup']=aggregate_multistorey_building_takeoff(out_report)
    except Exception:
        pass
    try:
        from pb_residential_ingestion_suite import align_multistorey_levels
        out_report['multistorey_alignment']=align_multistorey_levels([r for r in reports if not r.get('already_drawn_on') and not r.get('separate_building')])
    except Exception:
        pass
    return out_report


def render_fixed_regions(page, result):
    """Display all enclosed region candidates, with narrow residuals distinct."""
    colors={'named_region':(.15,.55,.42),'circulation_candidate':(.18,.38,.82),'fixture_supported_wc_candidate':(.66,.25,.68),'narrow_void_review':(.75,.45,.08),'unclassified_enclosed_region':(.75,.45,.08)}
    with fitz.open() as out:
        target=out.new_page(width=page.rect.width,height=page.rect.height)
        target.show_pdf_page(target.rect,page.parent,page.number)
        for r in result['regions']:
            col=colors[r['role']]; p=polygon(r); sh=target.new_shape()
            for ring in [p.exterior,*p.interiors]: sh.draw_polyline([fitz.Point(*v)*page.rotation_matrix for v in ring.coords])
            sh.finish(color=col,fill=col,fill_opacity=.22,width=.7,even_odd=True);sh.commit()
            if r['role'] in ('circulation_candidate','fixture_supported_wc_candidate'):
                a=fitz.Point(*p.representative_point().coords[0])*page.rotation_matrix
                target.insert_text(a,r['display_name'],fontsize=6,color=col)
        return target.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False).tobytes('png')


def render_colour_coded_trace_overlay(page, result):
    """Render mandatory colour-coded visual tracing overlay on the original PDF page.

    Colours (owner specification):
      - Walls: blue
      - Doors: green
      - Windows: orange
      - Openings (open passages / open frames): yellow
      - Unmatched dimension hashes / rejected candidates: highlighted red-magenta
    """
    WALL_BLUE = (0.05, 0.35, 0.90)
    DOOR_GREEN = (0.08, 0.72, 0.22)
    WINDOW_ORANGE = (0.95, 0.52, 0.05)
    OPENING_YELLOW = (0.95, 0.85, 0.05)
    UNMATCHED_RED = (0.92, 0.08, 0.32)

    from pb_residential_opening_rules import classify_opening_category

    with fitz.open() as out:
        target = out.new_page(width=page.rect.width, height=page.rect.height)
        target.show_pdf_page(target.rect, page.parent, page.number)
        rot = page.rotation_matrix

        # 1. Walls (blue): native baseline walls + exterior outline (or region boundaries on raster)
        baseline = result.get("baseline") or {}
        wall_rows = list(baseline.get("walls") or ()) + list(baseline.get("fills") or ())
        if wall_rows:
            for w in wall_rows:
                p = polygon(w)
                sh = target.new_shape()
                for ring in [p.exterior, *p.interiors]:
                    sh.draw_polyline([fitz.Point(*v) * rot for v in ring.coords])
                sh.finish(color=WALL_BLUE, fill=WALL_BLUE, fill_opacity=0.25, width=0.9, even_odd=True)
                sh.commit()
        else:
            for r in result.get("regions") or ():
                p = polygon(r)
                sh = target.new_shape()
                for ring in [p.exterior, *p.interiors]:
                    sh.draw_polyline([fitz.Point(*v) * rot for v in ring.coords])
                sh.finish(color=WALL_BLUE, width=1.1)
                sh.commit()

        # 2. Openings: Doors (green), Windows (orange), Open passages (yellow)
        # The picture says what the take-off counted, so a passage it settled on is not coloured as a window.
        taken = (result.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}
        counted_as = {str(o.get("opening_id")): o.get("opening_category") for o in taken.get("openings") or ()}
        for op in result.get("openings") or ():
            b = op.get("bounds_pdf_pts")
            if not (isinstance(b, (list, tuple)) and len(b) == 4):
                continue
            cat = counted_as.get(str(op.get("opening_id"))) or classify_opening_category(op)
            if cat == "window":
                col = WINDOW_ORANGE
            elif cat == "open_passage":
                col = OPENING_YELLOW
            else:
                col = DOOR_GREEN
            rect = fitz.Rect(*b) * rot
            sh = target.new_shape()
            sh.draw_rect(rect)
            sh.finish(color=col, fill=col, fill_opacity=0.45, width=1.3)
            sh.commit()

        # 3. Unmatched dimension hashes & rejected candidates (highlighted red-magenta)
        review = result.get("residential_review") or {}
        dim_auth = review.get("dimension_authority") or {}
        for rej in dim_auth.get("rejected_unrelated_figures") or ():
            b = rej.get("bbox_pdf_pts")
            if isinstance(b, (list, tuple)) and len(b) == 4:
                rect = fitz.Rect(*b) * rot
                sh = target.new_shape()
                sh.draw_rect(rect + (-2, -2, 2, 2))
                sh.finish(color=UNMATCHED_RED, width=1.4)
                sh.commit()
        dim_stage = baseline.get("dimension_reference_stage") or {}
        for ref in dim_stage.get("reference_lines") or ():
            if isinstance(ref, dict) and not ref.get("bound_wall_id") and ref.get("bbox_pdf_pts"):
                rect = fitz.Rect(*ref["bbox_pdf_pts"]) * rot
                sh = target.new_shape()
                sh.draw_rect(rect + (-2, -2, 2, 2))
                sh.finish(color=UNMATCHED_RED, width=1.4)
                sh.commit()

        return target.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False).tobytes("png")


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf")
    parser.add_argument("output_dir")
    args=parser.parse_args()
    output=Path(args.output_dir); output.mkdir(parents=True,exist_ok=True)
    report=run_ordered_geometry(args.pdf,progress=lambda s:print(s,flush=True))
    (output/"fixed-wall-report.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    from pb_sheet_orientation import drawn_upright
    with fitz.open(stream=drawn_upright(Path(args.pdf).read_bytes(),report),filetype="pdf") as doc:
        for row in report["pages"]:
            if row["status"]=="CANDIDATE":
                (output/f'page-{row["page_index"]+1:03d}-fixed-regions.png').write_bytes(render_fixed_regions(doc[row["page_index"]],row))
                (output/f'page-{row["page_index"]+1:03d}-colour-trace.png').write_bytes(render_colour_coded_trace_overlay(doc[row["page_index"]],row))
