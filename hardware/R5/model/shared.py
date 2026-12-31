"""R5 DC illustration: 10 A per bridge, one shared two-pole XT60PW-F inlet.

Python 3.10+, NumPy, SciPy. Neither a thermal simulation nor a current rating.
Reads placed pads from the EDA client's report and rectangular fixed copper
from the layout scripts. Drill diameters come from the plated drill file.
The two isolated mechanical slots are excluded from the circuit.
Zero contact resistance models an ideal pin-to-pole connection. --lead
specifies an assumed series resistance per physical pin.
"""
import argparse
import json
import math
import re
from collections import defaultdict, Counter
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import spsolve

HERE = Path(__file__).resolve().parent
EXAMPLE_A = 10.
DEPTH = {1: 0., 15: .285, 16: 1.26, 2: 1.6}
CHANNELS = ('A', 'B')
NETS = {'VM', 'GND', 'IS_A', 'IS_B', 'M1_A', 'M2_A', 'M1_B', 'M2_B'}
MOTOR_POLES = {
    'J4': {'1':'M2_A','2':'M1_A'},
    'J14': {'1':'M2_B','2':'M1_B'},
}
PINS_PER_NET = {'VM':1, 'GND':1, 'M1_A':2, 'M2_A':2, 'M1_B':2, 'M2_B':2}
QREF = {c: [f'Q{i + 10 * j}' for i in range(1, 9)] for j, c in enumerate(CHANNELS)}
SHUNT = {'A': 'R1', 'B': 'R21'}


def pad_record(row):
    number,net,x,y,layer,angle,spec = row[:7]
    if abs(angle/90-round(angle/90))>1e-6:
        raise ValueError('Only principal pad orientations supported')
    shape,width,height=spec[:3]
    if round(angle/90)%2:
        width,height=height,width
    return str(number),net,x,y,layer,shape,width*.0254,height*.0254


def plated_holes(cam):
    """Read the absolute metric drills, screening out isolated mounting slots."""
    with ZipFile(cam) as z:
        rows = z.read('Drill_PTH_Through.DRL').decode('utf-8-sig').splitlines()
    if 'METRIC,LZ,0000.00000' not in rows or 'G90' not in rows:
        raise ValueError('Unsupported plated drill units or coordinates')
    tools, holes, slots, diameter = {}, [], [], None
    for row in rows:
        row = row.strip()
        if not row or row.startswith(';') or row in ('M48','METRIC,LZ,0000.00000','%','G05','G90','M30'):
            continue
        if item := re.fullmatch(r'(T\d+)C([\d.]+)',row):
            tools[item[1]] = float(item[2])
        elif row in tools:
            diameter = tools[row]
        elif (item := re.fullmatch(r'X(-?[\d.]+)Y(-?[\d.]+)',row)) and diameter:
            holes.append((float(item[1]),float(item[2]),diameter))
        elif (item := re.fullmatch(r'X(-?[\d.]+)Y(-?[\d.]+)G85X(-?[\d.]+)Y(-?[\d.]+)',row)) and diameter:
            x,y,u,v=map(float,item.groups())
            if abs(x-u)>.001:
                raise ValueError('Expected a vertical plated slot')
            slots.append((x,(y+v)/2,diameter,abs(v-y)+diameter))
        else:
            raise ValueError('Unsupported plated drill command '+row)
    if len(slots)!=2 or any(max(abs(x-u),abs(y-90.4),abs(w-.85),abs(h-1.95))>.002
                            for (x,y,w,h),u in zip(sorted(slots),(37.25,50.75))):
        raise ValueError('Unexpected mechanical slots')
    return holes


