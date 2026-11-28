"""Review-only rigid registration; never infer survey control identities.
Coordinates are metric XZ in both frames. Source matching must precede fitting.
"""
from dataclasses import dataclass
import math

@dataclass(frozen=True)
class SiteControl:
    control_id: str
    site_xz: tuple[float,float]
    dwelling_xz: tuple[float,float]

def register_dwelling(controls: tuple[SiteControl,...], *, tolerance_m: float=0.03) -> dict:
    if not 3<=len(controls)<=100 or not 0<tolerance_m<=0.05:
        raise ValueError("site_registration_insufficient_controls")
    if len({c.control_id for c in controls})!=len(controls) or any(not c.control_id for c in controls):
        raise ValueError("site_registration_duplicate_control")
    for c in controls:
        for p in (c.site_xz,c.dwelling_xz):
            if len(p)!=2 or not all(math.isfinite(v) and abs(v)<=10000 for v in p):
                raise ValueError("site_registration_invalid_point")
    n=len(controls)
    sx,sz=(sum(c.site_xz[i] for c in controls)/n for i in range(2))
    dx,dz=(sum(c.dwelling_xz[i] for c in controls)/n for i in range(2))
    a=[(c.site_xz[0]-sx,c.site_xz[1]-sz) for c in controls]
    b=[(c.dwelling_xz[0]-dx,c.dwelling_xz[1]-dz) for c in controls]
    # Require a well-spread non-collinear control set in both frames.
    for pts in (a,b):
        xx=sum(x*x for x,z in pts);zz=sum(z*z for x,z in pts);xz=sum(x*z for x,z in pts)
        minor=(xx+zz-math.hypot(xx-zz,2*xz))/2
        if minor<0.04:
            raise ValueError("site_registration_degenerate_controls")
    dot=sum(x*u+z*v for (x,z),(u,v) in zip(a,b))
    cross=sum(x*v-z*u for (x,z),(u,v) in zip(a,b))
    theta=math.atan2(cross,dot)
    co,si=math.cos(theta),math.sin(theta)
    tx,tz=dx-co*sx+si*sz,dz-si*sx-co*sz
    scale=math.hypot(dot,cross)/sum(x*x+z*z for x,z in a)
    errors=[math.hypot(co*c.site_xz[0]-si*c.site_xz[1]+tx-c.dwelling_xz[0],
                       si*c.site_xz[0]+co*c.site_xz[1]+tz-c.dwelling_xz[1]) for c in controls]
    if abs(scale-1)>0.005 or max(errors)>tolerance_m:
        raise ValueError("site_registration_scale_or_alignment_conflict")
    return {"origin_xz":(tx,tz),"north_rotation_deg":math.degrees(theta),
            "maxResidualM":max(errors),"rmsResidualM":math.sqrt(sum(e*e for e in errors)/n),
            "scaleDiagnostic":scale,"controlIds":[c.control_id for c in controls],
            "status":"review_only"}
