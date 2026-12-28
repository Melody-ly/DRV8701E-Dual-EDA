"""Independent geometric check for router.cpp text input and output (Python 3.9+).
Checks generated copper against rectangular obstacles and other generated copper.
Input pads and nodes form graph terminals. Pre-existing input conflicts are listed
as warnings because shape approximations may already overlap in the source file.
"""
from dataclasses import dataclass
import argparse, math, sys
from pathlib import Path

EPS = 0.000002
@dataclass
class Element:
    kind: str
    net: str
    layer: int
    a: tuple
    b: tuple
    radius: float
    label: str

    @property
    def box(self):
        x, y = self.a
        xx, yy = self.b
        r = self.radius
        return min(x, xx)-r, min(y, yy)-r, max(x, xx)+r, max(y, yy)+r

    @property
    def rect(self):
        return self.kind in ('block', 'pad')

    @property
    def fresh(self):
        return self.kind in ('line', 'via')


def point_dist(p, a, b):
    vx, vy = b[0]-a[0], b[1]-a[1]
    dx, dy = p[0]-a[0], p[1]-a[1]
    if vx == vy == 0:
        return math.hypot(dx, dy)
    t = max(0., min(1., (vx*dx + vy*dy)/(vx*vx + vy*vy)))
    return math.hypot(dx-t*vx, dy-t*vy)


def seg_dist(a, b, c, d):
    ux, uy, vx, vy = b[0]-a[0], b[1]-a[1], d[0]-c[0], d[1]-c[1]
    dx, dy = c[0]-a[0], c[1]-a[1]
    det = ux*vy - uy*vx
    if abs(det) > 1e-12:
        t = (dx*vy-dy*vx)/det
        s = (dx*uy-dy*ux)/det
        if 0 <= t <= 1 and 0 <= s <= 1:
            return 0.
    return min(point_dist(a,c,d), point_dist(b,c,d), point_dist(c,a,b), point_dist(d,a,b))


def geometry_dist(p, q):
    if p.rect and q.rect:
        x0,y0,x1,y1 = p.box
        u0,v0,u1,v1 = q.box
        return math.hypot(max(0,x0-u1,u0-x1), max(0,y0-v1,v0-y1))
    if not p.rect and not q.rect:
        return seg_dist(p.a,p.b,q.a,q.b) - p.radius - q.radius
    if not p.rect:
        p, q = q, p
    x0,y0,x1,y1 = p.box
    if any(x0 <= x <= x1 and y0 <= y <= y1 for x,y in (q.a,q.b)):
        return -q.radius
    corners = [(x0,y0),(x1,y0),(x1,y1),(x0,y1),(x0,y0)]
    return min(seg_dist(q.a,q.b,a,b) for a,b in zip(corners,corners[1:]))-q.radius


def check(data, output, clearance=.16, edge=None):
    if edge is None:
        edge = clearance
    errors, warnings, links, shapes = [], [], {}, []
    w = h = None
    for label, rows in [('in', data), ('out', output)]:
        for n,s in enumerate(rows.lstrip('\ufeff').splitlines(),1):
            f = s.split()
            if not f or f[0].startswith('#'):
                continue
            if f[0] == 'board':
                w,h = map(float,f[1:3])
                continue
            if f[0] == 'link':
                links[f[1]] = float(f[2])
                continue
            if f[0] == 'fail':
                errors.append(s)
                continue
            k, net = f[:2]
            if k == 'via':
                x,y,drill,diam = map(float,f[2:6])
                l,a,b,r = 0,(x,y),(x,y),diam/2
                if drill <= 0 or diam <= drill:
                    errors.append('invalid drill or diameter '+s)
            else:
                l = int(f[2])
                a = tuple(map(float,f[3:5]))
                b = a if k == 'node' else tuple(map(float,f[5:7]))
                r = float(f[7])/2 if k=='line' else 0.
            sh = Element(k,net,l,a,b,r,f'{label}:{n} {k} {net}')
            if label=='out' and (not sh.fresh or net not in links):
                errors.append('unexpected command '+s)
            if k=='line' and abs(links.get(net,0) - 2*r) > EPS:
                errors.append('wrong trace width '+s)
            shapes.append(sh)
    parent = list(range(len(shapes)))
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    boxes = [p.box for p in shapes]
    active = []
    for i in sorted(range(len(shapes)), key=lambda j:boxes[j][0]):
        p = shapes[i]
        x0,y0,x1,y1 = boxes[i]
        if p.fresh and min(x0,y0,w-x1,h-y1) < edge-EPS:
            errors.append('board edge '+p.label)
        active = [j for j in active if boxes[j][2]+clearance+EPS >= x0]
        for j in active:
            q = shapes[j]
            if p.layer and q.layer and p.layer != q.layer:
                continue
            if y0 > boxes[j][3]+clearance+EPS or boxes[j][1] > y1+clearance+EPS:
                continue
            if p.net == q.net:
                if 'block' in (p.kind,q.kind):
                    continue
                d = geometry_dist(p,q)
                if d <= EPS:
                    parent[root(i)] = root(j)
                if {p.kind,q.kind} == {'via','pad'} and d < -EPS:
                    errors.append('via in pad '+p.label+' / '+q.label)
                if p.kind==q.kind=='via' and d<clearance-EPS:
                    errors.append('via collision '+p.label+' / '+q.label)
            elif 'node' not in (p.kind,q.kind):
                d = geometry_dist(p,q)
                if d < clearance-EPS:
                    msg = f'clearance {d:.6f} mm {p.label} / {q.label}'
                    if p.fresh or q.fresh:
                        errors.append(msg)
                    elif 'block' not in (p.kind,q.kind):
                        warnings.append(msg)
        active.append(i)
    groups = {net:set() for net in links}
    for i,p in enumerate(shapes):
        if p.net in links and p.kind != 'block':
            groups[p.net].add(root(i))
    for net,parts in groups.items():
        if len(parts) != 1:
            errors.append(f'connectivity {net}: {len(parts)} separate components')
    return errors,warnings


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('input')
    ap.add_argument('output')
    ap.add_argument('--clearance',type=float,default=.16)
    ap.add_argument('--edge',type=float)
    args=ap.parse_args()
    errors,warnings=check(Path(args.input).read_text(encoding='utf-8-sig'),Path(args.output).read_text(encoding='utf-8-sig'),args.clearance,args.edge)
    for w in warnings:
        print('WARN',w)
    for e in errors:
        print('ERROR',e)
    print(f'{len(errors)} errors, {len(warnings)} source warnings')
    return int(bool(errors))
if __name__=='__main__':
    sys.exit(main())
