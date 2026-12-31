"""Check solder land and via clearances on top and bottom, DRV8701E R5 only.

Read an .epcb2 file directly, or use --power and --signals together to preview
planned copper in place of existing tracks and vias. Distances are in mm.
"""
from itertools import combinations
from pathlib import Path
import argparse
import json
from math import hypot
from clearance import gap, read, review, trim, turn, route_gap
from terminals import check_terminals
from native import extract, crosscheck, mm


def tab_track_gap(tab,line):
    # A vertical capsule and a straight track with circular ends.
    x,y,a,b,r=tab
    if a>1e-6:
        raise ValueError('Expected a vertical isolated J2 tab')
    n,l,u,v,w,z,d=line
    if abs(w-u)>1e-9:
        t=(x-u)/(w-u)
        if 0<=t<=1 and abs(v+t*(z-v)-y)<=b:
            return -r-d/2
    return min(route_gap((x,y+b,0,0,r),line)[0],route_gap((x,y-b,0,0,r),line)[0],
               gap(tab,(u,v,0,0,d/2)),gap(tab,(w,z,0,0,d/2)))


def inspect(layout, radius, outlines, pads, plan, leads, *, mask_extra=.0508):
    land = []
    for k, rows in pads.items():
        for num, net, x, y, layer, angle, (shape, w, h) in rows:
            a, b = mm(w)/2, mm(h)/2
            if turn(angle)%2:
                a, b = b, a
            circle = shape == 'ELLIPSE' and abs(a-b) < 1e-6
            if not (circle or shape in ('OVAL','RECT')):
                raise ValueError(f'Unsupported pad {k} {shape}')
            r=min(a,b) if circle or shape=='OVAL' else 0
            label=num or ('fix_left' if x<layout['pos'][k][0] else 'fix_right')
            land.append((k+'.'+label, net, (x,y,a-r,b-r,r)))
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
    for key, rows in leads.items():
        own = [p for p in pads_to_vias if p[1].split('.')[0]==key]
        own_drill = [p for p in drilled if p[1].split('.')[0]==key]
        wires[key] = dict(land_to_nearest_via=best(own),land_to_nearest_drill=best(own_drill),
                         opening_to_nearest_drill=expand(best(own_drill),mask_extra),
                         opening_to_different_net_via_ring=expand(best(p for p in own if p[2]!=p[3]),mask_extra),
                         minimum_nominal_annular_ring=min(q['ring'] for q in rows))
    via_gaps = [(hypot(x-u,y-v)-(d+e)/2,n,m,x,y,u,v)
                for (n,x,y,d,D),(m,u,v,e,E) in combinations(plan['vias'],2)]
    pads_to_vias.sort()
    anchors={}
    for tag,n,sh in land:
        if not tag.startswith('J2.fix_'):
            continue
        fill_gap=min((gap(sh,((x+u)/2,(y+v)/2,abs(x-u)/2,abs(y-v)/2,0)),net,l)
                     for net,l,x,y,u,v in plan['fills'])
        plane_gap=min((gap(sh,((x+u)/2,(y+v)/2,abs(x-u)/2,abs(y-v)/2,0)),net,l)
                      for net,l,x,y,u,v in plan['planes'])
        trace_gap=min((tab_track_gap(sh,line),line[0],line[1]) for line in plan['power'])
        via_gap=min((gap(sh,(x,y,0,0,D/2)),net) for net,x,y,d,D in plan['vias'])
        pad_gap=min((gap(sh,other),ref) for ref,net,other in land if ref!=tag)
        anchors[tag]=dict(nearest_fixed_copper=fill_gap,nearest_track=trace_gap,
                          nearest_inner_pour_rectangle=plane_gap,
                          nearest_via=via_gap,nearest_other_pad=pad_gap)
    if len(anchors)!=2:
        raise ValueError('Expected both anchor tabs')
    result = dict(
        isolated_tab_clearance=anchors,
        tab_to_other_copper_minimum=min(
            value[0] for record in anchors.values() for value in record.values()),        scope='2D nominal. Masks estimated using uniform radial expansion. No via mask openings assumed. Check final CAM for tenting, solder bridges and actual mask webs. No tolerance, conductor bundle, heat or process verification.',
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
        power_connectors=wires)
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
    models, _=check_terminals(layout,leads,pads,outlines)
    report['mounts']=review(layout,pads,corner=radius,hole_head=7,plan=plan,embedded=models,terminals=leads)['mounts']
    print(json.dumps(report,indent=2))
    return int(report['tab_to_other_copper_minimum']<=0 or bool(report['via_drill_under_pad_opening']) or bool(report['distinct_components_merged_copper_pairs']) or report['estimated_minimum_mask_web_different_net'][0] <= 0 or report['minimum_opening_to_via_ring_different_net'][0] <= 0)


if __name__=='__main__':
    raise SystemExit(main())
