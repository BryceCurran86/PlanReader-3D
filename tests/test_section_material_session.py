from types import SimpleNamespace as NS
import pytest
import weakref
import pb_section_material_session as module


class Source:
    def published_snapshot_for_revision(self, rev):
        return NS(snapshot=NS(snapshot_id="snapshot:"+rev))


def test_reuse_is_bounded_and_snapshot_exact(monkeypatch):
    created=[]
    class Producer:
        @classmethod
        def from_source_visibility_producer(cls, source):
            producer=cls()
            producer.source=source
            return producer
        def publish(self, revision):
            created.append(revision)
    monkeypatch.setattr(module,"SourceMaterialSemanticProducer",Producer)
    session=module.SectionMaterialSession()
    a,b=Source(),Source()
    first=session.producer_for(a,"r","snapshot:r")
    assert session.producer_for(a,"r","snapshot:r") is first
    assert created==["r"]
    with pytest.raises(ValueError,match="snapshot mismatch"):
        session.producer_for(a,"r","foreign")
    other=session.producer_for(b,"r","snapshot:r")
    assert other is not first
    ref=weakref.ref(other)
    del other
    session.clear()
    assert ref() is None
    assert session.producer_for(a,"next","snapshot:next") is not first
    assert created==["r","r","next"]


def test_default_claim_retention_is_off():
    import inspect
    from pb_live_physical_net_wall_integration import collect_live_physical_net_wall_claim, _collect_live_physical_net_wall_claim
    for function in (collect_live_physical_net_wall_claim,_collect_live_physical_net_wall_claim):
        assert inspect.signature(function).parameters["retain_section_runtime"].default is False


def test_release_preserves_other_claim_fields():
    from dataclasses import fields
    from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim, release_live_section_runtime
    # Construct only the field values needed to exercise dataclass replacement,
    # without minting physical or commercial evidence.
    kwargs={f.name:None for f in fields(LivePhysicalNetWallClaim) if f.init}
    marker=object()
    kwargs.update(section_source_runtime=marker,section_geometry_source_runtime=marker,
                  section_metric_runtime=(marker,),room_area_quantity_evidence=("unchanged",))
    claim=LivePhysicalNetWallClaim(**kwargs)
    result=release_live_section_runtime(claim)
    assert result is not claim
    assert result.section_source_runtime is result.section_geometry_source_runtime is None
    assert result.section_metric_runtime==()
    assert result.room_area_quantity_evidence is claim.room_area_quantity_evidence
    assert release_live_section_runtime(result) is result


def test_session_releases_material_on_exception_and_invalid_snapshot(monkeypatch):
    class Producer:
        @classmethod
        def from_source_visibility_producer(cls, source):
            return cls()
        def publish(self, revision):
            pass
    monkeypatch.setattr(module, "SourceMaterialSemanticProducer", Producer)
    source = Source()
    session = module.SectionMaterialSession()
    with pytest.raises(RuntimeError, match="projection failed"):
        with session:
            ref = weakref.ref(session.producer_for(source, "r", "snapshot:r"))
            assert ref() is not None
            raise RuntimeError("projection failed")
    assert ref() is None
    ref = weakref.ref(session.producer_for(source, "r", "snapshot:r"))
    with pytest.raises(ValueError, match="snapshot mismatch"):
        session.producer_for(source, "r", "foreign")
    assert ref() is None


def test_projection_clears_session_on_unexpected_export_failure(monkeypatch):
    import pb_live_section_customer_output as output
    sessions = []
    class Session(module.SectionMaterialSession):
        def __init__(self):
            super().__init__()
            sessions.append(self)
    class Producer:
        @classmethod
        def from_source_visibility_producer(cls, source):
            return cls()
        def publish(self, revision):
            pass
    monkeypatch.setattr(module, "SectionMaterialSession", Session)
    monkeypatch.setattr(module, "SourceMaterialSemanticProducer", Producer)
    def fail(*, source, material_session, **kwargs):
        material_session.producer_for(source, "r", "snapshot:r")
        raise RuntimeError("unexpected projection failure")
    monkeypatch.setattr(output, "seal_live_floor_sections", fail)
    claim = NS(canonical_floors=(NS(canonical_floor_id="floor"),), canonical_ceilings=())
    with pytest.raises(RuntimeError, match="unexpected projection failure"):
        output.project_live_section_customer_output(claim=claim, workspace_id=1,
                                                    project_id="p", source=Source())
    assert len(sessions) == 1
    assert sessions[0]._source is sessions[0]._producer is None


def test_rcp_material_producer_cache_is_page_and_mode_scoped(monkeypatch):
    class ScopedSource(Source):
        def published_snapshot_for_revision(self, rev):
            return NS(snapshot=NS(snapshot_id="snapshot:"+rev),
                      coverage=NS(decoded_pages=("1", "2")))

    class Producer:
        @classmethod
        def from_source_visibility_producer(cls, source):
            return cls()

        @classmethod
        def for_source_connected_original_rcp_plan_shadow(cls, source, *, page_ids):
            result = cls()
            result.page_ids = page_ids
            return result

        @classmethod
        def for_physical_plan_view_shadow(cls, source, *, page_ids):
            result = cls()
            result.floor_pages = page_ids
            return result

        def publish(self, revision):
            pass

    monkeypatch.setattr(module, "SourceMaterialSemanticProducer", Producer)
    source = ScopedSource()
    with module.SectionMaterialSession() as session:
        ordinary = session.producer_for(source, "r", "snapshot:r")
        first = session.producer_for(source, "r", "snapshot:r", rcp_page_id="1")
        assert first is not ordinary and first.page_ids == ("1",)
        assert session.producer_for(source, "r", "snapshot:r", rcp_page_id="1") is first
        second = session.producer_for(source, "r", "snapshot:r", rcp_page_id="2")
        assert second is not first and second.page_ids == ("2",)
        assert session.producer_for(source, "r", "snapshot:r") is not second
        floor = session.producer_for(source, "r", "snapshot:r", floor_page_id="2")
        assert floor.floor_pages == ("2",) and floor is not second
        assert session.producer_for(source, "r", "snapshot:r", floor_page_id="2") is floor
        with pytest.raises(ValueError, match="one original section plane"):
            session.producer_for(source, "r", "snapshot:r", floor_page_id="2", rcp_page_id="2")
        with pytest.raises(ValueError, match="floor section page scope mismatch"):
            session.producer_for(source, "r", "snapshot:r", floor_page_id="3")
        for invalid in ("0", "01", "3", 1):
            with pytest.raises(ValueError, match="RCP section page scope mismatch"):
                session.producer_for(source, "r", "snapshot:r", rcp_page_id=invalid)
            assert session._producer is None


def test_parent_wall_recovery_reuses_original_claim_identity_and_clears_on_exit():
    calls = []
    a, b = object(), object()
    def recover(claim):
        calls.append(claim)
        return object()
    with module.SectionMaterialSession() as session:
        first = session.prepare_parent_walls(a, recover)
        assert session.prepare_parent_walls(a, recover) is first
        assert session.prepare_parent_walls(first, recover) is first
        second = session.prepare_parent_walls(b, recover)
        assert second is not first
        assert session.prepare_parent_walls(b, recover) is second
        assert calls == [a, b]
    assert session._prepared_input_claim is session._prepared_claim is None
