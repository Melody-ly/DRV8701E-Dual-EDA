"""Nominal top-view clearance calculations for DRV8701E R5."""
from pathlib import Path
from math import hypot
from itertools import combinations
import json

EPS=1e-6

def read(p):return json.loads(Path(p).read_bytes())
def package_box(p):
    if p[0]=='R':
        _,x,y,w,h,r,*_=p
        if r:raise ValueError('Unexpected angled rectangle')
        box=(x+w/2,y-h/2,w/2,h/2,0)
    elif p[0]=='CIRCLE':
        box=(p[1],p[2],0,0,p[3])
    elif 'ARC' in p:
        if len(p)<7 or p[3]!=-180:raise ValueError('Unexpected footprint arc')
        box=((p[0]+p[4])/2,p[1],0,0,abs(p[4]-p[0])/2)
    else:
        xy=[v for v in p if v!='L']
        xs,ys=xy[::2],xy[1::2]
        box=((min(xs)+max(xs))/2,(min(ys)+max(ys))/2,(max(xs)-min(xs))/2,(max(ys)-min(ys))/2,0)
    return tuple(v*.0254 for v in box)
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
    if isinstance(obj,float):return round(obj,4) or 0.0
    if isinstance(obj,dict):return {k:trim(v) for k,v in obj.items()}
    if isinstance(obj,(list,tuple)):return [trim(v) for v in obj]
    return obj

def review(layout,now,*,hole_head=7,corner=3,plan=None,embedded=None,terminals=()):
    W,H=layout['width'],layout['height']
    if not (min(W,H)>corner*2>=0 and hole_head>0):raise ValueError('Invalid dimensions')
    loc=layout['pos']
    if set(now)!=set(loc):raise ValueError('Pad reference mismatch')
    body={};pads={}
    for ref,(x,y,r) in loc.items():
        u,v,w,h,rad=embedded[ref]
        u,v=rotate(u,v,r)
        if turn(r)%2:w,h=h,w
        body[ref]=x+u,y+v,w,h,rad
        pads[ref]=[]
        for no,net,X,Y,l,theta,(shape,fw,fh,*_) in now[ref]:
            if turn(theta)%2:fw,fh=fh,fw
            a,b=fw*.0127,fh*.0127
            rad=min(a,b) if shape=='OVAL' or (shape=='ELLIPSE' and abs(a-b)<EPS) else 0
            label = str(no) or ('_fix_left' if X<x else '_fix_right')
            pads[ref].append((label,(X,Y,a-rad,b-rad,rad)))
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
    for i,(X,Y,*other) in enumerate(layout['mounts']):
        co=X,Y,0,0,hole_head/2
        a=dict(x=X,y=Y,head_diameter=hole_head,head_to_nearest=min((gap(co,b),n) for n,b in allp),head_to_edge=edge(co,W,H,corner))
        if plan:
            a['head_to_surface_fill']=min(((gap(co,((x+u)/2,(y+v)/2,abs(u-x)/2,abs(v-y)/2,0)),net,l) for net,l,x,y,u,v in plan['fills'] if l in [1,2]),default=None)
            a['head_to_via']=min(((gap(co,(x,y,0,0,D/2)),net) for net,x,y,d,D in plan['vias']),default=None)
            a['head_to_surface_track']=min((route_gap(co,s) for s in plan['power'] if s[1] in [1,2]),default=None)
        heads.append(a)
    lanes=[]
    for k in terminals:
        x,y,w,h,r=body[k]
        if (y>H/2 and y+h>=H) or (y<H/2 and y-h<=0):
            lanes.append(dict(connector=k,face_at_or_beyond_edge=True,obstacles=[]))
            continue
        ymin,ymax=(y+h,H) if y>H/2 else (0,y-h)
        area=(x,(ymin+ymax)/2,w,(ymax-ymin)/2,0)
        obstacles=[ref for ref,b in allp if ref.split(' ')[0]!=k and gap(area,b)<=0]
        for i,(u,v,*_) in enumerate(layout['mounts']):
            if gap(area,(u,v,0,0,hole_head/2))<=0:obstacles.append('Mount'+str(i+1))
        lanes.append(dict(connector=k,obstacles=obstacles))
    return trim(dict(scope='Nominal top view. Layer 48 body outlines, terminal bodies based on supplier drawings. No wire bends, solder, component tolerances, enclosure or thermal model.',
                     units='mm',board=[W,H],corner_radius=corner,components=len(loc),pads=sum(map(len,pads.values())),
                     nonterminal_body_to_edge=min((edge(a,W,H,corner),n) for n,a in body.items() if n not in terminals),
                     terminal_body_to_edge=min(((edge(body[n],W,H,corner),n) for n in terminals),default=None),
                     pad_to_edge=min((edge(a,W,H,corner),n) for n,a in allp if ' pad' in n),wire_access=lanes,
                     minimum_body_gap=bodies[0],minimum_envelope_gap=distances[0],intersections=[q for q in distances if q[0]<=EPS],mounts=heads,
                     conservative_package_box_gap=conservative[0],package_box_contacts=[q for q in conservative if q[0]<=EPS],
                     detail={n:dict(body_wh=[2*(body[n][i]+body[n][4]) for i in (2,3)] if n in body else None,nearest_any=min(shortest(n,m) for m in loc if m!=n),edge=min(edge(a,W,H,corner) for _,a in items[n])) for n in sorted(loc) if n[0] in ('J','D') or n in ('C11','C12','C31','C32')}))
