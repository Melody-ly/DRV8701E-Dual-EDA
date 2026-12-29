"""Two independent current loads, shared battery input, fixed copper DC estimate.

Python 3.10+, NumPy, SciPy. Neither a thermal simulation nor a current rating.
Uses the placement and fixed-rectangle authoring scripts beside this folder.
"""
import argparse
import json
import math
import sys
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import spsolve

HERE = Path(__file__).resolve().parent
DEPTH = {1: 0., 15: .285, 16: 1.26, 2: 1.6}
CHANNELS = ('A', 'B')
NETS = {'VM', 'GND', 'IS_A', 'IS_B', 'M1_A', 'M2_A', 'M1_B', 'M2_B'}
WIRE = {
    'J2': ('VM', 10, 5.3), 'J3': ('GND', 10, 5.3),
    'J4': ('M1_A', 8.4, 4.2), 'J5': ('M2_A', 8.4, 4.2),
    'J14': ('M1_B', 8.4, 4.2), 'J15': ('M2_B', 8.4, 4.2)
}
QREF = {c: [f'Q{i + 10 * j}' for i in range(1, 9)] for j, c in enumerate(CHANNELS)}
SHUNT = {'A': 'R1', 'B': 'R21'}


def transform(origin, x, y):
    ox, oy, angle = origin
    if angle % 90:
        raise ValueError('Only principal orientations are supported.')
    for _ in range(int(angle / 90) % 4):
        x, y = -y, x
    return ox + x, oy + y


def geometry(eda):
    sys.path.insert(0, str(eda.resolve()))
    from layout import design
    from power import plan
    board, power = design(), plan()
    refs = set(WIRE) | set(SHUNT.values()) | set(QREF['A']+QREF['B'])
    if {'J12','J13'} & set(board['pos']):
        raise ValueError('Expected only one power input.')
    parts=json.loads((eda.parent/'design.json').read_text('utf8'))['parts']
    nets={p['ref']:p['nets'] for p in parts}
    report=eda/'pads.json'
    if report.exists():
        pads=json.loads(report.read_text('utf8'))['out']
        for ref,(net,diameter,_) in WIRE.items():
            x,y,_=board['pos'][ref]
            [(number,actual,px,py,layer,_,spec)]=pads[ref]
            if (number!='1' or actual!=net or layer!=12 or spec[0]!='ELLIPSE'
                    or max(abs(x-px),abs(y-py),abs(.0254*spec[1]-diameter),
                           abs(.0254*spec[2]-diameter))>.01):
                raise ValueError('Unexpected wire land in pad report at '+ref)
    for ref,(net,_,_) in WIRE.items():
        if nets[ref]!={'1':net}:
            raise ValueError('Wrong terminal net at '+ref)
    for channel,shunt in SHUNT.items():
        if nets[shunt]!={'1':'IS_'+channel,'2':'GND'}:
            raise ValueError('Wrong shunt nets at '+shunt)
        for i,ref in enumerate(QREF[channel],1):
            source,drain=mos_nets(i,channel)
            if any(nets[ref][str(pin)]!=(source if pin<4 else drain)
                   for pin in (1,2,3,5,6,7,8)):
                raise ValueError('MOSFET path mismatch at '+ref)
    return dict(size=[board['width'], board['height']],
                layout={k: board['pos'][k] for k in sorted(refs)},
                fills=[line for line in power['fills'] if line[0] in NETS],
                vias=[line for line in power['vias'] if line[0] in NETS],
                terminals=WIRE)


def mos_nets(i,channel):
    phase=('M1_' if i<5 else 'M2_')+channel
    return (phase,'VM') if i in (1,2,5,6) else ('IS_'+channel,phase)


