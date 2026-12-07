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
