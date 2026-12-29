"""Nominal top-view clearance check for R3. Python 3.10+, standard library.

Use --wire-od-mm only for predictions involving replacement through-wire lands.
The check uses R1 layer 48 outlines, actual (or rigidly translated) nominal
pad envelopes, specified cable OD envelopes at wire points and round fastener
heads. No enclosure, lug, bending, solder, tolerance or thermal model.
"""
from pathlib import Path
from math import hypot
from itertools import combinations
from collections import defaultdict
import json,argparse

HERE=Path(__file__).resolve().parent
R3=HERE.parent
R1=R3.parent/'dual'
if not (R1/'eda/layout.json').is_file():
    R1=next((q for q in R3.parents if (q/'hardware/DRV8701E-Dual-R1').is_dir()),R1)
TERMINALS={'J2','J3','J4','J5','J12','J13','J14','J15'}
EPS=1e-6

def read(p):return json.loads(Path(p).read_bytes())
def package_box(p):
    if p[0]=='CIRCLE':
        box=(p[1],p[2],0,0,p[3])
    elif 'ARC' in p:
        if len(p)<7 or p[3]!=-180:raise ValueError('Unexpected footprint arc')
        box=((p[0]+p[4])/2,p[1],0,0,abs(p[4]-p[0])/2)
    else:
        xy=[v for v in p if v!='L']
        xs,ys=xy[::2],xy[1::2]
        box=((min(xs)+max(xs))/2,(min(ys)+max(ys))/2,(max(xs)-min(xs))/2,(max(ys)-min(ys))/2,0)
    return tuple(v*.0254 for v in box)
def outline(src):
    mapping=defaultdict(dict);shapes={};doc=None
    for line in (src/'hardware/DRV8701E-Dual-R1/pcb/PCB1.epcb2').read_bytes().splitlines():
        if not line:continue
        h,b=line.split(b'||',1)
        if len(b)<=1:continue
        t=json.loads(h)['type'];b=json.loads(b.removesuffix(b'|'))
        if t=='DOCHEAD':doc=b['docType'];uid=b['uuid']
        if doc=='FOOTPRINT' and t in ('POLY','FILL') and b['layerId']==48:
            p=b['path'] if t=='POLY' else b['path'][0]
            shapes[uid]=package_box(p)
        if doc=='PCB' and t=='ATTR' and b['key'] in ('Designator','Footprint'):
            mapping[b['parentId']][b['key']]=b['value']
    return {m['Designator']:shapes[m['Footprint']] for m in mapping.values() if 'Footprint' in m}

# Shape = center x/y, half widths, offset radius. This covers rectangles,
# circles and pill-shaped pads. The gap is signed for overlaps.
def gap(a,b):
    x,y,w,h,r=a;X,Y,W,H,R=b
    u,v=abs(x-X)-w-W,abs(y-Y)-h-H
    return hypot(max(u,0),max(v,0))+min(max(u,v),0)-r-R

def edge(a,W,H,rc):
    x,y,w,h,r=a
    u,v=abs(x-W/2)+w-W/2+rc,abs(y-H/2)+h-H/2+rc
    return rc-r-hypot(max(u,0),max(v,0))-min(max(u,v),0)

def route_gap(c,line):
    X,Y,_,_,radius=c
    net,layer,x,y,u,v,width=line
    a,b=u-x,v-y
    t=min(1,max(0,((X-x)*a+(Y-y)*b)/(a*a+b*b))) if a or b else 0
    return (hypot(x+t*a-X,y+t*b-Y)-radius-width/2,net,layer)

def turn(deg):
    i=round(deg/90)
    if abs(deg-i*90)>.001:raise ValueError('Only right-angle placements supported')
    return i%4

def rotate(x,y,deg):return ((x,y),(-y,x),(-x,-y),(y,-x))[turn(deg)]

def trim(obj):
    if isinstance(obj,float):return round(obj,4)
    if isinstance(obj,dict):return {k:trim(v) for k,v in obj.items()}
    if isinstance(obj,(list,tuple)):return [trim(v) for v in obj]
    return obj

