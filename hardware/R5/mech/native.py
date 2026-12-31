"""Read-only 2D mechanical review of DRV8701E boards saved in .epcb2 format.

Usage: python native.py path/to/PCB1.epcb2 [--pads path/to/eda/pads.json]
Python 3.10+, standard library, no GUI or network required. This reader only
supports the primitives and right-angle top placements used by this design.
"""
from collections import defaultdict
from pathlib import Path
import argparse
import json
from clearance import package_box, read, review, rotate, trim, turn
from terminals import check_terminals


def mm(x):
    return x * 0.0254


def current_records(path):
    """The editor may append replacements and deletion records between saves."""
    current = {}
    kind = None
    for line in path.read_bytes().splitlines():
        if not line:
            continue
        header, body = line.split(b'||', 1)
        h = json.loads(header)
        t, i = h['type'], h.get('id')
        if t != 'DOCHEAD' and kind not in ('PCB','FOOTPRINT'):
            continue
        body = body.removesuffix(b'|')
        if t == 'DOCHEAD':
            b = json.loads(body)
            kind, uid = b['docType'], b['uuid']
            continue
        if t not in ('COMPONENT','ATTR','FILL','PAD_NET','POLY','PAD','LINE','VIA','POUR'):
            continue
        key = kind, uid, t, i
        if not body:
            current.pop(key, None)
        else:
            current[key] = json.loads(body)
    for k,b in current.items():
        yield (*k,b)


def extract(path):
    raw = defaultdict(list)
    boxes, attrs, components, nets = {}, defaultdict(dict), {}, {}
    plan = dict(fills=[], vias=[], power=[], planes=[], plated_pads=[], plated_slots=[])
    mounts, boundaries = [], []
    for kind, uid, t, i, b in current_records(path):
        layer = b.get('layerId')
        if kind == 'FOOTPRINT':
            if t == 'PAD':
                raw[uid].append((i, b))
            if t in ('FILL', 'POLY') and layer == 48:
                if uid in boxes:
                    raise ValueError('Multiple footprint contours')
                boxes[uid] = package_box(b['path'][0] if t == 'FILL' else b['path'])
        if kind != 'PCB':
            continue
        if t == 'COMPONENT':
            if layer != 1:
                raise ValueError('Bottom-side component')
            components[i] = (mm(b['x']), mm(b['y']), b['angle'])
        elif t == 'ATTR' and b['key'] in ('Footprint', 'Designator'):
            attrs[b['parentId']][b['key']] = b['value']
        elif t == 'PAD_NET':
            _, cid, num, pad = json.loads(i)
            nets[cid, num, pad] = b['padNet']
        elif t == 'POLY' and layer == 11:
            kind_, x, y, w, h, angle, r = b['path']
            if kind_ != 'R' or x or abs(y-h) > 0.001 or angle:
                raise ValueError('Unexpected board outline')
            boundaries.append((mm(w), mm(h), mm(r)))
        elif t == 'PAD':
            hole = b['hole']
            if b['plated'] or not hole or hole['holeType'] != 'ROUND':
                raise ValueError('Unexpected standalone pad')
            mounts.append((mm(b['centerX']), mm(b['centerY']), mm(hole['width'])))
        elif t == 'VIA':
            plan['vias'].append([b['netName'], *[mm(b[k]) for k in ('centerX','centerY','holeDiameter','viaDiameter')]])
        elif t == 'LINE':
            plan['power'].append([b['netName'], layer, *[mm(b[k]) for k in ('startX','startY','endX','endY','width')]])
        elif t == 'FILL':
            (p,) = b['path']
            kind_, x, y, w, h, angle, r = p
            if kind_ != 'R' or angle or r:
                raise ValueError('Unexpected fixed copper shape')
            plan['fills'].append([b['netName'], layer, mm(x), mm(y-h), mm(x+w), mm(y)])
        elif t == 'POUR':
            if layer not in (15,16):
                raise ValueError('Unexpected pour layer')
            (rect,) = b['path']
            kind_, x, y, w, h, angle, r=rect
            if kind_!='R' or angle or r:
                raise ValueError('Unexpected dynamic copper shape')
            plan['planes'].append([b['netName'],layer,mm(x),mm(y-h),mm(x+w),mm(y)])
    (boundary,) = boundaries
    w, h, radius = boundary
    positions, outlines, pads, leads = {}, {}, {}, {}
    for cid, (x, y, angle) in components.items():
        ref, uid = attrs[cid]['Designator'], attrs[cid]['Footprint']
        if ref in positions:
            raise ValueError('Duplicate designator ' + ref)
        positions[ref] = (x, y, angle)
        outlines[ref], pads[ref] = boxes[uid], []
        for pid, p in raw[uid]:
            num = str(p.get('num') or '')
            if ref=='J2' and not num:
                net = nets.get((cid, p.get('num'), pid), '') or p.get('netName') or ''
                if net:
                    raise ValueError('J2 mechanical slot has an assigned net')
            else:
                net = nets[cid, p['num'], pid]
            pad = p['defaultPad']
            shape = [pad['padType'], pad['width'], pad['height']]
            u, v = rotate(mm(p['centerX']), mm(p['centerY']), angle)
            pads[ref].append([num, net, x+u, y+v, p['layerId'], angle+p['padAngle'], shape])
            if p['layerId'] == 12:
                hole = p.get('hole')
                if not hole or not p.get('plated'):
                    raise ValueError('Unexpected footprint bore at '+ref)
                pad_angle = angle+p['padAngle']
                dx, dy = rotate(mm(p['padOffsetX']), mm(p['padOffsetY']), pad_angle)
                hx,hy = x+u+dx,y+v+dy
                a,b = mm(shape[1]),mm(shape[2])
                if turn(pad_angle)%2:
                    a,b = b,a
                kind = hole['holeType']
                if kind=='ROUND':
                    fw = fh = mm(hole['width'])
                    plan['plated_pads'].append((hx,hy,fw))
                elif kind=='SLOT':
                    fw,fh = mm(hole['width']),mm(hole['height'])
                    if turn(pad_angle+(p.get('relativeAngle') or 0))%2:
                        fw,fh = fh,fw
                    plan['plated_slots'].append((hx,hy,fw,fh))
                else:
                    raise ValueError('Unsupported hole in '+ref)
                if ref in ('J2','J4','J14'):
                    leads.setdefault(ref,[]).append(dict(pin=num,net=net,x=hx,y=hy,
                        hole_type=kind, hole_w=fw, hole_h=fh, width=a,height=b,shape=shape[0],
                        ring=min((a-fw)/2-abs(dx),(b-fh)/2-abs(dy))))
    layout = dict(width=w, height=h, mounts=mounts, pos=positions)
    return layout, radius, outlines, pads, plan, leads


