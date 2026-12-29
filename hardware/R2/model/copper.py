"""Fixed-fill DC screening for one bridge. Uses the R1 contact assumptions.
Requires Python, NumPy and SciPy. Results are not a thermal or ampacity rating.
"""
from argparse import ArgumentParser
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import spsolve

HERE = Path(__file__).resolve().parent
NETS = {'VM', 'GND', 'IS', 'M1', 'M2'}


def transform(origin, x, y):
    ox, oy, angle = origin
    if angle % 90:
        raise ValueError('Only principal orientations are supported')
    for _ in range(int(angle/90) % 4):
        x, y = -y, x
    return ox + x, oy + y


def read_geometry(eda):
    sys.path.insert(0, str(eda.resolve()))
    from layout import local
    from power import plan
    relevant = {'R1', 'J2', 'J3', 'J4', 'J5'} | {f'Q{i}' for i in range(1, 9)}
    layout = {k: v for k, v in local().items() if k in relevant}
    power = {k: [row for row in items if row[0].endswith('_A') and row[0][:-2] in NETS]
             for k, items in plan().items() if k in ('fills', 'vias')}
    signature = json.dumps({**power, 'pads':layout}, sort_keys=True, separators=(',', ':'))
    return layout, power, sha256(signature.encode()).hexdigest()


def mesh(layout, power, pitch, um, plate, temp, inner2=1.26):
    # All resistance values in milliohms. Thicknesses and plating in micrometres.
    rho = 17.24 * (1 + 0.00393 * (temp - 20))
    square = rho / um
    depth = {1:0, 15:.285, 16:inner2, 2:1.6}
    cells, labels, edges = {}, {}, defaultdict(list)
    cuts = defaultdict(lambda: defaultdict(list))
    terminals, electrodes, via_points, contacts = {}, defaultdict(list), [], {}

    def fill(net, layer, x0, y0, x1, y1, label=None):
        if layer not in depth:
            raise ValueError('Adapt the layer depths for the actual stackup.')
        for u in range(round(x0 / pitch), round(x1 / pitch)):
            for v in range(round(y0 / pitch), round(y1 / pitch)):
                key = (net, layer, u, v)
                if label is not None and cells.get(key) not in (None, label):
                    raise RuntimeError(f'Coincident contacts {key}')
                cells[key] = label

    def pad(ref, net, label, x, y, width, height):
        x0, y0 = transform(layout[ref], x-width/2, y-height/2)
        x1, y1 = transform(layout[ref], x+width/2, y+height/2)
        fill(net, 1, min(x0,x1), min(y0,y1), max(x0,x1), max(y0,y1), label)
        if net in ('M1','M2'):
            electrodes[net].extend([(x0,y0),(x1,y1)])

    for name, layer, x0, y0, x1, y1 in power['fills']:
        fill(name[:-2], layer, x0, y0, x1, y1)
    # Six ideal point contacts per terminal. Motor resistance is excluded.
    for j, net, name in [('J2', 'VM', '+'), ('J3', 'GND', '-'),
                         ('J4', 'M1', 'load'), ('J5', 'M2', 'load')]:
        contact = defaultdict(int)
        terminals[net] = []
        for dx in (-6.55, 6.55):
            for dy in (-6.4, 0, 6.4):
                x, y = transform(layout[j], dx, dy)
                terminals[net].extend([transform(layout[j],dx-1.75,dy-2.05),
                                       transform(layout[j],dx+1.75,dy+2.05)])
                for layer in depth:
                    key = (net, layer, math.floor(x/pitch), math.floor(y/pitch))
                    if key in cells:
                        cells[key] = name
                        contact[layer] += 1
        contacts[net] = dict(contact)
    for i in range(1, 9):
        ref = f'Q{i}'
        phase = 'M1' if i < 5 else 'M2'
        src, drain = (phase, 'VM') if i in (1, 2, 5, 6) else ('IS', phase)
        for dx in (-1.905, -0.635, 0.635):
            pad(ref,src,ref+'S',dx,-3,.7,1.27)
        pad(ref,drain,ref+'D',0,.39,4.9,4.5)
        for dx in (-1.905, -.635, .635, 1.905):
            pad(ref,drain,ref+'D',dx,3,.7,1)
    for dx,net in [(-4.5,'IS'),(4.5,'GND')]:
        pad('R1',net,net,dx,0,3.3,5.5)

    for idx, (key, label) in enumerate(cells.items()):
        cells[key] = labels.setdefault(label, idx) if label else idx
    for (net, layer, i, j), a in cells.items():
        for k,(x, y) in enumerate([(i+1,j),(i,j+1)]):
            b = cells.get((net,layer,x,y))
            if b is not None and a != b:
                edges[net].append((a,b,square))
                if net in electrodes:
                    cuts[net][(k,(x,y)[k])].append((layer,a,b))
    for name, x, y, drill, _ in power['vias']:
        nodes = []
        for layer, z in depth.items():
            key = name[:-2],layer,math.floor(x/pitch),math.floor(y/pitch)
            if key in cells:
                nodes.append((z,cells[key]))
        for (z1,a),(z2,b) in zip(nodes,nodes[1:]):
            if a != b:
                edges['barrel'].append((a,b,rho*(z2-z1)/(math.pi*drill*plate)))
                via_points.append((name,x,y,z1,z2))
    edges['shunt'].append((labels['IS'],labels['GND'],1.0))
    return len(cells),labels,edges,contacts,cuts,terminals,electrodes,via_points,square