def review(layout,now=None,*,baseline=R1,hole_head=7,wire_od=0,land_d=0,corner=3,plan=None,signal=None,bus_od=0,bus_land=0,embedded=None):
    W,H=layout['width'],layout['height']
    if not (min(W,H)>corner*2>=0 and hole_head>0 and min(wire_od,land_d,bus_od,bus_land)>=0):raise ValueError('Invalid dimensions')
    loc=layout['pos']
    if embedded is None:
        old=read(baseline/'eda/layout.json')['pos']
        orig=read(baseline/'eda/pads.json')['out']
        outlines=outline(baseline)
    else:
        if now is None:raise ValueError('A PCB must supply its pad geometry')
        old,orig,outlines=loc,now,embedded
    if not set(loc)<=set(old) or set(old)-set(loc) not in [set(),{'J12','J13'}]:raise ValueError('R1-compatible reference set required')
    if now is not None and (set(now)!=set(loc) or land_d or bus_land):raise ValueError('Pad reference mismatch or conflicting proxy')
    body={};pads={};wire_refs=[]
    for ref,(x,y,r) in loc.items():
        x0,y0,r0=old[ref]
        rows=orig[ref] if now is None else now[ref]
        land=(bus_land or land_d) if ref in ('J2','J3') else land_d
        od=(bus_od or wire_od) if ref in ('J2','J3') else wire_od
        wire=ref in TERMINALS and (land>0 or len(rows)==1)
        if wire:
            wire_refs.append(ref)
            if od>0:body[ref]=x,y,0,0,od/2
        else:
            u,v,w,h,rad=outlines[ref]
            u,v=rotate(u,v,r)
            if turn(r)%2:w,h=h,w
            body[ref]=x+u,y+v,w,h,rad
        pads[ref]=[]
        if wire and land:
            pads[ref]=[('1',(x,y,0,0,land/2))]
            continue
        if now is not None:x0,y0,r0=x,y,r
        for no,net,X,Y,l,theta,(shape,fw,fh,*_) in rows:
            u,v=rotate(X-x0,Y-y0,r-r0)
            if turn(theta+r-r0)%2:fw,fh=fh,fw
            a,b=fw*.0127,fh*.0127
            # Round pads use exact OD. Rectangular or slotted pads use bounding
            # rectangles, including the unknown plated-slot mask expansion.
            rad=a if shape in ('ELLIPSE','OVAL') and abs(a-b)<EPS else 0
            pads[ref].append((str(no),(x+u,y+v,a-rad,b-rad,rad)))
        if not pads[ref]:raise ValueError('Missing pads for '+ref)
    items={k:[(k+' pad'+no,a) for no,a in ps]+([(k+' body',body[k])] if k in body else []) for k,ps in pads.items()}
    allp=[a for ar in items.values() for a in ar]
    def shortest(k,m):return min((gap(a,b),ra,rb) for ra,a in items[k] for rb,b in items[m])
    distances=sorted(shortest(k,m) for k,m in combinations(loc,2))
    bodies=sorted((gap(body[k],body[m]),k,m) for k,m in combinations(body,2))
    def box(shapes):
        x0=min(x-w-r for _,(x,y,w,h,r) in shapes)
        x1=max(x+w+r for _,(x,y,w,h,r) in shapes)
        y0=min(y-h-r for _,(x,y,w,h,r) in shapes)
        y1=max(y+h+r for _,(x,y,w,h,r) in shapes)
        return ((x0+x1)/2,(y0+y1)/2,(x1-x0)/2,(y1-y0)/2,0)
    boxes={k:box(shapes) for k,shapes in items.items()}
    conservative=sorted((gap(boxes[k],boxes[m]),k,m) for k,m in combinations(boxes,2))
    heads=[]
    sig=signal or {'signals':[],'svias':[]}
    for i,(X,Y,*other) in enumerate(layout['mounts']):
        co=X,Y,0,0,hole_head/2
        a=dict(x=X,y=Y,head_diameter=hole_head,head_to_nearest=min((gap(co,b),n) for n,b in allp),head_to_edge=edge(co,W,H,corner))
        if plan:
            a['head_to_surface_fill']=min(((gap(co,((x+u)/2,(y+v)/2,abs(u-x)/2,abs(v-y)/2,0)),net,l) for net,l,x,y,u,v in plan['fills'] if l in [1,2]),default=None)
            a['head_to_via']=min(((gap(co,(x,y,0,0,D/2)),net) for net,x,y,d,D in plan['vias']+sig['svias']),default=None)
            a['head_to_surface_track']=min((route_gap(co,s) for s in plan['power']+sig['signals'] if s[1] in [1,2]),default=None)
        heads.append(a)
    if plan:
        nearest_via={k:min(((gap(pads[k][0][1],(x,y,0,0,D/2)),net,x,y) for net,x,y,d,D in plan['vias']+sig['svias']),default=None) for k in wire_refs}
    else:nearest_via={}
    return trim(dict(scope='Nominal 2D fit only. Layer 48 package outlines. Round pad OD or conservative rectangular pad bounds. No solder, lead bends, mask expansion, connector hardware, assembly tolerances, routing outside supplied surface data, dynamic pours or thermal model.',
                     units='mm',board=[W,H],corner_radius_assumed=corner,components=len(loc),pads=sum(map(len,pads.values())),
                     pad_source='native readback' if now is not None else 'R1 rigid transform and any explicitly specified terminal proxy',wire_terminals=wire_refs,wire_OD_assumed=wire_od or None,proxy_land_OD=land_d or None,bus_wire_OD_assumed=(bus_od or wire_od) or None,proxy_bus_land_OD=(bus_land or land_d) or None,
                     body_to_edge=min((edge(a,W,H,corner),n) for n,a in body.items()),pad_to_edge=min((edge(a,W,H,corner),n) for n,a in allp if ' pad' in n),wire_pad_to_nearest_via=nearest_via,
                     minimum_body_gap=bodies[0],minimum_envelope_gap=distances[0],intersections=[q for q in distances if q[0]<=EPS],mounts=heads,route_sources={'power':bool(plan),'signal':bool(plan and signal)},
                     conservative_package_box_gap=conservative[0],package_box_contacts=[q for q in conservative if q[0]<=EPS],
                     detail={n:dict(body_wh=[2*(body[n][i]+body[n][4]) for i in (2,3)] if n in body else None,nearest_any=min(shortest(n,m) for m in loc if m!=n),edge=min(edge(a,W,H,corner) for _,a in items[n])) for n in sorted(loc) if n[0] in ('J','D') or n in ('C11','C12','C31','C32')}))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--layout',type=Path,default=R3/'eda/layout.json')
    parser.add_argument('--pads',type=Path)
    parser.add_argument('--power',type=Path)
    parser.add_argument('--signals',type=Path)
    parser.add_argument('--baseline',type=Path,default=R1)
    parser.add_argument('--head-diameter',type=float,default=7)
    parser.add_argument('--corner-radius',type=float,default=3)
    parser.add_argument('--wire-od-mm',type=float,default=0)
    parser.add_argument('--land-diameter',type=float,default=0)
    parser.add_argument('--bus-land',type=float,default=0)
    parser.add_argument('--bus-od',type=float,default=0)
    args=parser.parse_args()
    layout=read(args.layout)
    now,plan,sig=[read(path) if path else None for path in (args.pads,args.power,args.signals)]
    if now is not None and now.get('mismatch'):raise ValueError('Native pad mismatch')
    if sig and not plan:raise ValueError('--signals requires --power')
    res=review(layout,now['out'] if now else None,baseline=args.baseline,hole_head=args.head_diameter,wire_od=args.wire_od_mm,land_d=args.land_diameter,corner=args.corner_radius,plan=plan,signal=sig,bus_od=args.bus_od,bus_land=args.bus_land)
    print(json.dumps(res,indent=2,ensure_ascii=False))
    return int(bool(res['intersections'] or min(res['body_to_edge'][0],res['pad_to_edge'][0])<0 or any(m['head_to_edge']<0 or m['head_to_nearest'][0]<=0 for m in res['mounts'])))
if __name__=='__main__':raise SystemExit(main())
