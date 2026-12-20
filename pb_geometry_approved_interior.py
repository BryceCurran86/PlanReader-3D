"""Owner-reviewed exterior to native interior candidate replay, not quantity authority."""
from collections import Counter, defaultdict
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import json
import fitz
from shapely.geometry import Polygon, box
from pb_geometry_exterior_checkpoint import _resolve_hosted_aperture_faces
from pb_source_layer_roles import is_floor_finish_layer, is_source_wall_layer, layer_words
from pb_source_structural_cleanup import explicitly_nonwall_layer
from pb_user_assisted_review_topology import BarrierRecorder
from pb_next_wall_ring_preview import build_layered_wall_doorway_room_rings, LayeredBaseStripCache
from pb_dimension_referenced_room_stage import stage_for_page


def structural_plan_with_legend_only(decision):
    """A positively titled plan and its legend, schedule or notes are not two physical views."""
    from pb_source_floor_plan_page_scope import FLOOR_PLAN
    if decision is None or decision.classification != FLOOR_PLAN:
        return False
    if not decision.is_mixed_sheet:
        return True
    views=set(getattr(decision,'view_types',()))|set(getattr(decision,'viewport_types',()))
    return bool(FLOOR_PLAN in views and views<={FLOOR_PLAN,'legend','schedule','specification'}
                and (getattr(decision,'title',None) or getattr(decision,'authenticated_floor_plan_viewport_count',0)==1))


def reviewed_outer(page, receipt, digest, page_index):
    if (receipt.get('source_sha256') != digest or receipt.get('page_index') != page_index
            or receipt.get('native_preflight_status') != 'CANDIDATE'
            or receipt.get('remaining_unwitnessed_edges', [] if receipt.get('interior_tracing_allowed') is True else None) != []
            or receipt.get('physical_exterior_authenticated') is not False
            or receipt.get('quantity_authorized') is not False):
        raise ValueError('reviewed_exterior_scope_or_evidence_mismatch')
    outer = Polygon(receipt['polygon_pdf_pts'])
    walk = receipt.get('outside_walk') or {}
    if not outer.is_valid or outer.is_empty or outer.interiors:
        raise ValueError('reviewed_exterior_invalid')
    if receipt.get('party_dividers') and (walk.get('status') != 'CANDIDATE'
            or walk.get('unclosed_dwelling_sides') or walk.get('other_source_wall_band_count')
            or walk.get('enclosed_dwelling_zone_count',0)<2):
        raise ValueError('reviewed_shared_dwelling_exterior_incomplete')
    if receipt.get('exterior_candidate_geometry_changed'):
        points, proofs, remaining = _resolve_hosted_aperture_faces(page,
            receipt['source_topology_polygon_pdf_pts'],
            receipt['dimensions']['exterior_role_witness']['unwitnessed_edges'],receipt['opening_bridges'])
        if remaining or not proofs or not Polygon(points).equals(outer):
            raise ValueError('reviewed_aperture_geometry_not_reproduced')
    elif receipt.get('interior_tracing_allowed') is not True:
        raise ValueError('reviewed_exterior_missing_checkpoint')
    return outer


def structural_rows(rows):
    """Exclude source-typed nonstructural paths, retain original path ordinals."""
    blank = {'items': (), 'layer': '', 'fill': None, 'color': None}
    counts, kept = Counter(), []
    for row in rows:
        layer = row.get('layer') or ''
        if row.get('source_typed_role') != 'post' and not is_source_wall_layer(layer) and (
                is_floor_finish_layer(layer) or explicitly_nonwall_layer(layer)
                or ('marker' in layer_words(layer) and set(layer_words(layer)) & {'section','elevation','detail'}
                    and not set(layer_words(layer)) & {'wall','door','window','opening','jamb','column'})):
            if row.get('items'):
                counts[layer] += 1
            kept.append(blank)
        else:
            kept.append(row)
    return tuple(kept), dict(counts)


