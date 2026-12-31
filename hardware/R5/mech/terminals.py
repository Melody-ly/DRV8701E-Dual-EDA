"""Nominal geometry and top-view pinout checks for DRV8701E R5 only, in mm."""
from clearance import rotate, trim, turn

BATTERY='XT60PW-F30.G.Y'
MOTOR='KF135T-10.16-2P'
# XT60: size values from the F30 drawing. The +3.8 mm longitudinal
# offset from placement datum to body centre is the R5 placement assumption.
EXPECTED = {
    'J2': ((44,87.4), ('VM','GND'), ('3','4')),
    'J4': ((22,11.45), ('M2_A','M1_A'), ('1','2')),
    'J14': ((66,11.45), ('M2_B','M1_B'), ('1','2')),
}


def hole_info(row):
    return dict(centre=[row['x'],row['y']], bore_type=row['hole_type'],
                bore_wh=[row['hole_w'],row['hole_h']], pad_wh=[row['width'],row['height']],
                annular_ring=row['ring'],number=row['pin'],net=row['net'])


def check_terminals(layout, parts, pads, outlines):
    reports,adjusted={},dict(outlines)
    for ref, rows in parts.items():
        power=ref=='J2'
        (target_x,target_y),nets,nums=EXPECTED[ref]
        x,y,angle=layout['pos'][ref]
        issues=[]
        if max(abs(x-target_x),abs(y-target_y))>.005:
            issues.append('Placement datum differs from R5 target')
        if len(rows)!=4 or len(pads[ref])!=4:
            raise ValueError('Expected four plated lands for '+ref)
        left=sorted((r for r in rows if r['x']<x), key=lambda p:p['y'])
        right=sorted((r for r in rows if r['x']>x), key=lambda p:p['y'])
        mx=0
        for i,pole in enumerate((left,right)):
            if len(pole)!=2:
                raise ValueError('Expected two holes on each side for '+ref)
            for j,q in enumerate(pole):
                slot=power and j==1
                u=((-1,1)[i]) * ((6.75 if slot else 3.60) if power else 5.08)
                v=((-1,1)[j]) * (3.00 if power else 5.08)
                mx=max(mx,abs(q['x']-(x+u)),abs(q['y']-(y+v)))
                if slot:
                    if q['pin'] or q['net']:
                        issues.append('Retaining tab has a number or electrical connection')
                    if q['hole_type']!='SLOT' or q['shape']!='OVAL':
                        issues.append('Expected plated slot with oval land')
                    exp=(.85,1.95,1.55,2.55)
                else:
                    if q['pin']!=nums[i] or q['net']!=nets[i]:
                        issues.append('Top-view pin or net mismatch for '+ref)
                    if q['hole_type']!='ROUND' or q['shape'] not in ('ELLIPSE','OVAL'):
                        issues.append('Expected plated circular electrical lead')
                    exp=(2.95,2.95,4.6,4.6) if power else (2.30,2.30,3.30,3.30)
                actual=q['hole_w'],q['hole_h'],q['width'],q['height']
                if max(abs(a-b) for a,b in zip(actual,exp))>.005:
                    issues.append('Hole or copper land dimensions differ from R5 target')
                if q['ring']<.295:
                    issues.append('Nominal annular ring below R5 drawing minimum')
        if mx>.005:
            issues.append('Hole position mismatch')
        # A rectangle including the KF135T joining tongue is conservative.
        ex=x if power else x-.37
        ey=y+(3.8 if power else -2.12)
        half,depth,height=(7.75,17.2,8.4) if power else (10.53,18.6,29.5)
        expected=[ex-half,ey-depth/2,ex+half,ey+depth/2]
        cx,cy,a,b,_=outlines[ref]
        cx,cy=rotate(cx,cy,angle)
        if turn(angle)%2:
            a,b=b,a
        extent=[x+cx-a,y+cy-b,x+cx+a,y+cy+b]
        if max(abs(m-n) for m,n in zip(expected,extent))>.005:
            issues.append('Layer 48 body extent differs from nominal R5 envelope')
        u,v=rotate(ex-x,ey-y,-angle)
        a,b=half,depth/2
        if turn(angle)%2:
            a,b=b,a
        adjusted[ref]=(u,v,a,b,0)
        setback=layout['height']-expected[3] if power else expected[1]
        report=dict(mpn=BATTERY if power else MOTOR,wire_face='+Y' if power else '-Y',
                    footprint_origin=[x,y],origin_datum='four-hole centre',
                    physical_pads=len(rows),grid_axis_error_mm=mx,
                    left_as_viewed_from_top=[hole_info(q) for q in left],
                    right_as_viewed_from_top=[hole_info(q) for q in right],
                    minimum_nominal_annular_ring=min(q['ring'] for q in rows),
                    housing_xyxy=expected,height_above_pcb=height,footprint_layer48_xyxy=extent,
                    wire_face_setback_signed=setback,overhang=max(0,-setback),issues=issues)
        if power:
            report.update(
                requires_incoming_part_verification=True,
                body_relative_offset_assumption=[0,3.8],
                retained_tab_hole_to_board_edge=min(layout['height']-p['y']-p['hole_h']/2 for p in (left[1],right[1])),
                retained_tab_land_to_board_edge=min(layout['height']-p['y']-p['height']/2 for p in (left[1],right[1])),
                electrical_leads_minimum_annular_ring=min(p['ring'] for p in (left[0],right[0])))
        reports[ref]=report
    top=max([layout['height']]+[v['housing_xyxy'][3] for v in reports.values()])
    bottom=min([0]+[v['housing_xyxy'][1] for v in reports.values()])
    left=min([0]+[v['housing_xyxy'][0] for v in reports.values()])
    right=max([layout['width']]+[v['housing_xyxy'][2] for v in reports.values()])
    return adjusted,trim(dict(terminals=reports,board_with_terminal_bodies_xyxy=[left,bottom,right,top],
        board_with_terminal_bodies_wh=[right-left,top-bottom],expected_connector_count=set(parts)==set(EXPECTED)))
