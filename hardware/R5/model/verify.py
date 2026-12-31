"""Check all published R5 numerical results and optionally repeat the solves."""
import argparse
import json
import math
from hashlib import sha256
from pathlib import Path

import shared


ROOT=Path(__file__).resolve().parent
CASES={
    'final': {},
    'lead': {'lead_mohm_each':.1},
    'hot': {'copper_C':80,'fet_mohm':3.3},
    'top': {'solder':'top','motor_solder':'top'},
    'bottom': {'solder':'bottom','motor_solder':'bottom'},
    'annuli': {'include_via_discs':True},
    'fine': {'grid_mm':.2}
}
DEFAULTS=dict(grid_mm=.25,copper_um=35,hole_plating_um=20,copper_C=20,
              solder='both',motor_solder='both',include_via_discs=False,
              lead_mohm_each=0.,fet_mohm=2.2,shunt_mohm_each=1.)


def close(actual,expected,label):
    if not math.isclose(actual,expected,rel_tol=1e-6,abs_tol=1e-6):
        raise ValueError(f'{label}: {actual} differs from {expected}')


def check(path,geom,sig,run):
    d=json.loads(path.read_bytes())
    case=path.stem
    config={**DEFAULTS,**CASES[case]}
    if d['geometry_sha256']!=sig or d['board_mm']!=geom['size']:
        raise ValueError(f'{case}: geometry changed')
    if d['terminals']!=geom['terminals'] or any(d[k]!=v for k,v in config.items()):
        raise ValueError(f'{case}: terminal or physical parameters changed')
    if (len(d['terminals'])!=sum(shared.PINS_PER_NET.values())
            or set(d['fixed_copper_layers_at_lands'])!=set(d['terminals'])
            or any(set(v)!=set(shared.DEPTH) for v in d['fixed_copper_layers_at_lands'].values())):
        raise ValueError(f'{case}: incomplete connector layer coverage')
    if (d['fixed_copper_regions']!=len(geom['fills'])
            or d['power_via_records']!=len(geom['vias'])
            or d['smd_power_electrodes']!=len(geom['electrodes'])
            or d['example_A_per_channel']!=10
            or d['layer_depths_mm']!={str(z):v for z,v in shared.DEPTH.items()}):
        raise ValueError(f'{case}: geometry counts, example current or layer depths changed')
    if run:
        m=shared.mesh(geom,d['grid_mm'],d['copper_um'],d['hole_plating_um'],d['copper_C'],
                      d['solder'],d['motor_solder'],d['include_via_discs'],d['lead_mohm_each'])
    for state in ('11','00','10','01'):
        label=case+' PH'+state
        result=d['PH'+state]
        if not 0<=result['max_KCL_residual_A']<1e-8:
            raise ValueError(label+' current residual')
        loss=result['board_loss_10A_each_W']
        close(loss,sum(result['board_loss_by_element_10A_each_W'].values()),label)
        close(loss,.01*sum(result['channel_drop_10A_each_mV'].values()),label)
        close(result['input_loss_W'],sum(result['input_loss_breakdown'].values()),label)
        close(result['input_loss_W'],.4*result['input_effective_mohm'],label)
        close(result['input_loss_W'],.02*result['input_mean_drop_mV'],label)
        close(result['input_loss_breakdown']['leads_W'],.8*d['lead_mohm_each'],label)
        for c,bit in zip('AB',state):
            close(result['channel_effective_mohm'][c]*10,result['channel_drop_10A_each_mV'][c],label)
            currents=result['device_currents_10A_each_A']
            for offset in ((0,6) if bit=='1' else (4,2)):
                pair=[currents[q] for q in shared.QREF[c][offset:offset+2]]
                if min(pair)<=0:
                    raise ValueError(label+' missing device current')
                close(sum(pair),10,label+' parallel MOSFETs')
        losses=result['board_loss_by_element_10A_each_W']
        supply=result['input_loss_breakdown']
        if not 0<result['input_loss_W']<loss or not 0<supply['via_W']<=losses['via']:
            raise ValueError(label+' supply contribution')
        for net in ('VM','GND'):
            close(losses[net],supply[net+'_W'],label+' '+net)
        close(supply['barrels_W'],sum(z for k,z in losses.items() if k.startswith('terminal_J2.')),label)
        currents=result['pin_currents_into_pcb_10A_each_A']
        expected={'VM':20,'GND':-20}
        for channel,bit in zip('AB',state):
            expected['M1_'+channel]=-10 if bit=='1' else 10
            expected['M2_'+channel]=-expected['M1_'+channel]
        for net,total in expected.items():
            pins={k for k,land in d['terminals'].items() if land['net']==net}
            if set(currents[net])!=pins or any(i*total<=0 for i in currents[net].values()):
                raise ValueError(label+' pin count or polarity at '+net)
            close(sum(currents[net].values()),total,label)
        for net in ('VM','GND'):
            flux=result['input_land_outward_by_layer_10A_each_A'][net]
            close(sum(flux.values()),expected[net],label+' '+net+' input flux')
            tag,=currents[net]
            barrels=result['terminal_barrel_top_to_bottom_10A_each_A'][tag]
            zs=list(shared.DEPTH.values())
            rho=17.24*(1+.00393*(d['copper_C']-20))
            if len(barrels)!=len(zs)-1:
                raise ValueError(label+' missing barrel section')
            section_loss=sum(amps**2*rho*(z1-z0) for amps,z0,z1 in zip(barrels,zs,zs[1:]))
            section_loss/=(1000*math.pi*d['terminals'][tag]['hole']*d['hole_plating_um'])
            close(section_loss,result['board_loss_by_element_10A_each_W']['terminal_'+tag],
                  label+' '+tag+' barrel loss')
        if run:
            actual=shared.solve(m,state,d['fet_mohm'])
            close(actual['board_loss_10A_each_W'],loss,label)
            for member,value in actual['input_loss_breakdown'].items():
                close(value,result['input_loss_breakdown'][member],label+' '+member)
            for channel in 'AB':
                close(actual['channel_drop_10A_each_mV'][channel],
                      result['channel_drop_10A_each_mV'][channel],label)
            for net,pins in currents.items():
                for tag,value in pins.items():
                    close(actual['pin_currents_into_pcb_10A_each_A'][net][tag],value,label)
                    for a,b in zip(actual['terminal_barrel_top_to_bottom_10A_each_A'][tag],
                                   result['terminal_barrel_top_to_bottom_10A_each_A'][tag],strict=True):
                        close(a,b,label+' '+tag+' barrel current')
                if net in ('VM','GND'):
                    for layer,amps in actual['input_land_outward_by_layer_10A_each_A'][net].items():
                        close(amps,result['input_land_outward_by_layer_10A_each_A'][net][layer],label)
    print(f'{case} OK (4 combinations)', flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--eda',type=Path,default=ROOT.parent/'eda')
    parser.add_argument('--cam',type=Path)
    parser.add_argument('--rerun',action='store_true',help='Also solve each case again')
    args=parser.parse_args()
    geom=shared.geometry(args.eda,args.cam)
    sig=sha256(json.dumps(geom,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    for case in CASES:
        check(ROOT/(case+'.json'),geom,sig,args.rerun)
    mode='recomputed and checked' if args.rerun else 'checked'
    print(f'28 cases {mode}. Geometry {sig[:12]}')