def connector_pads(pads,nets,poles,drills):
    terminals={}
    for ref,expected in poles.items():
        if nets[ref]!=expected:
            raise ValueError('Unexpected terminal nets at '+ref)
        counts=defaultdict(int)
        for row in sorted(pads[ref],key=lambda q:(round(q[2],2),q[3])):
            pin,net,x,y,layer,shape,w,h=pad_record(row)
            if expected.get(pin)!=net or layer!=12 or shape not in ('ELLIPSE','RECT','OVAL'):
                raise ValueError(f'Unexpected connector pad at {ref} {row}')
            nominal=2.3 if ref in MOTOR_POLES else 2.95
            if ref=='J2' and max(abs(x-{'3':40.4,'4':47.6}[pin]),abs(y-84.4),
                                 abs(w-4.6),abs(h-4.6))>.003:
                raise ValueError('Unexpected supply pad location or diameter')
            match=[i for i,(u,v,d) in enumerate(drills) if max(abs(u-x),abs(v-y))<=.002]
            if len(match)!=1:
                raise ValueError(f'Expected one plated hole at {ref}.{pin} x={x}, y={y}')
            _,_,diameter=drills.pop(match[0])
            if abs(nominal-diameter)>.001:
                raise ValueError(f'Unexpected drill at {ref}.{pin}')
            if not 0<diameter<min(w,h):
                raise ValueError(f'Missing or invalid hole at {ref}.{pin}')
            counts[pin]+=1
            tag=f'{ref}.{pin}.{counts[pin]}'
            terminals[tag]=dict(net=net,x=x,y=y,shape=shape,w=w,h=h,hole=diameter)
    if Counter(p['net'] for p in terminals.values())!=PINS_PER_NET:
        raise ValueError('Expected one hole per input pole and two holes per motor pole')
    return terminals


def geometry(eda,cam=None):
    board=json.loads((eda/'layout.json').read_bytes())
    power=json.loads((eda/'power.json').read_bytes())
    if (set(ref for ref in board['pos'] if ref.startswith('J'))!={'J1','J11','J2','J4','J14'}
            or [board['width'],board['height']]!=[88,92]):
        raise ValueError('R5 board with one shared power connector required')
    poles=dict(MOTOR_POLES,J2={'3':'VM','4':'GND'})
    report=json.loads((eda/'pads.json').read_bytes())
    if report.get('mismatch'):
        raise ValueError('EDA reported mismatching pins')
    pads=report['out']
    if set(pads)!=set(board['pos']):
        raise ValueError('Placed components do not match pad report')
    # Some clients report anonymous mechanical lands. Never count one as a supply pin.
    auxiliary=[q for q in pads['J2'] if not q[0] and not q[1]]
    if auxiliary:
        if len(auxiliary)!=2 or any(max(abs(q[2]-x),abs(q[3]-90.4))>.002
                                    for q,x in zip(sorted(auxiliary,key=lambda r:r[2]),(37.25,50.75))):
            raise ValueError('Unexpected anonymous J2 pads')
        pads['J2']=[q for q in pads['J2'] if q not in auxiliary]
    nets={ref:{str(row[0]):row[1] for row in rows} for ref,rows in pads.items()}
    design_file=eda.parent/'design.json'
    if design_file.exists():
        parts=json.loads(design_file.read_bytes())['parts']
        schematic={part['ref']:part['nets'] for part in parts}
        for ref in (*poles,*SHUNT.values(),*QREF['A'],*QREF['B']):
            if nets[ref]!=schematic[ref]:
                raise ValueError('Pad nets do not match design.json at '+ref)
    drills=plated_holes(cam if cam is not None else eda.parent/'cam'/'gerber-review.zip')
    terminals=connector_pads(pads,nets,poles,drills)
    electrodes=[]
    def add(ref,labels):
        counts=defaultdict(int)
        for row in pads[ref]:
            num,net,x,y,layer,shape,w,h=pad_record(row)
            if net!=nets[ref][num] or layer!=1 or shape!='RECT':
                raise ValueError('Unexpected SMD pad '+ref)
            if net in labels:
                electrodes.append((net,1,x-w/2,y-h/2,x+w/2,y+h/2,labels[net]))
                counts[net]+=1
        return counts
    for channel,shunt in SHUNT.items():
        if nets[shunt]!={'1':'IS_'+channel,'2':'GND'}:
            raise ValueError('Wrong shunt nets at '+shunt)
        if add(shunt,{'IS_'+channel:'SHUNT_IN_'+channel,'GND':'SHUNT_OUT_'+channel})!={
                'IS_'+channel:1,'GND':1}:
            raise ValueError('Missing shunt electrode '+shunt)
        for i,ref in enumerate(QREF[channel],1):
            source,drain=mos_nets(i,channel)
            if any(nets[ref][str(pin)]!=(source if pin<4 else drain)
                   for pin in (1,2,3,5,6,7,8)):
                raise ValueError('MOSFET path mismatch at '+ref)
            if add(ref,{source:ref+'S',drain:ref+'D'})!={source:3,drain:5}:
                raise ValueError('Missing MOSFET electrode '+ref)
    return dict(size=[board['width'], board['height']],
                electrodes=sorted(electrodes),
                fills=[line for line in power['fills'] if line[0] in NETS],
                vias=[line for line in power['vias'] if line[0] in NETS],
                terminals=terminals)


