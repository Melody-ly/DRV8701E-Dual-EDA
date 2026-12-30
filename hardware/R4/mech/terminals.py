"""Check R4 power terminals against nominal manufacturer drawings, millimetres.

The row coordinates are measured from the wire-entry face. The sign of the
Y axis is chosen from the placed connector body, not from a pin number.
"""
from clearance import gap, rotate, trim, turn


def identify(rows):
    """Check the actual two-pole functions by the nets in each drilled column."""
    n = len(rows)
    if n not in (4, 8):
        raise ValueError('Expected four motor or eight battery solder pins')
    x = sum(p[2] for p in rows) / n
    y = sum(p[3] for p in rows) / n
    power = n == 8
    holes = sorted(rows, key=lambda p:(round(p[2],2),p[3]))
    offsets = [-9.4,-5.6,5.6,9.4] if power else [-5.08,5.08]
    dy = 6.25 if power else 5.08
    expected = [(x+u,y+v) for u in offsets for v in (-dy,dy)]
    delta = max(max(abs(a[2]-b[0]),abs(a[3]-b[1])) for a,b in zip(holes,expected,strict=True))
    if delta > .005:
        raise ValueError(f'Unexpected hole grid, delta {delta} mm')
    columns = []
    for bank in (holes[:n//2],holes[n//2:]):
        nets = set(p[1] for p in bank)
        if len(nets) != 1 or not all(nets):
            raise ValueError('Pins in a pole have different or missing nets')
        columns.append(dict(net=next(iter(nets)), pin_numbers=sorted(set(p[0] for p in bank)),
                            hole_centres=[[p[2],p[3]] for p in bank]))
    if columns[0]['net'] == columns[1]['net']:
        raise ValueError('Poles shorted in net definitions')
    if power and [p['net'] for p in columns] != ['VM', 'GND']:
        raise ValueError('Battery left/right differs from top-view VM/GND specification')
    return x, y, delta, columns


def check_terminals(layout, parts, pads, outlines):
    reports = {}
    adjusted = dict(outlines)
    for ref, rows in parts.items():
        power = len(rows)==8
        x, y, delta, columns = identify(pads[ref])
        x0,y0,angle = layout['pos'][ref]
        cx,cy,w,h,_ = outlines[ref]
        cx,cy = rotate(cx,cy,angle)
        if turn(angle)%2:
            w,h = h,w
        body = (cx+x0,cy+y0,w,h,0)
        weight = 1 if power else -1
        width,depth,height = (30,31,39) if power else (20.32,18.60,29.50)
        # Offset = distance between the housing center and pin-grid center.
        offset = 6.25 if power else 2.12
        ey = y+weight*offset
        ex = x if power else x-.37
        half = width/2 if power else width/2+.37
        actual = (ex,ey,half,depth/2,0)
        # Use the manufacturer's complete housing including the mating tongue.
        # Keep layer 48 extent for comparison to flag inconsistent placements.
        fu, fv = rotate(ex-x0,ey-y0,-angle)
        a,b=half,depth/2
        if turn(angle)%2:
            a,b=b,a
        adjusted[ref] = (fu,fv,a,b,0)
        bad = []
        if abs(ey-body[1]) > .5 or abs(depth/2-body[3]) > .5 or abs(ex-body[0]) > .6 or abs(half-body[2]) > .6:
            bad.append('Layer 48 body differs from manufacturer envelope by more than comparison threshold')
        expected_nets={'J2':('VM','GND'), 'J4':('M2_A','M1_A'), 'J14':('M2_B','M1_B')}
        if tuple(group['net'] for group in columns)!=expected_nets.get(ref):
            bad.append('Unexpected terminal assignment')
        if [group['pin_numbers'] for group in columns]!=[['1'],['2']]:
            bad.append('Pin numbers do not match physical poles')
        if max(abs(x0-x), abs(y0-(ey if power else y)))>.005:
            bad.append('Footprint origin differs from expected placement datum')
        diameter = 2.0 if power else 2.3
        if any(abs(q['hole']-diameter)>.005 for q in rows):
            bad.append('Nominal drill does not match manufacturer drawing')
        tip = ey+weight*depth/2
        setback = layout['height']-tip if power else tip
        reports[ref] = dict(mpn='1986242-2' if power else 'KF135T-10.16-2P', wire_face='+Y' if power else '-Y',
            footprint_origin=[x0,y0],origin_datum='housing centre' if power else 'hole grid centre',
            housing_center_excluding_tongue=[x,ey], grid_center=[x,y], physical_pins=len(rows), grid_axis_error_mm=round(delta,7),
            hole_diameter=sorted(set(round(q['hole'],4) for q in rows)),
            copper_pad_width=sorted(set(round(q['width'],4) for q in rows)),
            minimum_nominal_annular_ring=min((min(q['width'],q['height'])-q['hole'])/2 for q in rows),
            left_as_viewed_from_top=columns[0],right_as_viewed_from_top=columns[1],
            housing_xyxy=[ex-half,ey-depth/2,ex+half,ey+depth/2], height_above_pcb=height,
            footprint_layer48_xyxy=[body[0]-body[2],body[1]-body[3],body[0]+body[2],body[1]+body[3]],
            wire_face_setback_signed=setback, overhang=max(0,-setback), issues=bad)
    top=max([layout['height']]+[v['housing_xyxy'][3] for v in reports.values()])
    bottom=min([0]+[v['housing_xyxy'][1] for v in reports.values()])
    left=min([0]+[v['housing_xyxy'][0] for v in reports.values()])
    right=max([layout['width']]+[v['housing_xyxy'][2] for v in reports.values()])
    return adjusted, trim(dict(terminals=reports, board_with_terminal_bodies_xyxy=[left,bottom,right,top],
        board_with_terminal_bodies_wh=[right-left,top-bottom],
        expected_connector_count=(len(reports)==3 and sum(len(x)==8 for x in parts.values())==1)))