def crosscheck(pads, path):
    data = read(path)
    if data.get('mismatch') or set(data['out']) != set(pads):
        raise ValueError('CLI references or nets mismatched')
    def order(row):
        return row[0], row[1], round(row[2], 3), round(row[3], 3)
    maximum = 0
    named=0
    for k, rows in pads.items():
        if k=='J2':
            tabs=[p for p in rows if not p[0] and not p[1]]
            if len(tabs)!=2:
                raise ValueError('Exactly two unnumbered J2 anchors are required')
            rows=[p for p in rows if p[0]]
        named+=len(rows)
        check = sorted(data['out'][k], key=order)
        for a, b in zip(sorted(rows, key=order), check, strict=True):
            delta = max(abs(a[j]-b[j]) for j in [2,3])
            if a[:2] != b[:2] or delta > 0.003 or a[4] != b[4] or abs((a[5]-b[5]+90)%180-90) > 0.01 or a[6][0] != b[6][0] or max(abs(a[6][j]-b[6][j]) for j in [1,2]) > 0.1:
                raise ValueError(f'CLI mismatch for {k}: {a} vs {b}')
            maximum = max(maximum, delta)
    if named!=352:
        raise ValueError('Expected 352 electrical lands for R5')
    return maximum


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board', type=Path)
    parser.add_argument('--pads', type=Path)
    parser.add_argument('--head-diameter', type=float, default=7)
    parser.add_argument('--allow-overhang', type=float, default=7.8,
                        help='Permitted J2 mating-face overhang in mm')
    args = parser.parse_args()
    layout, radius, contours, pads, plan, leads = extract(args.board)
    models, terminal_report = check_terminals(layout,leads,pads,contours)
    result = review(layout, pads, corner=radius, hole_head=args.head_diameter,
                    plan=plan,embedded=models,terminals=leads)
    result.update(terminal_report)
    result.update(pad_source='Embedded .epcb2 pad geometry', route_sources={('tracks' if k=='power' else k):len(v) for k,v in plan.items()},
                  mounting_holes=trim(layout['mounts']))
    result['numbered_electrical_pads'] = sum(bool(p[0]) for rows in pads.values() for p in rows)
    result['unnumbered_mounting_pads'] = result['pads']-result['numbered_electrical_pads']
    result['matches_r5_outline_and_mounts'] = (
        result['board']==[88,92] and result['corner_radius']==2.5 and sorted(result['mounting_holes'])==
        sorted([[x,y,3.2] for x in (4.25,83.75) for y in (4.25,87.75)]))
    if args.pads:
        result['max_cli_pad_center_axis_delta_mm'] = round(crosscheck(pads, args.pads), 6)
    blocked = any(v and v[0] <= 0 for m in result['mounts'] for k,v in m.items() if k.startswith('head_to_') and isinstance(v,list))
    result['overhang_allowance_mm'] = args.allow_overhang
    result['mechanical_conflict'] = bool(not result['matches_r5_outline_and_mounts'] or result['intersections'] or result['package_box_contacts'] or blocked or
        min(result['nonterminal_body_to_edge'][0], result['pad_to_edge'][0]) <= 0 or
        not result['expected_connector_count'] or any(row['obstacles'] for row in result['wire_access']) or
        any(q['issues'] or q['overhang'] > (args.allow_overhang if k=='J2' else 0)+.0001 for k,q in result['terminals'].items()) or
        any(m['head_to_edge'] <= 0 for m in result['mounts']))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return int(result['mechanical_conflict'])


if __name__ == '__main__':
    raise SystemExit(main())
