import pb_live_trace_history as history


def test_history_bounded_and_immutable(monkeypatch):
    monkeypatch.setattr(history,"MAX_FRAMES",3)
    monkeypatch.setattr(history,"MAX_BYTES",12)
    frames=()
    for i in range(6):
        previous=frames
        frames=history.append_trace_frame(frames,{"overlay_png":bytes([i])*4,"fraction":i/6},str(i))
        assert len(frames)<=3
        assert sum(len(f[1]) for f in frames)<=12
        if previous: assert previous[-1][0]==str(i-1)
    assert [f[0] for f in frames]==["3","4","5"]
    assert history.append_trace_frame(frames,{"overlay_png":None},"empty")==frames
    assert history.append_trace_frame(frames,{"overlay_png":b"x"*13},"oversize")==frames


def test_preview_stages_connected_to_real_source(tmp_path):
    from tests.test_new_source_trace_preview import _floor_plan
    from pb_new_source_trace_preview import source_native_trace_preview
    events=[]
    source_native_trace_preview(_floor_plan(tmp_path),0,progress_callback=events.append)
    stages=[e["stage"] for e in events]
    assert "clean_wall_opening_evidence" in stages
    assert stages.index("outer_boundary_evidence_ready")<stages.index("clean_wall_opening_evidence")
    assert all(e["overlay_png"].startswith(b"\x89PNG") for e in events if e["stage"]=="clean_wall_opening_evidence")