def slices(cuts, terminals, electrodes, v, square, pitch):
    # Exclude pin and semiconductor footprints. Only evaluate planes separating
    # the complete motor terminal from both switches with the full current.
    result = {}
    for net,planes in cuts.items():
        items = []
        for (k,idx),links in planes.items():
            x = idx*pitch
            left = [p[k] for p in electrodes[net]]
            right = [p[k] for p in terminals[net]]
            if not (max(left)<x<min(right) or max(right)<x<min(left)):
                continue
            flux = np.asarray([(v[a]-v[b])/square for l,a,b in links])
            if abs(abs(flux.sum())-1)>1e-5:
                continue
            # Sum of equal-thickness physical widths; not a single layer width.
            widths = {str(layer):round(pitch*sum(l==layer for l,_,_ in links),4)
                      for layer in sorted({l for l,_,_ in links})}
            items.append(dict(axis='xy'[k],at_mm=round(x,4),layer_width_mm=widths,
                              summed_mm=round(pitch*len(links),4),
                              effective_mm=round(float(pitch*flux.sum()**2/(flux@flux)),4)))
        result[net]=dict(samples=len(items))
        if items:
            result[net].update(min_width=min(items,key=lambda i:i['summed_mm']),
                               min_effective=min(items,key=lambda i:i['effective_mm']))
    return result


def solve(model, active, fet, pitch):
    count,labels,copper,contacts,cuts,terminals,electrodes,via_points,square=model
    banks={f'Q{i}':[(labels[f'Q{i}D'],labels[f'Q{i}S'],fet)] for i in active}
    parts={**copper,**banks}
    mat=np.asarray([e for rows in parts.values() for e in rows])
    a,b=mat[:,0].astype(int),mat[:,1].astype(int)
    g=1/mat[:,2]
    ground,feed=labels['-'],labels['+']
    # Remove isolated islands and unused cells of ideal equipotential electrodes.
    lap=coo_matrix((np.r_[g,g,-g,-g],(np.r_[a,b,a,b],np.r_[a,b,b,a])),
                   shape=(count,count)).tocsr()
    _,components=connected_components(lap,directed=False)
    mask=components==components[ground]
    if not mask[feed]:
        raise RuntimeError('No DC continuity through the active diagonal.')
    mask[ground]=False
    rhs=np.zeros(count)
    rhs[feed]=1
    rhs[ground]=-1
    v=np.zeros(count)
    v[mask]=spsolve(lap[mask][:,mask],rhs[mask])
    residual=float(np.max(np.abs(rhs-lap@v)))
    if not residual<1.e-8:
        raise RuntimeError('KCL residual too large')
    contrib,start={},0
    power=(v[a]-v[b])**2*g
    for tag,rows in parts.items():
        contrib[tag]=float(power[start:start+len(rows)].sum())
        start+=len(rows)
    if abs(sum(contrib.values())-v[feed])>1e-6:
        raise RuntimeError('Power balance failed')
    fractions={k:float((v[i]-v[j])/r) for k,[(i,j,r)] in banks.items()}
    if any(abs(sum(pair)-1)>1.e-6 for pair in (list(fractions.values())[:2],
                                              list(fractions.values())[2:])):
        raise RuntimeError('Parallel currents do not sum to 1 A')
    worst={}
    for (net,x,y,z1,z2),(i,j,r) in zip(via_points,copper['barrel']):
        amps=60*abs(float(v[i]-v[j]))/r
        if net not in worst or worst[net]['A']<amps:
            worst[net]=dict(A=amps,x=x,y=y,start_mm=z1,end_mm=z2)
    r=float(v[feed])
    return dict(path_mohm=r,copper_and_vias_mohm=sum(contrib[k] for k in copper if k!='shunt'),
                contributions_mohm=contrib,loss_30A_W=.9*r,loss_60A_W=3.6*r,
                cycle_mean_W=.945*r,drop_60A_mV=60*r,
                device_currents_60A_A={k:60*i for k,i in fractions.items()},
                via_segment_max_60A=worst,
                phase_cross_sections=slices(cuts,terminals,electrodes,v,square,pitch),
                max_KCL_residual_A=residual)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--eda',type=Path,default=HERE.parent/'eda')
    parser.add_argument('--grid',type=float,default=.25,help='mesh pitch in mm')
    parser.add_argument('--copper',type=float,default=35,help='copper foil in um')
    parser.add_argument('--plate',type=float,default=20,help='hole wall in um')
    parser.add_argument('--temp',type=float,default=20,help='copper deg C')
    parser.add_argument('--fet',type=float,default=2.2,help='each MOSFET in mOhm')
    parser.add_argument('--inner2',type=float,default=1.26,help='second inner-layer depth, 1.30 to replicate original R1')
    parser.add_argument('--save',type=Path)
    args=parser.parse_args()
    if not (.1<=args.grid<=.5 and min(args.copper,args.plate,args.fet)>0 and -40<=args.temp<=160 and .285<args.inner2<1.6):
        parser.error('Check mesh or physical parameters.')
    layout,power,sig=read_geometry(args.eda)
    model=mesh(layout,power,args.grid,args.copper,args.plate,args.temp,args.inner2)
    results=dict(scope='A, fixed rectangles and vias only; DC screening, no thermal or ampacity rating.',
                 geometry_sha256=sig,grid_mm=args.grid,copper_um=args.copper,
                 layer_depths_mm={'1':0,'15':.285,'16':args.inner2,'2':1.6},
                 hole_plating_um=args.plate,copper_C=args.temp,fet_mohm=args.fet,
                 terminal_contacts_by_layer=model[3])
    for ph,active in [(1,(1,2,7,8)),(0,(5,6,3,4))]:
        results[f'PH{ph}']=solve(model,active,args.fet,args.grid)
    text=json.dumps(results,indent=2,allow_nan=False)
    if args.save:
        args.save.write_bytes((text+'\n').encode('utf8'))
    print(text)


if __name__=='__main__':
    main()