def mos_nets(i,channel):
    phase=('M1_' if i<5 else 'M2_')+channel
    return (phase,'VM') if i in (1,2,5,6) else ('IS_'+channel,phase)


def mesh(geom, grid, um, plate, temp, solder, motor_solder='both', annuli=False,lead=0.):
    # Coordinates in mm, thickness in micrometres, resistance in milliohms.
    rho = 17.24 * (1 + .00393 * (temp - 20))
    square = rho / um
    w, h = geom['size']
    cells, labels, edges = {}, {}, defaultdict(list)
    contacts, holes, via_data = {}, [], []
    points = defaultdict(lambda:[w,h,0.,0.])
    ports = defaultdict(list)
    lands=set()
    motor_limit = {}

    def rect(net, layer, x0, y0, x1, y1, label=None):
        if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h and layer in DEPTH):
            raise ValueError(f'Invalid copper {net}, {layer}, {x0}, {y0}, {x1}, {y1}')
        for u in range(round(x0/grid), round(x1/grid)):
            for v in range(round(y0/grid), round(y1/grid)):
                key = (net,layer,u,v)
                if label is not None and cells.get(key) not in (None,label):
                    raise ValueError(f'Coincident contacts {key}')
                cells[key] = label

    for item in geom['fills']:
        rect(*item)
    # A small via is always represented by a vertical resistor at its centre.
    # Optionally include its copper disc at all four layers to check sensitivity
    # of marginal fixed-copper contacts. The small drill void remains ignored.
    if annuli:
        for net,x,y,_,diameter in geom['vias']:
            r=diameter/2
            for u in range(math.floor((x-r)/grid),math.ceil((x+r)/grid)):
                for v in range(math.floor((y-r)/grid),math.ceil((y+r)/grid)):
                    if math.hypot((u+.5)*grid-x,(v+.5)*grid-y)<=r:
                        for layer in DEPTH:
                            cells[(net,layer,u,v)]=None

    # Ideal solder to the bore of each selected outer layer. Conductive barrel
    # segments connect the four ring nodes. Remove the central drill void.
    for ref, land in geom['terminals'].items():
        net,x,y=land['net'],land['x'],land['y']
        rx,ry=land['w']/2,land['h']/2
        drill=land['hole']
        inner=drill/2
        if (min(rx,ry)<=inner or x<rx or y<ry or w-x<rx or h-y<ry):
            raise ValueError('Terminal out of bounds or no annular ring: ' + ref)
        bounds=points[net]
        bounds[:]=[min(bounds[0],x-rx),min(bounds[1],y-ry),
                   max(bounds[2],x+rx),max(bounds[3],y+ry)]
        rings=[]
        ports[net].append(ref)
        contacts[ref]=[]
        joint=solder if net in ('VM','GND') else motor_solder
        for layer,z in DEPTH.items():
            tied=(layer==1 and joint in ('top','both')) or (layer==2 and joint in ('bottom','both'))
            label=ref if tied else f'{ref}:layer{layer}'
            rings.append((label,z))
            joined=False
            for u in range(math.floor((x-rx)/grid),math.ceil((x+rx)/grid)):
                for v in range(math.floor((y-ry)/grid),math.ceil((y+ry)/grid)):
                    dx,dy=abs((u+.5)*grid-x),abs((v+.5)*grid-y)
                    if dx>rx or dy>ry:
                        continue
                    radius=math.hypot(dx,dy)
                    key=(net,layer,u,v)
                    if land['shape']=='ELLIPSE' and (dx/rx)**2+(dy/ry)**2>1:
                        continue
                    r=min(rx,ry)
                    if land['shape']=='OVAL' and math.hypot(max(0,dx-rx+r),max(0,dy-ry+r))>r:
                        continue
                    if radius<inner:
                        cells.pop(key,None)
                        continue
                    if key in cells:
                        joined=True
                    if key in lands:
                        raise ValueError('Overlapping connector lands')
                    lands.add(key)
                    cells[key]=label if radius<inner+grid else None
            if joined:
                contacts[ref].append(layer)
        for (a,z0),(b,z1) in zip(rings,rings[1:]):
            holes.append((ref,a,b,rho*(z1-z0)/(math.pi*drill*plate)))

    for item in geom['electrodes']:
        rect(*item)
        net,_,x0,y0,x1,y1,_=item
        if net.startswith('M'):
            motor_limit[net]=min(motor_limit.get(net,h),y0,y1)

    for idx,(key,label) in enumerate(cells.items()):
        cells[key]=labels.setdefault(label,idx) if label else idx
    # Each cardinal link crossing a straight cut carries (Va-Vb)/Rsquare.
    # Also retain flux through the outer edges of the input lands.
    cuts=defaultdict(lambda: defaultdict(list))
    rims=defaultdict(list)
    for (net,layer,u,v),a in cells.items():
        for axis,(i,j) in enumerate(((u+1,v),(u,v+1))):
            b=cells.get((net,layer,i,j))
            if b is None or a==b:
                continue
            edges[net].append((a,b,square))
            if net not in points:
                continue
            if net in motor_limit:
                if axis==1 and points[net][3]<j*grid<motor_limit[net]:
                    cuts[net][(axis,j)].append((layer,a,b))
                continue
            cuts[net][(axis,(i,j)[axis])].append((layer,a,b))
            inside=(net,layer,u,v) in lands
            if inside!=((net,layer,i,j) in lands):
                rims[net].append((layer,a,b) if inside else (layer,b,a))

    for tag,a,b,r in holes:
        edges['terminal_'+tag].append((labels[a],labels[b],r))
    for net,x,y,drill,_ in geom['vias']:
        nodes=[]
        for layer,z in DEPTH.items():
            key=(net,layer,math.floor(x/grid),math.floor(y/grid))
            if key in cells:
                nodes.append((z,cells[key]))
        for (z0,a),(z1,b) in zip(nodes,nodes[1:]):
            if a!=b:
                edges['via'].append((a,b,rho*(z1-z0)/(math.pi*drill*plate)))
                via_data.append((net,x,y,z0,z1))
    for c in CHANNELS:
        edges['shunt_'+c].append((labels['SHUNT_IN_'+c],labels['SHUNT_OUT_'+c],1.0))
    # Keep each electrode separate until assembly. An ideal common pole can
    # then share a voltage while each pin's individual current is recoverable.
    count=len(cells)
    for net in ports:
        labels[net]=count
        count+=1
    parent=np.arange(count)
    for net,pins in ports.items():
        for ref in pins:
            if lead:
                edges['lead_'+ref].append((labels[net],labels[ref],lead))
            else:
                parent[labels[ref]]=labels[net]
    return dict(count=count,labels=labels,edges=edges,contacts=contacts,
                ports=ports,parent=parent,lead=lead,
                cuts=cuts,rims=rims,points=points,
                vias=via_data,square=square,grid=grid)