def mesh(geom, grid, um, plate, temp, solder, motor_solder='both', annuli=False):
    # Coordinates in mm, thickness in micrometres, resistance in milliohms.
    rho = 17.24 * (1 + .00393 * (temp - 20))
    square = rho / um
    w, h = geom['size']
    pos = geom['layout']
    cells, labels, edges = {}, {}, defaultdict(list)
    contacts, holes, via_data = {}, [], []
    points = {n: (*pos[r][:2],d/2) for r,(n,d,_) in geom['terminals'].items()}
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
    for ref, (net, diameter, drill) in geom['terminals'].items():
        x, y, _ = pos[ref]
        outer, inner = diameter/2, drill/2
        if not (0<inner<outer and outer-inner>grid and outer<=min(x,y,w-x,h-y)):
            raise ValueError('Terminal outside board or annular ring too small: ' + ref)
        rings=[]
        contacts[net]=[]
        joint=solder if net in ('VM','GND') else motor_solder
        for layer,z in DEPTH.items():
            tied=(layer==1 and joint in ('top','both')) or (layer==2 and joint in ('bottom','both'))
            label=net if tied else f'{ref}:layer{layer}'
            rings.append((label,z))
            joined=False
            for u in range(math.floor((x-outer)/grid),math.ceil((x+outer)/grid)):
                for v in range(math.floor((y-outer)/grid),math.ceil((y+outer)/grid)):
                    radius=math.hypot((u+.5)*grid-x,(v+.5)*grid-y)
                    key=(net,layer,u,v)
                    if radius>outer:
                        continue
                    if radius<inner:
                        cells.pop(key,None)
                        continue
                    if key in cells:
                        joined=True
                    if cells.get(key) is not None:
                        raise ValueError('Overlapping wire terminals')
                    cells[key]=label if radius<inner+grid else None
            if joined:
                contacts[net].append(layer)
        for (a,z0),(b,z1) in zip(rings,rings[1:]):
            holes.append((net,a,b,rho*(z1-z0)/(math.pi*drill*plate)))

    def pad(ref, net, label, dx, dy, width, height):
        x0,y0=transform(pos[ref],dx-width/2,dy-height/2)
        x1,y1=transform(pos[ref],dx+width/2,dy+height/2)
        rect(net,1,min(x0,x1),min(y0,y1),max(x0,x1),max(y0,y1),label)
        if net.startswith('M'):
            motor_limit[net]=min(motor_limit.get(net,h),y0,y1)

    for c in CHANNELS:
        for i,ref in enumerate(QREF[c],1):
            src,drain=mos_nets(i,c)
            for dx in (-1.905,-.635,.635):
                pad(ref,src,ref+'S',dx,-3,.7,1.27)
            pad(ref,drain,ref+'D',0,.39,4.9,4.5)
            for dx in (-1.905,-.635,.635,1.905):
                pad(ref,drain,ref+'D',dx,3,.7,1)
        pad(SHUNT[c],'IS_'+c,'SHUNT_IN_'+c,-4.5,0,3.3,5.5)
        pad(SHUNT[c],'GND','SHUNT_OUT_'+c,4.5,0,3.3,5.5)

    for idx,(key,label) in enumerate(cells.items()):
        cells[key]=labels.setdefault(label,idx) if label else idx
    # Each cardinal link crossing a straight cut carries (Va-Vb)/Rsquare.
    # Also retain flux through the circumference just outside the input lands.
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
            cx,cy,radius=points[net]
            if net in motor_limit:
                if axis==1 and cy+radius<j*grid<motor_limit[net]:
                    cuts[net][(axis,j)].append((layer,a,b))
                continue
            cuts[net][(axis,(i,j)[axis])].append((layer,a,b))
            ra=math.hypot((u+.5)*grid-cx,(v+.5)*grid-cy)
            rb=math.hypot((i+.5)*grid-cx,(j+.5)*grid-cy)
            if (ra<=radius)!=(rb<=radius):
                rims[net].append((layer,a,b) if ra<rb else (layer,b,a))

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
    return dict(count=len(cells),labels=labels,edges=edges,contacts=contacts,
                cuts=cuts,rims=rims,points=points,
                vias=via_data,square=square,grid=grid)


