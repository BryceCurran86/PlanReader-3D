"""Ordered source-native candidate geometry: no wall mutation after hash binding."""
from collections import defaultdict
from hashlib import sha256
import json
import re
from pathlib import Path
import fitz
from shapely.geometry import Polygon, box
from pb_next_wall_ring_preview import _closed_union
from pb_source_layer_roles import source_wall_layer_role, layer_words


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


def run_ordered_geometry(pdf_path, *, expected_source_sha256=None, progress=lambda stage:None):
    """Automatic document classification, then one locked pipeline per plan.

    Review candidates only: no fallback to a guessed envelope or old takeoff.
    """
    from pb_source_floor_plan_page_scope import classify_source_floor_plan_pages, FLOOR_PLAN
    from pb_new_source_trace_preview import source_native_trace_preview
    from pb_geometry_approved_interior import trace_approved_interior
    from pb_new_source_modality_router import classify_source_page_modality
    from pb_residential_cross_sheet_registration import (
        audit_dimension_chain_authority,
        register_residential_drawing_set,
    )
    from pb_residential_opening_rules import build_opening_completeness_audit
    from pb_residential_heights_ceilings import (
        extract_ceiling_pitches_and_features,
        extract_floor_and_ceiling_heights,
    )
    from pb_residential_materials_measurements import (
        compute_independent_residential_measurements,
        identify_wall_finishes_across_sheets,
    )
    source=Path(pdf_path); digest=sha256(source.read_bytes()).hexdigest()
    if expected_source_sha256 is not None and expected_source_sha256!=digest: raise ValueError('registered_source_digest_mismatch')
    progress('Select structural and dimension pages')
    with fitz.open(source) as doc:
        scope=classify_source_floor_plan_pages(doc,range(len(doc)),allow_corroborated_ocr_titles=True)
        decisions=scope.decisions
        page_modalities={
            d.page_index: classify_source_page_modality(doc[d.page_index])
            for d in decisions if d.classification==FLOOR_PLAN
        }
        raster_pages={
            idx for idx, mod in page_modalities.items()
            if mod.route in ('tiled_raster_underlay', 'raster_backed_scan')
        }
        page_words_by_index={
            d.page_index: tuple(doc[d.page_index].get_text('words'))
            for d in decisions if d.classification==FLOOR_PLAN
        }
    drawing_set_registration=register_residential_drawing_set(
        source, expected_source_sha256=digest, allow_corroborated_ocr_titles=False,
    )
    adm_pkt=drawing_set_registration.get('admission_packet') or {}
    height_evidence_pages=sorted(set(adm_pkt.get('elevation_pages', ())) | set(adm_pkt.get('section_pages', ())))
    heights_evidence=extract_floor_and_ceiling_heights(
        source,
        evidence_page_indices=height_evidence_pages if height_evidence_pages else None,
    )
    ceiling_pages=sorted(set(adm_pkt.get('floor_plan_pages', ())) | set(height_evidence_pages) | set(adm_pkt.get('roof_plan_pages', ())))
    ceiling_features=extract_ceiling_pitches_and_features(
        source,
        page_indices=ceiling_pages if ceiling_pages else None,
    )
    wall_finish_pages=sorted(set(adm_pkt.get('floor_plan_pages', ())) | set(adm_pkt.get('elevation_pages', ())))
    wall_finishes=identify_wall_finishes_across_sheets(
        source,
        page_indices=wall_finish_pages if wall_finish_pages else None,
        default_wall_height_mm=heights_evidence.ceiling_height_mm or heights_evidence.plate_height_mm,
    )
    reports=[]
    for d in decisions:
        if d.classification!=FLOOR_PLAN: continue
        raster=d.page_index in raster_pages
        modality=page_modalities[d.page_index]
        source_format=modality.to_dict() if hasattr(modality,'to_dict') else dict(route=getattr(modality,'route','native_vector'))
        # A bound floor plan accompanied only by its legend is not a second
        # physical drawing. All real mixed drawing types remain blocked.
        from pb_geometry_approved_interior import structural_plan_with_legend_only
        if not structural_plan_with_legend_only(d):
            reports.append(dict(page_index=d.page_index,status='ABSTAINED',reason='mixed_sheet_requires_isolation',source_format=source_format)); continue
        stages=[]
        def done(s): stages.append(s); progress(f'Page {d.page_index+1}: {s}')
        try:
            progress(f'Page {d.page_index+1}: clean source and trace exterior')
            if raster:
                trace,_=source_native_trace_preview(source,d.page_index,include_preview_png=False,raster_ordered_review=True,
                    raster_review_progress=lambda s:progress(f"Page {d.page_index+1}: {s}"))
                if trace.get('source_sha256')!=digest or trace.get('page_index')!=d.page_index:
                    raise ValueError('raster_source_identity_mismatch')
                result=trace.get('raster_ordered_geometry_review') or dict(status='ABSTAINED',reason='raster_ordered_review_unavailable')
                dim_audit=audit_dimension_chain_authority(
                    d.page_index,
                    trace.get('dimension_reference_stage'),
                    page_words=page_words_by_index.get(d.page_index, ()),
                )
                opening_audit=build_opening_completeness_audit(
                    result.get('openings', ()),
                    result.get('rejected_openings', ()),
                    mm_per_pt=dim_audit.mm_per_pt,
                    default_head_height_mm=heights_evidence.joinery_head_height_mm,
                    wall_height_mm=heights_evidence.ceiling_height_mm or heights_evidence.plate_height_mm,
                )
                measurements=compute_independent_residential_measurements(
                    result.get('regions', ()),
                    opening_audit.get('openings', ()),
                    mm_per_pt=dim_audit.mm_per_pt,
                    wall_height_mm=heights_evidence.ceiling_height_mm or heights_evidence.plate_height_mm,
                    page_words=page_words_by_index.get(d.page_index, ()),
                    dominant_pitch_degrees=ceiling_features.get('dominant_pitch_degrees'),
                    source_sha256=digest,
                )
                ordered_stages=[
                    '1_select_drawing_pages',
                    '2_remove_nonstructural_from_geometry',
                    '3_trace_external_walls',
                    '4_trace_internal_walls_and_match_hashes',
                    '5_lock_structural_wall_inventory',
                    '6_identify_and_authenticate_openings',
                    '7_close_and_classify_physical_rooms',
                    '8_apply_authenticated_dimensions_and_heights',
                    '9_identify_materials_and_finish_boundaries',
                    '10_calculate_floor_ceiling_and_wall_quantities',
                    '11_validate_and_release_verified_measurements',
                ]
                result=dict(result,source_sha256=digest,page_index=d.page_index,review_only=True,
                            source_format=source_format,
                            dimension_authority=dim_audit.to_dict(),
                            opening_completeness_audit=opening_audit,
                            heights_evidence=heights_evidence.to_dict(),
                            ceiling_features=ceiling_features,
                            wall_finishes=wall_finishes,
                            measurements=measurements,
                            ordered_pipeline_stages=ordered_stages,
                            physical_exterior_authenticated=False,quantity_authorized=False,commercial_publishable=False)
                reports.append(result)
                continue
            exterior,_=source_native_trace_preview(source,d.page_index,exterior_only=True,include_preview_png=False)
            done('exterior_candidate_checked')
            # A changed source candidate is replayed by reviewed_outer, not
            # accepted from an arbitrary user polygon or fabricated wall.
            baseline=trace_approved_interior(source,exterior,progress=progress)
            done('native_wall_inventory_and_hashes_locked')
            result=complete_fixed_wall_stage(source,baseline,progress=done)
            outer_bounds=polygon(baseline['approved_exterior']).bounds if isinstance(baseline,dict) and baseline.get('approved_exterior') else None
            dim_audit=audit_dimension_chain_authority(
                d.page_index,
                baseline.get('dimension_reference_stage') if isinstance(baseline,dict) else None,
                page_words=page_words_by_index.get(d.page_index, ()),
                outer_bounds_pdf_pts=outer_bounds,
            )
            opening_audit=build_opening_completeness_audit(
                result.get('openings', ()),
                result.get('rejected_openings', ()),
                mm_per_pt=dim_audit.mm_per_pt,
                default_head_height_mm=heights_evidence.joinery_head_height_mm,
                wall_height_mm=heights_evidence.ceiling_height_mm or heights_evidence.plate_height_mm,
            )
            measurements=compute_independent_residential_measurements(
                result.get('regions', ()),
                opening_audit.get('openings', ()),
                mm_per_pt=dim_audit.mm_per_pt,
                wall_height_mm=heights_evidence.ceiling_height_mm or heights_evidence.plate_height_mm,
                page_words=page_words_by_index.get(d.page_index, ()),
                dominant_pitch_degrees=ceiling_features.get('dominant_pitch_degrees'),
                source_sha256=digest,
            )
            ordered_stages=[
                '1_select_drawing_pages',
                '2_remove_nonstructural_from_geometry',
                '3_trace_external_walls',
                '4_trace_internal_walls_and_match_hashes',
                '5_lock_structural_wall_inventory',
                '6_identify_and_authenticate_openings',
                '7_close_and_classify_physical_rooms',
                '8_apply_authenticated_dimensions_and_heights',
                '9_identify_materials_and_finish_boundaries',
                '10_calculate_floor_ceiling_and_wall_quantities',
                '11_validate_and_release_verified_measurements',
            ]
            result.update(exterior=exterior,baseline=baseline,stage_order=stages,
                          source_format=source_format,
                          dimension_authority=dim_audit.to_dict(),
                          opening_completeness_audit=opening_audit,
                          heights_evidence=heights_evidence.to_dict(),
                          ceiling_features=ceiling_features,
                          wall_finishes=wall_finishes,
                          measurements=measurements,
                          ordered_pipeline_stages=ordered_stages)
            reports.append(result)
        except (ValueError,RuntimeError,OSError) as exc:
            reports.append(dict(page_index=d.page_index,status='ABSTAINED',reason=str(exc),stage_order=stages,source_format=source_format))
    if sha256(source.read_bytes()).hexdigest()!=digest: raise ValueError('source_changed_during_pipeline')
    return dict(source_sha256=digest,drawing_set_registration=drawing_set_registration,pages=reports,quantity_authorized=False,commercial_publishable=False)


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


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf")
    parser.add_argument("output_dir")
    args=parser.parse_args()
    output=Path(args.output_dir); output.mkdir(parents=True,exist_ok=True)
    report=run_ordered_geometry(args.pdf,progress=lambda s:print(s,flush=True))
    (output/"fixed-wall-report.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    with fitz.open(args.pdf) as doc:
        for row in report["pages"]:
            if row["status"]=="CANDIDATE":
                (output/f'page-{row["page_index"]+1:03d}-fixed-regions.png').write_bytes(render_fixed_regions(doc[row["page_index"]],row))
