"""Check solder land and via clearances on top and bottom, DRV8701E R3 only.

Read an .epcb2 file directly, or use --power and --signals together to preview
planned copper in place of existing tracks and vias. Distances are in mm.
"""
from itertools import combinations
from pathlib import Path
import argparse
import json
from math import hypot
from clearance import gap, read, review, route_gap, trim, turn
from native import extract, crosscheck, mm


def inspect(layout, radius, outlines, pads, plan, leads, *, mask_extra=.0508):
    land = []
    for k, rows in pads.items():
        for num, net, x, y, layer, angle, (shape, w, h) in rows:
            a, b = mm(w)/2, mm(h)/2
            if turn(angle)%2:
                a, b = b, a
            circle = shape == 'ELLIPSE' and abs(a-b) < 1e-6
            if not (circle or shape == 'RECT'):
                raise ValueError(f'Unsupported pad {k} {shape}')
            land.append((k+'.'+num, net, (x,y,0,0,a) if circle else (x,y,a,b,0)))
    pads_to_vias = []
    pairs, drilled = [], []
    for tag, net, shape in land:
        x, y, a, b, r = shape
        for n, u, v, d, D in plan['vias']:
            if not tag.startswith('J') and max(abs(x-u)-a-r,abs(y-v)-b-r)>3:
                continue
            g = gap(shape,(u,v,0,0,0))
            pads_to_vias.append((g-D/2,tag,net,n,u,v))
            drilled.append((g-d/2,tag,net,n,u,v))
    for (tag, net, p), (other, n, q) in combinations(land, 2):
        pairs.append((gap(p,q),tag,other,net,n))
    def best(records):
        return min(records,default=None)
    def expand(a, extra):
        if a is None:
            return None
        return (a[0]-extra,*a[1:])
    wires = {}
    for key, data in leads.items():
        net = data['net']
        circle = data['x'], data['y'], 0, 0, data['land']/2
        tracks = [route_gap(circle,row) for row in plan['power'] if row[0]!=net and row[1] in (1,2)]
        fills = [(gap(circle,((x+u)/2,(y+v)/2,abs(x-u)/2,abs(y-v)/2,0)),n,l)
                 for n,l,x,y,u,v in plan['fills'] if n!=net and l in (1,2)]
        own = [p for p in pads_to_vias if p[1]==key+'.1']
        own_drill = [p for p in drilled if p[1]==key+'.1']
        wires[key] = dict(land_to_nearest_via=best(own),land_to_nearest_drill=best(own_drill),
                         opening_to_nearest_drill=expand(best(own_drill),mask_extra),
                         opening_to_different_net_fixed_fill_or_trace=expand(best(tracks+fills),mask_extra),
                         opening_to_different_net_via_ring=expand(best(p for p in own if p[2]!=p[3]),mask_extra),
                         radial_copper=(data['land']-data['hole'])/2)
    via_gaps = [(hypot(x-u,y-v)-(d+e)/2,n,m,x,y,u,v)
                for (n,x,y,d,D),(m,u,v,e,E) in combinations(plan['vias'],2)]
    pads_to_vias.sort()
    result = dict(
        scope='2D nominal. Masks estimated using uniform radial expansion. No via mask openings assumed. Check final CAM for tenting, solder bridges and actual mask webs. No tolerance, conductor bundle, heat or process verification.',
        units='mm', pad_mask_extra_assumed=mask_extra, pad_count=len(land), via_count=len(plan['vias']),
        minimum_pad_to_via_ring=best(pads_to_vias),
        minimum_pad_to_via_ring_different_net=best(p for p in pads_to_vias if p[2]!=p[3]),
        minimum_opening_to_via_ring=expand(best(pads_to_vias),mask_extra),
        minimum_opening_to_via_ring_different_net=expand(best(p for p in pads_to_vias if p[2]!=p[3]),mask_extra),
        minimum_opening_to_drill=expand(best(drilled),mask_extra),
        minimum_via_drill_to_drill=best(via_gaps),
        minimum_different_net_land_gap=best(p for p in pairs if p[3]!=p[4]),
        estimated_minimum_mask_web_different_net=expand(best(p for p in pairs if p[3]!=p[4]),2*mask_extra),
        same_part_net_merged_copper_pairs=sum(1 for g,a,b,n,m in pairs if g<=0 and a.split('.')[0]==b.split('.')[0] and n==m),
        distinct_components_merged_copper_pairs=[p for p in pairs if p[0]<=0 and p[1].split('.')[0]!=p[2].split('.')[0]],
        via_ring_under_pad_opening=[p for p in pads_to_vias if p[0] < mask_extra],
        via_drill_under_pad_opening=[p for p in drilled if p[0] < mask_extra],
        leads=wires)
    return trim(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board',type=Path)
    parser.add_argument('--pads',type=Path)
    parser.add_argument('--power',type=Path)
    parser.add_argument('--signals',type=Path)
    parser.add_argument('--mask-extra',type=float,default=.0508)
    args=parser.parse_args()
    layout,radius,outlines,pads,plan,leads=extract(args.board)
    if args.pads:
        crosscheck(pads,args.pads)
    if bool(args.power)!=bool(args.signals):
        parser.error('Specify both --power and --signals, or neither.')
    if args.power:
        plan, sig=read(args.power),read(args.signals)
        plan['power'].extend(sig['signals'])
        plan['vias'].extend(sig['svias'])
    if not (plan['vias'] and plan['fills'] and plan['power']):
        raise ValueError('Missing tracks, fills, or vias')
    report=inspect(layout,radius,outlines,pads,plan,leads,mask_extra=args.mask_extra)
    report['source']='power.json and signals.json' if args.power else 'native PCB'
    report['mounts']=review(layout,pads,corner=radius,hole_head=7,wire_od=8,bus_od=10,plan=plan,embedded=outlines)['mounts']
    print(json.dumps(report,indent=2))
    return int(bool(report['via_drill_under_pad_opening']) or bool(report['distinct_components_merged_copper_pairs']) or report['estimated_minimum_mask_web_different_net'][0] <= 0 or report['minimum_opening_to_via_ring_different_net'][0] <= 0)


if __name__=='__main__':
    raise SystemExit(main())