def clean_ordered_native_rows(page, raw, words):
    """Reuse established native drafting masks before interior tracing.

    The unmodified source inventory remains available to figure, hash and
    semantic readers. All exclusions retain native indices; never delete
    structural/opening owners or source-typed posts in the additional passes.
    """
    from pb_layered_wall_doorway_room_ring_shadow import mask_native_outline_recovery_drawings
    from pb_new_typed_vector_ink_scope import scope_outlined_vector_lettering
    from pb_new_source_annotation_layer_scope import blank_explicit_annotation_layers, blank_text_frame_strokes
    from pb_source_structural_cleanup import anonymous_drafting_path_groups, blank_anonymous_drafting_paths
    from pb_source_grouped_trace_filter import _is_protected_structural_or_opening_layer

    rows = tuple(mask_native_outline_recovery_drawings(raw, words, page.get_text('text').splitlines()))
    if len(rows)!=len(raw):
        raise ValueError('ordered_cleanup_native_path_identity_mismatch')
    counts={'historical_fixture_and_grouped_drafting':sum(bool(a.get('items')) and not b.get('items') for a,b in zip(raw,rows))}
    protected = tuple(_is_protected_structural_or_opening_layer(r.get('layer'))
                     or bool(set(layer_words(r.get('layer'))) & {'door','doors','window','windows','opening','openings','jamb','jambs','glazing','column','columns','frame','frames'})
                     for r in raw)
    # Cleanup is exclusion-only. An existing typed post remains protected,
    # but do not introduce new post/strip candidates in the cleanup stage.
    typed_posts=sum(r.get('source_typed_role')=='post' for r in rows)
    protected=tuple(p or r.get('source_typed_role')=='post' for p,r in zip(protected,rows))

    def admit(name, proposed):
        nonlocal rows
        if len(proposed)!=len(raw):
            raise ValueError('ordered_cleanup_native_path_identity_mismatch')
        kept=tuple(old if p else new for old,new,p in zip(rows,proposed,protected))
        counts[name]=sum(bool(a.get('items')) and not b.get('items') for a,b in zip(rows,kept))
        rows=kept

    vector=scope_outlined_vector_lettering(page,raw)
    admit('outlined_lettering',tuple(old if v.get('items') else v for old,v in zip(rows,vector.drawings)))
    admit('named_annotation',blank_explicit_annotation_layers(raw,rows)[0])
    admit('text_frames',blank_text_frame_strokes(raw,rows,words)[0])
    groups=anonymous_drafting_path_groups(raw,words)
    for name,ids in groups.items():
        admit(name,blank_anonymous_drafting_paths(raw,rows,{name:ids})[0])
    rows, excluded=structural_rows(rows)
    counts['typed_nonwall_layers']=sum(excluded.values())
    removed=[i for i,(a,b) in enumerate(zip(raw,rows)) if a.get('items') and not b.get('items')]
    return rows, excluded, dict(
        source_path_count=len(raw), excluded_path_count=len(removed),
        excluded_path_indices=removed, exclusions_by_stage=counts,
        source_typed_post_count=typed_posts, original_source_retained=True,
        unclassified_ink_retained=True, fixture_removal_complete=False,
        quantity_authorized=False)


