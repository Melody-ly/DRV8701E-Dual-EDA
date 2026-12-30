"""Cross-check the mask flashes in the board-specific Gerber ZIP against .epcb2.

This parser deliberately rejects any plot style not used in the supplied files.
The output describes design data, not the physical manufacturing result.
"""
from argparse import ArgumentParser
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile
import re
import json
from collections import Counter
from math import hypot
from clearance import gap, trim
from native import extract


def apertures(plot):
    if '%FSLAX45Y45*%' not in plot or '%MOMM*%' not in plot:
        raise ValueError('Unexpected units or format')
    shapes = {}
    use = None
    for text in plot.splitlines():
        if not text or text.startswith(('G04 ', '%FS', '%MO', '%AMRoundRect*')) or text in ('G75*', 'M02*'):
            continue
        match = re.fullmatch(r'%ADD(\d+)(C|O|RoundRect),([.0-9X-]+)\*%', text)
        if match:
            ident, kind, args = match.groups()
            size = [float(a) for a in args.split('X')]
            if kind == 'C':
                w, h, r = 0, 0, size[0]/2
            elif kind == 'O':
                r=min(size)/2
                w, h = size[0]/2-r, size[1]/2-r
            else:
                d, x, y, u, v = size
                if abs(abs(x)-abs(u))>1e-6 or abs(abs(y)-abs(v))>1e-6:
                    raise ValueError('Unexpected round rectangle')
                w, h, r = abs(x), abs(y), d/2
            shapes[ident] = w,h,r
        elif match := re.fullmatch(r'G54D(\d+)\*', text):
            use=shapes[match.group(1)]
        elif match := re.fullmatch(r'G01X(-?\d+)Y(-?\d+)D03\*', text):
            yield (int(match.group(1))/1e5, int(match.group(2))/1e5, *use)
        else:
            raise ValueError('Unexpected mask plot command: '+text[:80])


def compare(plot, layout, pads, plan, top, terminals):
    expected=[(f'{k}.{num}', net, x, y) for k, rows in pads.items()
              for num,net,x,y,layer,_,_ in rows if layer==12 or (top and layer==1)]
    expected.extend((f'Mount{i+1}', 'Mount', x, y) for i, (x,y,_) in enumerate(layout['mounts']))
    openings=[]
    high=0
    for shape in apertures(plot):
        x,y=shape[:2]
        d, p = min((hypot(x-u,y-v),i) for i,(_,_,u,v) in enumerate(expected))
        ref,net,u,v = expected.pop(p)
        if d>.005:
            raise ValueError(f'Unexpected flash at {x},{y} nearest {ref} {d:.4f} mm off')
        openings.append((ref,net,shape))
        high=max(high,d)
    if expected:
        raise ValueError(f'Missing openings for {expected[:4]}')
    web=min((gap(a,b),k,m) for (k,n,a),(m,h,b) in combinations(openings,2) if n!=h)
    closest={}
    via_min=(1e6,)
    drill_min=(1e6,)
    lead_od={}
    for ref,net,shape in openings:
        terminal=ref.split('.')[0]
        if terminal in terminals:
            lead_od.setdefault(terminal,[]).append([2*(shape[2]+shape[4]),2*(shape[3]+shape[4])])
        for name,x,y,d,D in plan['vias']:
            distance=gap(shape,(x,y,0,0,0))
            via_min=min(via_min,(distance-D/2,ref,name,x,y))
            drill_min=min(drill_min,(distance-d/2,ref,name,x,y))
            if terminal in terminals:
                closest[terminal]=min(closest.get(terminal,1e6),distance-d/2)
    return trim(dict(mask_opening_count=len(openings),maximum_center_delta_mm=high,
                     different_net_mask_web=web, opening_to_via_copper=via_min,
                     opening_to_via_drill=drill_min, terminal_mask_opening_wh=lead_od,
                     terminal_opening_to_via_drill=closest))


def verify_drills(z,name,expected):
    """Match all round holes by centre and diameter, including multiplicities."""
    (path,)=[f for f in z.namelist() if f.split('/')[-1]==name]
    plot = z.read(path).decode('utf-8-sig')
    if 'METRIC,LZ,0000.00000' not in plot or 'G90' not in plot:
        raise ValueError('Unexpected drill coordinates')
    tools={}
    holes=[]
    for line in plot.splitlines():
        if not line or line.startswith(';') or line in ('M48','METRIC,LZ,0000.00000','%','G05','G90','M30'):
            continue
        if m:=re.fullmatch(r'T(\d+)C([\d.]+)',line):
            tools[m[1]]=float(m[2])
        elif m:=re.fullmatch(r'T(\d+)',line):
            diameter=tools[m[1]]
        elif m:=re.fullmatch(r'X(-?[\d.]+)Y(-?[\d.]+)',line):
            holes.append((float(m[1]),float(m[2]),diameter))
        else:
            raise ValueError('Unsupported drill record '+line)
    remaining=list(expected)
    high=0
    if len(holes)!=len(remaining):
        raise ValueError('Drill count mismatch for '+name)
    for x,y,d in holes:
        distance,index=min((max(hypot(x-u,y-v),abs(d-D)),i) for i,(u,v,D) in enumerate(remaining))
        if distance>.0001:
            raise ValueError(f'Drill mismatch in {name} at {x},{y} diameter {d}')
        remaining.pop(index)
        high=max(high,distance)
    return dict(count=len(holes),diameter_counts_mm=Counter(d for _,_,d in holes),
                maximum_position_or_diameter_delta_mm=round(high,7))


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('board',type=Path)
    parser.add_argument('zip',type=Path)
    args=parser.parse_args()
    layout,_,_,pads,plan,terminals=extract(args.board)
    if not plan['vias']:
        raise ValueError('PCB file lacks via data')
    out=dict(units='mm',vias=len(plan['vias']),scope='Design level only. Checks matching mask flashes and computes nominal distances. Fabrication adjustments, tolerances and tenting quality are not modelled.')
    with ZipFile(args.zip) as z:
        via_drills=[(x,y,d) for net,x,y,d,D in plan['vias']]
        out['drills']={
            'plated_including_vias':verify_drills(z,'Drill_PTH_Through.DRL',via_drills+plan['plated_pads']),
            'via_subset':verify_drills(z,'Drill_PTH_Through_Via.DRL',via_drills),
            'nonplated':verify_drills(z,'Drill_NPTH_Through.DRL',layout['mounts']),
        }
        for name,ext in [('top','GTS'),('bottom','GBS')]:
            (path,) = [f for f in z.namelist() if f.endswith('.'+ext)]
            out[name] = compare(z.read(path).decode('utf-8-sig'),layout,pads,plan,name=='top',terminals)
    print(json.dumps(out,indent=2))
    return int(any(out[side][k][0]<=0 for side in ('top','bottom') for k in ('different_net_mask_web','opening_to_via_copper','opening_to_via_drill')))


if __name__=='__main__':
    raise SystemExit(main())