def cuts_info(m,v):
    result={}
    for net,planes in m['cuts'].items():
        limits=m['points'][net]
        info={}
        for k,idx in planes:
            x=idx*m['grid']
            origin=limits[k]
            if origin<=x<=limits[k+2]:
                continue
            links=planes[(k,idx)]
            currents=np.asarray([(v[a]-v[b])/m['square'] for layer,a,b in links])
            total=float(abs(currents.sum()))
            # Central bus may divide right and left or run entirely to one side.
            if abs(total-1)<1e-5:
                side='branch'
            elif abs(total-2)<1e-5:
                side='common'
            else:
                continue
            layer_width={str(l):round(m['grid']*sum(z==l for z,a,b in links),4)
                         for l in sorted({l for l,a,b in links})}
            key=side+'_'+'xy'[k]+('+' if x>origin else '-')
            eff=float(m['grid']*total**2/(currents@currents))
            if key not in info or eff<info[key]['effective_mm']:
                info[key]=dict(at_mm=round(x,5),current_10A_each_A=round(total*EXAMPLE_A,4),
                               width_mm_by_layer=layer_width,effective_mm=round(eff,5),
                               signed_layer_A={str(z):round(float(EXAMPLE_A*sum(f for f,e in zip(currents,links)
                                                        if e[0]==z)),4) for z in DEPTH})
        result[net]=info
    return result


