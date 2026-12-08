"""Bounded page-local source trace history; playback never reruns recognition."""
import base64
import json

MAX_FRAMES=32
MAX_BYTES=20*1024*1024


def append_trace_frame(history, event, label):
    image=event.get("overlay_png")
    if not isinstance(image,bytes) or not image or len(image)>MAX_BYTES:
        return tuple(history)
    frame=(str(label),image,float(event.get("fraction",0)))
    frames=list(history)+[frame]
    while len(frames)>MAX_FRAMES or sum(len(f[1]) for f in frames)>MAX_BYTES:
        frames.pop(0)
    return tuple(frames)


def render_trace_history(st, history, key):
    if not history:
        return
    from streamlit.components.v1 import html
    data=json.dumps([{"label":label,"src":"data:image/png;base64,"+base64.b64encode(img).decode("ascii"),"fraction":fraction} for label,img,fraction in history]).replace("<","\\u003c")
    with st.expander("Live reconstruction playback ? pause, rewind and inspect",expanded=True):
        html('<!doctype html><html><body style="margin:0;font:14px system-ui;color:#555"><div><button id="play">Play</button> <button id="prev">Previous</button> <button id="next">Next</button> <input id="seek" type="range" min="0" value="0" aria-label="Recognition stage"> <span id="label"></span></div><img id="frame" style="width:100%;height:640px;object-fit:contain;background:white"><script>const frames='+data+";let index=0,timer=null;const el=id=>document.getElementById(id);function show(i){index=Math.max(0,Math.min(frames.length-1,i));el('seek').value=index;el('frame').src=frames[index].src;el('label').textContent=frames[index].label;}function pause(){clearInterval(timer);timer=null;el('play').textContent='Play';}el('seek').max=frames.length-1;el('seek').oninput=e=>{pause();show(+e.target.value)};el('prev').onclick=()=>{pause();show(index-1)};el('next').onclick=()=>{pause();show(index+1)};el('play').onclick=()=>{if(timer){pause();return;}if(index===frames.length-1)show(0);el('play').textContent='Pause';timer=setInterval(()=>{if(index===frames.length-1){pause();return;}show(index+1)},700)};show(0);</script></body></html>",height=690,scrolling=False)


def prune_inactive_trace_state(session, *, history_key, trace_key):
    """Keep only the active page's large UI artifacts per session."""
    for key in tuple(session.keys()):
        if not isinstance(key, str):
            continue
        if (key.startswith("live_trace_history_") and key != history_key
                or key.startswith("source_native_wall_trace_") and key != trace_key):
            del session[key]