def trace_approved_interior(pdf_path, receipt, *, progress=lambda message:None,
                            on_exterior_replayed=lambda:None):
    from pb_source_floor_plan_page_scope import classify_source_floor_plan_pages, FLOOR_PLAN
    from pb_source_room_label_authority import _normalized_room_line
    from pb_source_owned_doorway_chord_preview_shadow import source_owned_doorway_chord_shadow
    from pb_geometry_hash_correction import reconstruct_hash_geometry
    from pb_shared_native_vector_inventory import shared_native_drawings, shared_native_words
    from pb_source_historical_wall_recovery_review import accepts_paired_jamb_retry, accepts_dimension_gap_split, dimension_gap_requests_native_review
    payload = Path(pdf_path).read_bytes()
    digest = sha256(payload).hexdigest()
    page_index = receipt['page_index']
    with fitz.open(stream=payload,filetype='pdf') as doc:
        page=doc[page_index]
        scope=classify_source_floor_plan_pages(doc,range(len(doc)),allow_corroborated_ocr_titles=True,allow_drawn_titles=True)
        decision=next((d for d in scope.decisions if d.page_index==page_index),None)
        if not structural_plan_with_legend_only(decision):
            raise ValueError('reviewed_exterior_not_on_isolated_structural_plan')
        outer=reviewed_outer(page,receipt,digest,page_index)
        on_exterior_replayed()
        progress('approved exterior replayed')
        words=list(shared_native_words(page)); raw=list(shared_native_drawings(page))
        rows,excluded,cleanup=clean_ordered_native_rows(page,raw,words)
        progress(f'native nonstructural exclusions: {cleanup["excluded_path_count"]} paths')
        viewport=tuple(outer.buffer(.1).bounds)
        chords=source_owned_doorway_chord_shadow(rows,source_sha256=digest,page_index=page_index,viewport_pdf_pts=(viewport,))
        progress('historical native wall and opening inputs ready')
        options=dict(source_sha256=digest,page_index=page_index,viewport_pdf_pts=viewport,
            sliding_leaf_frame_closure=True,panel_lift_label_closure=True,
            source_native_cs_jamb_closure=True,source_native_internal_swing_closure=True,
            stroke_pair_wall_faces=True,wall_outline_continuity=True,
            source_words=tuple({'text':str(w[4]),'bbox_pdf_pts':tuple(w[:4]),'source_ref':f'source-word:p{page_index}:w{i}'} for i,w in enumerate(words)),
            source_owned_doorway_chords=tuple(chords['chords']),base_strip_cache=LayeredBaseStripCache())
        def scope_hook(consumer):
            def hook(view):
                # Never create a barrier from the approved exterior itself.
                inside=lambda p: outer.intersection(p).area>1e-6
                rects=tuple((i,p) for i,p in view.closure_rects if inside(p)); ids={i for i,_ in rects}
                return consumer(replace(view,strips=tuple(s for s in view.strips if inside(s.polygon)),
                    other_fills=tuple((i,p) for i,p in view.other_fills if inside(p)),closure_rects=rects,
                    closures=tuple(c for c in view.closures if c.closure_id in ids),
                    unresolved_gaps=tuple(g for g in view.unresolved_gaps if inside(g.rect()))))
            return hook
        def run(opts):
            recorder=BarrierRecorder()
            return build_layered_wall_doorway_room_rings(rows,**opts,barrier_view=scope_hook(recorder)),recorder
        def stage(result,recorder):
            return stage_for_page(page,page_index=page_index,strips=recorder.strips,rings=result.rings,
                outer_polygon=tuple(outer.exterior.coords)[:-1],words=words,source_sha256=digest,page_role=decision,companion_plans='auto',register_on_exterior_first=True)
        result,recorder=run(options)
        progress(f'initial trace: {len(recorder.strips)} strips, {len(result.rings)} regions, {result.unresolved_gap_count} gaps')
        dims=stage(result,recorder)
        progress(f'hash registration: {dims.status}, {len(dims.reference_lines)} lines')
        retries=[]
        if dimension_gap_requests_native_review(dims):
            retry_opts=dict(options,source_paired_jamb_returns=True,source_paired_jamb_viewport=viewport,source_painted_body_recovery=True)
            retry,rr=run(retry_opts)
            accepted=(accepts_paired_jamb_retry(result,retry,recorder,rr,viewport=viewport,source_words=words)
                or accepts_dimension_gap_split(result,retry,recorder,rr,viewport=viewport,source_words=words,dimension_stage=dims))
            retries.append({'accepted':accepted,'room_count':len(retry.rings),'unresolved_gaps':retry.unresolved_gap_count})
            if accepted:
                result,recorder,options=retry,rr,retry_opts
                dims=stage(result,recorder)
        from pb_geometry_shared_room_recovery import recover_historical_shared_rooms, review_hash_polygons
        shared_room_review = recover_historical_shared_rooms(page, rows, words, outer, result,
            source_sha256=digest, page_index=page_index)
        hash_polygon_review = review_hash_polygons(dims.to_dict(), result.rings)
        progress(f'historical shared room candidates: {len(shared_room_review["historical_shared_candidates"])}')
        correction=reconstruct_hash_geometry(dims.to_dict(),result,recorder,tuple(outer.exterior.coords)[:-1],
            lambda hook:build_layered_wall_doorway_room_rings(rows,**options,barrier_view=scope_hook(hook)))
        room_polys=[(r,Polygon(r.polygon_pdf_pts,r.interior_hole_rings_pdf_pts)) for r in result.rings]
        groups=defaultdict(list)
        for w in words:
            groups[w[5],w[6]].append(w)
        labels=[]
        for group in groups.values():
            label=_normalized_room_line(' '.join(str(w[4]) for w in sorted(group,key=lambda w:w[7])))
            if not label: continue
            bounds=(min(w[0] for w in group),min(w[1] for w in group),max(w[2] for w in group),max(w[3] for w in group)); p=box(*bounds)
            if not outer.covers(p.centroid): continue
            owners=[r for r,q in room_polys if q.covers(p.centroid) and outer.buffer(.01).covers(q)]
            labels.append({'label':label,'bbox_pdf_pts':bounds,'candidate_ids':[r.record_id for r in owners if r.status.value=='candidate'],
                'unresolved_ids':[r.record_id for r in owners if r.status.value!='candidate']})
        def shape(p): return {'polygon_pdf_pts':tuple(p.exterior.coords)[:-1],'interior_hole_rings_pdf_pts':[tuple(h.coords)[:-1] for h in p.interiors]}
        return {'source_sha256':digest,'page_index':page_index,'status':'CANDIDATE','approved_exterior':shape(outer),
            'scope':'owner_reviewed_source_candidate_not_automatic_authority','removed_nonstructural_paths':excluded,'source_cleanup':cleanup,
            'walls':[dict(shape(p),native_path_index=k[0]) for k,p in recorder.strips.items()],
            'fills':[dict(shape(p),native_path_index=k[0]) for k,p in recorder.fills.items()],
            'openings':[{'closure_id':c.closure_id,'kind':c.kind,'native_path_indices':c.native_path_indices,'bounds_pdf_pts':recorder.closures[c.closure_id].bounds} for c in result.closures if c.closure_id in recorder.closures],
            'rooms':[dict(shape(p),record_id=r.record_id,status=r.status.value,reason_codes=r.reason_codes,within_approved_exterior=outer.buffer(.01).covers(p)) for r,p in room_polys],
            'room_labels':labels,'unresolved_gap_count':result.unresolved_gap_count,'dimension_reference_stage':dims.to_dict(),
            'native_recovery_retries':retries,'shared_room_review':shared_room_review,
            'hash_polygon_review':hash_polygon_review,'hash_position_correction':correction,'quantity_authorized':False,'commercial_publishable':False}


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pdf');parser.add_argument('reviewed_exterior');parser.add_argument('output')
    args=parser.parse_args()
    result=trace_approved_interior(args.pdf,json.loads(Path(args.reviewed_exterior).read_text()),progress=lambda m:print(m,flush=True))
    Path(args.output).write_text(json.dumps(result,indent=2,allow_nan=False))