def solve(m, state, fet):
    # Two rails with independent zero references. Forcing both motor currents
    # prevents the lower-resistance motor path drawing the other channel's share.
    parts=m['edges'].copy()
    idx=m['labels']
    rhs=np.zeros(m['count'])
    rhs[idx['VM']]=2
    rhs[idx['GND']]=-2
    motors={}
    for c,ph in zip(CHANNELS,state):
        active=(1,2,7,8) if ph=='1' else (5,6,3,4)
        for i in active:
            ref=QREF[c][i-1]
            parts[ref]=[(idx[ref+'D'],idx[ref+'S'],fet)]
        hi,lo=(1,2) if ph=='1' else (2,1)
        a,b=idx[f'M{hi}_{c}'],idx[f'M{lo}_{c}']
        rhs[a]=-1
        rhs[b]=1
        motors[c]=(a,b)

    mat=np.asarray([e for rows in parts.values() for e in rows])
    orig_a,orig_b=mat[:,0].astype(int),mat[:,1].astype(int)
    a,b=m['parent'][orig_a],m['parent'][orig_b]
    g=1/mat[:,2]
    lap=coo_matrix((np.r_[g,g,-g,-g],(np.r_[a,b,a,b],np.r_[a,b,b,a])),
                   shape=(m['count'],m['count'])).tocsr()
    _,connected=connected_components(lap,directed=False)
    refs=idx['VM'],idx['GND']
    labels=connected[list(refs)]
    if labels[0]==labels[1]:
        raise RuntimeError('Unexpected short between power rails')
    for c,(a1,b1) in motors.items():
        if not (connected[a1]==labels[0] and connected[b1]==labels[1]):
            raise RuntimeError(f'Channel {c} lacks fixed copper continuity for PH={state}.')
    mask=np.isin(connected,labels)
    mask[list(refs)]=False
    v=np.zeros(m['count'])
    v[mask]=spsolve(lap[mask][:,mask],rhs[mask])
    residual=float(np.max(np.abs(rhs-lap@v)))
    if not residual<1e-8:
        raise RuntimeError('KCL residual too large')
    v=v[m['parent']]
    flux=(v[orig_a]-v[orig_b])*g
    pin_balance=np.bincount(orig_a,flux,minlength=m['count'])-np.bincount(
        orig_b,flux,minlength=m['count'])
    currents={}
    for net,pins in m['ports'].items():
        if m['lead']:
            current={p:float((v[idx[net]]-v[idx[p]])/m['lead']) for p in pins}
        else:
            current={p:float(pin_balance[idx[p]]) for p in pins}
        if abs(sum(current.values())-rhs[idx[net]])>1e-6:
            raise RuntimeError('Pin current balance failed at '+net)
        currents[net]={p:EXAMPLE_A*f for p,f in current.items()}
    contrib,start={},0
    power=(v[a]-v[b])**2*g
    for tag,rows in parts.items():
        contrib[tag]=float(power[start:start+len(rows)].sum())
        start+=len(rows)
    paths={c:float(v[idx['VM']]-v[hi]+v[lo]-v[idx['GND']]) for c,(hi,lo) in motors.items()}
    total=sum(paths.values())
    if abs(sum(contrib.values())-total)>1e-6:
        raise RuntimeError('Power balance failed')
    fractions={k:float((v[i]-v[j])/r) for k,rows in parts.items() if k.startswith('Q')
               for i,j,r in rows}
    for c in CHANNELS:
        for i in (0,2,4,6):
            pair=[fractions[k] for k in QREF[c][i:i+2] if k in fractions]
            if pair and (abs(sum(pair)-1)>1e-6 or min(pair)<=0):
                raise RuntimeError('Parallel currents do not add up or one MOSFET is isolated')
    maxima={}
    for (net,x,y,z0,z1),(i,j,r) in zip(m['vias'],parts['via']):
        amps=EXAMPLE_A*abs(float(v[i]-v[j]))/r
        if net not in maxima or maxima[net]['A']<amps:
            maxima[net]=dict(A=amps,x=x,y=y,start_mm=z0,end_mm=z1)
    barrels={k[9:]:[EXAMPLE_A*float((v[i]-v[j])/r) for i,j,r in rows]
             for k,rows in parts.items() if k.startswith('terminal_')}
    layers={}
    for net,links in m['rims'].items():
        amps={str(l):EXAMPLE_A*sum(float(v[i]-v[j])/m['square'] for layer,i,j in links if layer==l)
              for l in DEPTH}
        if abs(sum(amps.values())-EXAMPLE_A*rhs[idx[net]])>1e-5:
            raise RuntimeError('Unexpected input pad boundary flux')
        layers[net]=amps
    sections=cuts_info(m,v)
    watts={k:EXAMPLE_A**2/1000*r for k,r in contrib.items()}
    # Effective input losses include VM and GND fixed copper, their plated vias
    # and both J2 barrels. The effective series resistance is P / I_in^2,
    # not a four-wire point-to-point measurement on one physical branch.
    rail_vias=sum(EXAMPLE_A**2/1000*float((v[i]-v[j])**2/r)
                 for (net,*_),(i,j,r) in zip(m['vias'],parts['via']) if net in ('VM','GND'))
    input_loss=dict(VM_W=watts['VM'],GND_W=watts['GND'],via_W=rail_vias,
                    barrels_W=sum(w for k,w in watts.items() if k.startswith('terminal_J2.')),
                    leads_W=sum(w for k,w in watts.items() if k.startswith('lead_J2.')))
    input_w=sum(input_loss.values())
    return dict(channel_drop_10A_each_mV={c:EXAMPLE_A*r for c,r in paths.items()},
                channel_effective_mohm=paths,
                board_loss_10A_each_W=EXAMPLE_A**2/1000*total,
                board_loss_by_element_10A_each_W=watts,
                input_loss_breakdown=input_loss,input_loss_W=input_w,
                input_effective_mohm=1000*input_w/(2*EXAMPLE_A)**2,
                input_mean_drop_mV=1000*input_w/(2*EXAMPLE_A),
                device_currents_10A_each_A={k:EXAMPLE_A*i for k,i in fractions.items()},
                pin_currents_into_pcb_10A_each_A=currents,
                terminal_barrel_top_to_bottom_10A_each_A=barrels,
                input_land_outward_by_layer_10A_each_A=layers,
                via_segment_max_10A_each=maxima,
                bus_cross_sections={k:z for k,z in sections.items() if k in ('VM','GND')},
                phase_cross_sections={k:z for k,z in sections.items() if k.startswith('M')},
                max_KCL_residual_A=EXAMPLE_A*residual)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--eda',type=Path,default=HERE.parent/'eda')
    p.add_argument('--cam',type=Path,help='Alternative Gerber ZIP with plated drills')
    p.add_argument('--grid',type=float,default=.25)
    p.add_argument('--copper',type=float,default=35)
    p.add_argument('--plate',type=float,default=20)
    p.add_argument('--temp',type=float,default=20)
    p.add_argument('--fet',type=float,default=2.2)
    p.add_argument('--lead',type=float,default=0.,
                   help='Assumed series resistance per connector leg in milliohms')
    p.add_argument('--solder',choices=['top','bottom','both'],default='both',
                   help='Ideal soldered faces on the shared supply pads')
    p.add_argument('--motor-solder',choices=['top','bottom','both'],default='both')
    p.add_argument('--annuli',action='store_true',help='Include small-via copper discs')
    p.add_argument('--save',type=Path)
    args=p.parse_args()
    if not (all(math.isfinite(z) for z in (args.grid,args.copper,args.plate,args.fet,args.lead,args.temp))
            and .1<=args.grid<=.3 and min(args.copper,args.plate,args.fet)>0 and
            args.lead>=0 and -40<=args.temp<=160):
        p.error('Check mesh or physical parameters.')
    geom=geometry(args.eda,args.cam)
    sig=sha256(json.dumps(geom,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    m=mesh(geom,args.grid,args.copper,args.plate,args.temp,args.solder,args.motor_solder,
           args.annuli,args.lead)
    result=dict(scope='Equal currents forced in A and B, fixed copper only, no thermal model or current rating.',
                geometry_sha256=sig,grid_mm=args.grid,copper_um=args.copper,board_mm=geom['size'],
                fixed_copper_regions=len(geom['fills']),power_via_records=len(geom['vias']),
                smd_power_electrodes=len(geom['electrodes']),shunt_mohm_each=1.,
                example_A_per_channel=EXAMPLE_A,
                layer_depths_mm=DEPTH,hole_plating_um=args.plate,copper_C=args.temp,
                fet_mohm=args.fet,lead_mohm_each=args.lead,terminals=geom['terminals'],
                fixed_copper_layers_at_lands=m['contacts'],solder=args.solder,
                motor_solder=args.motor_solder,include_via_discs=args.annuli)
    for state in ('11','00','10','01'):
        result['PH'+state]=solve(m,state,args.fet)
    text=json.dumps(result,indent=2,allow_nan=False)
    if args.save:
        args.save.write_bytes((text+'\n').encode('utf8'))
    print(text)


if __name__=='__main__':
    main()