def cuts_info(m,v):
    result={}
    for net,planes in m['cuts'].items():
        cx,cy,radius=m['points'][net]
        info={}
        for k,idx in planes:
            x=idx*m['grid']
            origin=(cx,cy)[k]
            if abs(x-origin)<=radius:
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
                info[key]=dict(at_mm=round(x,5),current_60A_each_A=round(total*60,4),
                               width_mm_by_layer=layer_width,effective_mm=round(eff,5),
                               signed_layer_A={str(z):round(60*sum(f for f,e in zip(currents,links)
                                                        if e[0]==z),4) for z in DEPTH})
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
    a,b=mat[:,0].astype(int),mat[:,1].astype(int)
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
        amps=60*abs(float(v[i]-v[j]))/r
        if net not in maxima or maxima[net]['A']<amps:
            maxima[net]=dict(A=amps,x=x,y=y,start_mm=z0,end_mm=z1)
    barrels={k[9:]:[60*float((v[i]-v[j])/r) for i,j,r in rows]
             for k,rows in parts.items() if k.startswith('terminal_')}
    layers={}
    for net,links in m['rims'].items():
        amps={str(l):60*sum(float(v[i]-v[j])/m['square'] for layer,i,j in links if layer==l)
              for l in DEPTH}
        if abs(abs(sum(amps.values()))-120)>1e-5:
            raise RuntimeError('Unexpected input pad boundary flux')
        layers[net]=amps
    sections=cuts_info(m,v)
    return dict(channel_drop_60A_each_mV={c:60*r for c,r in paths.items()},
                channel_drop_30A_each_mV={c:30*r for c,r in paths.items()},
                board_loss_30A_each_W=.9*total,board_loss_60A_each_W=3.6*total,
                board_cycle_mean_W=.945*total,
                board_loss_by_element_60A_each_W={k:3.6*r for k,r in contrib.items()},
                device_currents_60A_each_A={k:60*i for k,i in fractions.items()},
                terminal_barrel_top_to_bottom_60A_each_A=barrels,
                input_land_outward_by_layer_60A_each_A=layers,
                via_segment_max_60A_each=maxima,
                bus_cross_sections={k:z for k,z in sections.items() if k in ('VM','GND')},
                phase_cross_sections={k:z for k,z in sections.items() if k.startswith('M')},
                max_KCL_residual_A=residual)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--eda',type=Path,default=HERE.parent/'eda')
    p.add_argument('--grid',type=float,default=.25)
    p.add_argument('--copper',type=float,default=35)
    p.add_argument('--plate',type=float,default=20)
    p.add_argument('--temp',type=float,default=20)
    p.add_argument('--fet',type=float,default=2.2)
    p.add_argument('--solder',choices=['top','bottom','both'],default='both',
                   help='Ideal external connection at common supply pair J2/J3')
    p.add_argument('--motor-solder',choices=['top','bottom','both'],default='both')
    p.add_argument('--annuli',action='store_true',help='Include small-via copper discs')
    p.add_argument('--save',type=Path)
    args=p.parse_args()
    if not (.1<=args.grid<=.5 and min(args.copper,args.plate,args.fet)>0 and -40<=args.temp<=160):
        p.error('Check mesh or physical parameters.')
    geom=geometry(args.eda)
    sig=sha256(json.dumps(geom,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    m=mesh(geom,args.grid,args.copper,args.plate,args.temp,args.solder,args.motor_solder,args.annuli)
    result=dict(scope='Equal currents forced in A and B, fixed copper only, no thermal model or current rating.',
                geometry_sha256=sig,grid_mm=args.grid,copper_um=args.copper,board_mm=geom['size'],
                layer_depths_mm=DEPTH,hole_plating_um=args.plate,copper_C=args.temp,
                fet_mohm=args.fet,terminals=WIRE,input_layer_contacts=m['contacts'],solder=args.solder,
                motor_solder=args.motor_solder,include_via_discs=args.annuli)
    for state in ('11','00','10','01'):
        result['PH'+state]=solve(m,state,args.fet)
    text=json.dumps(result,indent=2,allow_nan=False)
    if args.save:
        args.save.write_bytes((text+'\n').encode('utf8'))
    print(text)


if __name__=='__main__':
    main()
