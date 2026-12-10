"""Self-contained interactive viewer: one HTML file, no network, no extra Python packages.

PyVista's ``export_html`` needs the ``trame`` packages (``trame``, ``trame-vtk``,
``trame-vuetify``), which are not installed and not project dependencies, so the viewer is a
small canvas (2D) renderer written here: the surfaces are decimated, embedded as JSON, depth
sorted and flat shaded; drillhole traces are coloured by Cu. Drag to rotate, wheel to zoom,
shift-drag to pan, and the checkboxes toggle layers.
"""

import json
from pathlib import Path

import numpy as np

from porphyry_geomodel.domain.interchange import InteropBundle
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.infrastructure.viz import scene

MAX_FACES_PER_SURFACE = 1500

#: Layer styles: (hex colour, opacity).
SURFACE_STYLE = {
    "stock_contact": ("#c0392b", 0.8),
    "dyke_wall_lower": ("#1f3a93", 0.6),
    "dyke_wall_upper": ("#1f3a93", 0.6),
    "host_contact": ("#8fa89a", 0.35),
    "topography": ("#9bb08f", 0.35),
    "base_lch": ("#e67e22", 0.4),
    "base_oxd": ("#f4d03f", 0.4),
    "base_sup": ("#16a085", 0.4),
}


def _thin(mesh: SurfaceMesh) -> dict[str, object]:
    stride = max(1, int(np.ceil(mesh.n_faces / MAX_FACES_PER_SURFACE)))
    faces = mesh.faces[::stride]
    colour, opacity = SURFACE_STYLE.get(mesh.name, ("#888888", 0.5))
    return {
        "name": mesh.name,
        "colour": colour,
        "opacity": opacity,
        "vertices": np.round(mesh.vertices, 1).tolist(),
        "faces": faces.tolist(),
    }


def _payload(bundle: InteropBundle, cu_max_pct: float) -> dict[str, object]:
    holes = []
    for t in bundle.traces:
        cu = scene.cu_along(bundle, t)
        holes.append(
            {
                "id": t.hole_id,
                "xyz": np.round(t.xyz, 1).tolist(),
                "cu": [None if np.isnan(v) else round(float(v), 3) for v in cu],
            }
        )
    return {
        "project": bundle.project,
        "cu_max": cu_max_pct,
        "surfaces": [_thin(s) for s in bundle.surfaces],
        "holes": holes,
    }


def write_viewer(bundle: InteropBundle, directory: Path, cu_max_pct: float = 1.0) -> Path:
    """Write ``index.html`` (all data embedded) and ``NOTES.md`` into ``directory``."""
    directory.mkdir(parents=True, exist_ok=True)
    data = json.dumps(_payload(bundle, cu_max_pct), separators=(",", ":"))
    html = _TEMPLATE.replace("__PROJECT__", bundle.project).replace("__DATA__", data)
    path = directory / "index.html"
    path.write_text(html, encoding="utf-8", newline="\n")
    (directory / "NOTES.md").write_text(_NOTES, encoding="utf-8", newline="\n")
    return path


_NOTES = """# Viewer notes

`index.html` is a single self-contained file (no CDN, no network). It was produced by
`pgm viz`. PyVista's own `Plotter.export_html` requires the optional `trame` packages
(`trame`, `trame-vtk`, `trame-vuetify`), which are not installed and are not project
dependencies, so this viewer uses a small canvas renderer instead (decimated surfaces, depth
sorted, flat shaded). Coordinates are the local mine grid (RL = elevation + 1000 m).
"""

_TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>__PROJECT__ 3D viewer (synthetic)</title>
<style>
body{margin:0;font-family:system-ui,Segoe UI,sans-serif;background:#fff;color:#222}
#bar{position:absolute;top:8px;left:8px;background:rgba(255,255,255,.9);padding:8px 10px;
border:1px solid #ccc;border-radius:6px;font-size:13px;line-height:1.5}
canvas{display:block;width:100vw;height:100vh;cursor:grab}
#note{position:absolute;bottom:8px;left:8px;font-size:12px;color:#555}
</style></head><body>
<canvas id="c"></canvas>
<div id="bar"><b>__PROJECT__</b> (synthetic data)<div id="layers"></div>
<div>Cu %: <span style="color:#440154">low</span> to <span style="color:#fde725;background:#555">high</span></div></div>
<div id="note">Drag: rotate. Shift+drag: pan. Wheel: zoom. Mine grid, RL = elevation + 1000 m.</div>
<script>
const D=__DATA__;
const cv=document.getElementById('c'),g=cv.getContext('2d');
let az=-0.6,el=0.6,zoom=1,panx=0,pany=0;
const all=[];D.surfaces.forEach(s=>s.vertices.forEach(v=>all.push(v)));
D.holes.forEach(h=>h.xyz.forEach(v=>all.push(v)));
const lo=[0,1,2].map(i=>Math.min(...all.map(v=>v[i]))),hi=[0,1,2].map(i=>Math.max(...all.map(v=>v[i])));
const ctr=lo.map((v,i)=>(v+hi[i])/2),span=Math.max(hi[0]-lo[0],hi[1]-lo[1],(hi[2]-lo[2])*1.5);
const show={};
const layers=document.getElementById('layers');
['drillholes'].concat(D.surfaces.map(s=>s.name)).forEach(n=>{
 show[n]=!(n==='topography'||n.startsWith('base_')||n==='host_contact');
 const l=document.createElement('label');l.style.display='block';
 const c=document.createElement('input');c.type='checkbox';c.checked=show[n];
 c.onchange=()=>{show[n]=c.checked;draw()};l.append(c,' '+n);layers.append(l)});
function ramp(t){t=Math.max(0,Math.min(1,t));const k=[[68,1,84],[59,82,139],[33,145,140],[94,201,98],[253,231,37]];
 const x=t*4,i=Math.min(3,Math.floor(x)),f=x-i;return k[i].map((a,j)=>Math.round(a+(k[i+1][j]-a)*f))}
function proj(v){const x=v[0]-ctr[0],y=v[1]-ctr[1],z=v[2]-ctr[2];
 const ca=Math.cos(az),sa=Math.sin(az),ce=Math.cos(el),se=Math.sin(el);
 const x1=ca*x-sa*y,y1=sa*x+ca*y;
 const sx=Math.min(cv.width,cv.height)/span*0.9*zoom;
 return [cv.width/2+panx+x1*sx,cv.height/2+pany-(z*ce+y1*se)*sx,y1*ce-z*se]}
function draw(){
 cv.width=cv.clientWidth*devicePixelRatio;cv.height=cv.clientHeight*devicePixelRatio;
 g.clearRect(0,0,cv.width,cv.height);const items=[];
 D.surfaces.forEach(s=>{if(!show[s.name])return;const P=s.vertices.map(proj);
  s.faces.forEach(f=>{const a=P[f[0]],b=P[f[1]],c=P[f[2]];
   items.push({d:(a[2]+b[2]+c[2])/3,t:'f',p:[a,b,c],col:s.colour,op:s.opacity})})});
 if(show.drillholes)D.holes.forEach(h=>{const P=h.xyz.map(proj);
  for(let i=0;i<P.length-1;i++){const c=h.cu[i];
   items.push({d:(P[i][2]+P[i+1][2])/2+1e-3*span,t:'l',p:[P[i],P[i+1]],
   col:c===null?'rgb(170,170,170)':'rgb('+ramp(c/D.cu_max).join(',')+')'})}});
 items.sort((a,b)=>b.d-a.d);
 items.forEach(it=>{g.beginPath();g.moveTo(it.p[0][0],it.p[0][1]);
  for(let i=1;i<it.p.length;i++)g.lineTo(it.p[i][0],it.p[i][1]);
  if(it.t==='f'){g.closePath();g.globalAlpha=it.op;g.fillStyle=it.col;g.fill();
   g.globalAlpha=0.15;g.strokeStyle='#000';g.lineWidth=.5;g.stroke()}
  else{g.globalAlpha=1;g.strokeStyle=it.col;g.lineWidth=2.5*devicePixelRatio;g.stroke()}});
 g.globalAlpha=1}
let drag=null;
cv.onmousedown=e=>{drag={x:e.clientX,y:e.clientY,pan:e.shiftKey}};
window.onmouseup=()=>{drag=null};
window.onmousemove=e=>{if(!drag)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
 drag.x=e.clientX;drag.y=e.clientY;
 if(drag.pan){panx+=dx*devicePixelRatio;pany+=dy*devicePixelRatio}
 else{az+=dx*0.01;el=Math.max(-1.5,Math.min(1.5,el+dy*0.01))}draw()};
cv.onwheel=e=>{e.preventDefault();zoom*=e.deltaY<0?1.1:1/1.1;draw()};
window.onresize=draw;draw();
</script></body></html>
"""
