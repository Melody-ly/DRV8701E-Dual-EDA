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
    expected=[(f'{k}.'+(num or ('fix_left' if x<layout['pos'][k][0] else 'fix_right')), net, x, y) for k, rows in pads.items()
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
    tab_edge=[]
    for ref,net,shape in openings:
        terminal=ref.split('.')[0]
        if terminal in terminals:
            lead_od.setdefault(terminal,[]).append([2*(shape[2]+shape[4]),2*(shape[3]+shape[4])])
        if ref.startswith('J2.fix_'):
            tab_edge.append(layout['height']-shape[1]-shape[3]-shape[4])
        for name,x,y,d,D in plan['vias']:
            distance=gap(shape,(x,y,0,0,0))
            via_min=min(via_min,(distance-D/2,ref,name,x,y))
            drill_min=min(drill_min,(distance-d/2,ref,name,x,y))
            if terminal in terminals:
                closest[terminal]=min(closest.get(terminal,1e6),distance-d/2)
    if len(tab_edge)!=2:
        raise ValueError('Two J2 anchor openings required')
    return trim(dict(mask_opening_count=len(openings),maximum_center_delta_mm=high,
                     minimum_anchor_mask_to_board_edge=min(tab_edge),
                     different_net_mask_web=web, opening_to_via_copper=via_min,
                     opening_to_via_drill=drill_min, terminal_mask_opening_wh=lead_od,
                     terminal_opening_to_via_drill=closest))


def verify_drills(z,name,expected,expected_slots=()):
    """Match round drills and G85 slots separately including multiplicity."""
    (path,)=[f for f in z.namelist() if f.split('/')[-1]==name]
    plot = z.read(path).decode('utf-8-sig')
    if 'METRIC,LZ,0000.00000' not in plot or 'G90' not in plot:
        raise ValueError('Unexpected drill coordinates')
    tools={}
    holes=[]
    slots=[]
    for line in plot.splitlines():
        if not line or line.startswith(';') or line in ('M48','METRIC,LZ,0000.00000','%','G05','G90','M30'):
            continue
        if m:=re.fullmatch(r'T(\d+)C([\d.]+)',line):
            tools[m[1]]=float(m[2])
        elif m:=re.fullmatch(r'T(\d+)',line):
            diameter=tools[m[1]]
        elif m:=re.fullmatch(r'X(-?[\d.]+)Y(-?[\d.]+)',line):
            holes.append((float(m[1]),float(m[2]),diameter))
        elif m:=re.fullmatch(r'X(-?[\d.]+)Y(-?[\d.]+)G85X(-?[\d.]+)Y(-?[\d.]+)',line):
            x,y,u,v=map(float,m.groups())
            if abs(x-u)>.00001 and abs(y-v)>.00001:
                raise ValueError('Only horizontal/vertical slots are supported')
            slots.append(((x+u)/2,(y+v)/2,diameter+abs(u-x),diameter+abs(v-y)))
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
    remaining=list(expected_slots)
    if len(remaining)!=len(slots):
        raise ValueError('Slot count mismatch for '+name)
    for x,y,w,h in slots:
        distance,index=min((max(hypot(x-u,y-v),abs(w-a),abs(h-b)),i) for i,(u,v,a,b) in enumerate(remaining))
        if distance>.0001:
            raise ValueError(f'Slot mismatch in {name} at {x},{y} size {w},{h}')
        remaining.pop(index)
        high=max(high,distance)
    return dict(count=len(holes)+len(slots),round_count=len(holes),slot_count=len(slots),
                slot_xywh_mm=trim(sorted(slots)),round_diameter_counts_mm=Counter(d for _,_,d in holes),
                maximum_position_or_diameter_delta_mm=round(high,7))


def verify_j2(z,leads):
    """Verify copper flashes per layer and de-duplicate the CAM probe table."""
    expected={}
    for q in leads:
        key=round(q['x'],4),round(q['y'],4)
        expected[key]=('O' if not q['pin'] else 'C',round(q['width'],4),round(q['height'],4))
    counts={}
    for ext in ('GTL','G1','G2','GBL'):
        (path,)=[s for s in z.namelist() if s.endswith('.'+ext)]
        text=z.read(path).decode('utf-8-sig')
        if '%FSLAX45Y45*%' not in text or '%MOMM*%' not in text:
            raise ValueError('Copper coordinates not supported')
        sizes={}
        seen=[]
        for line in text.splitlines():
            if m:=re.fullmatch(r'%ADD(\d+)(C|O),([\d.]+)(?:X([\d.]+))?\*%',line):
                sizes[m[1]]=(m[2],round(float(m[3]),4),round(float(m[4] or m[3]),4))
            elif m:=re.fullmatch(r'G54D(\d+)\*',line):
                active=sizes.get(m[1])
            elif m:=re.fullmatch(r'G01X(-?\d+)Y(-?\d+)D03\*',line):
                key=round(int(m[1])/1e5,4),round(int(m[2])/1e5,4)
                if key in expected:
                    if active!=expected[key]:
                        raise ValueError('Copper size or shape differs on layer '+ext)
                    seen.append(key)
        if sorted(seen)!=sorted(expected):
            raise ValueError('Missing or extra J2 copper flash on layer '+ext)
        counts[ext]=len(seen)
    (path,)=[s for s in z.namelist() if s.endswith('FlyingProbeTesting.json')]
    data=json.loads(z.read(path))
    if data['lengthUnit']!='mil':
        raise ValueError('Expected mil for probe file')
    rows=[dict(zip(data['pins']['fields'],row,strict=True)) for row in data['pins']['rows']]
    unique={(round(r['PIN_X']*.0254,4),round(r['PIN_Y']*.0254,4),r['PIN_NAME'],r['NET_NAME'])
            for r in rows if r['PIN_NAME'].startswith('J2_')}
    if len(unique)!=4:
        raise ValueError('Expected four J2 probe sites')
    pad_names={str(q['pin']):q['net'] for q in leads if q['pin']}
    inferred=set()
    for x,y,name,net in unique:
        (q,)=[p for p in leads if abs(p['x']-x)<.0001 and abs(p['y']-y)<.0001]
        if q['pin']:
            if (name,net)!=('J2_'+q['pin'],q['net']):
                raise ValueError('Probe mapping inconsistent with native PCB')
        else:
            if name!='J2_999' or not net or net in pad_names.values():
                raise ValueError('Probe label is not an isolated J2 anchor')
            others=[r for r in rows if r['NET_NAME']==net and r['PIN_NAME']!='J2_999']
            if others:
                raise ValueError('J2 retaining tab appears linked to a different component')
            inferred.add(net)
    if len(inferred)!=2:
        raise ValueError('J2 retaining tabs must be isolated from each other')
    return dict(copper_flashes_by_layer=counts,distinct_probe_xy_name_net=sorted(unique),
                retaining_tab_generated_probe_names=sorted(inferred))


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
        out['J2']=verify_j2(z,terminals['J2'])
        via_drills=[(x,y,d) for net,x,y,d,D in plan['vias']]
        out['drills']={
            'plated_including_vias':verify_drills(z,'Drill_PTH_Through.DRL',via_drills+plan['plated_pads'],plan['plated_slots']),
            'via_subset':verify_drills(z,'Drill_PTH_Through_Via.DRL',via_drills),
            'nonplated':verify_drills(z,'Drill_NPTH_Through.DRL',layout['mounts']),
        }
        for name,ext in [('top','GTS'),('bottom','GBS')]:
            (path,) = [f for f in z.namelist() if f.endswith('.'+ext)]
            out[name] = compare(z.read(path).decode('utf-8-sig'),layout,pads,plan,name=='top',terminals)
    print(json.dumps(out,indent=2))
    return int(any(out[side]['minimum_anchor_mask_to_board_edge']<=0 for side in ('top','bottom')) or any(out[side][k][0]<=0 for side in ('top','bottom') for k in ('different_net_mask_web','opening_to_via_copper','opening_to_via_drill')))


if __name__=='__main__':
    raise SystemExit(main())
