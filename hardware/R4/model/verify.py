"""Check all published R4 numerical results and optionally repeat the solves."""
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
    if (len(d['terminals'])!=16 or len(d['fixed_copper_layers_at_lands'])!=16
            or any(set(v)!=set(shared.DEPTH) for v in d['fixed_copper_layers_at_lands'].values())):
        raise ValueError(f'{case}: incomplete connector layer coverage')
    if run:
        m=shared.mesh(geom,d['grid_mm'],d['copper_um'],d['hole_plating_um'],d['copper_C'],
                      d['solder'],d['motor_solder'],d['include_via_discs'],d['lead_mohm_each'])
    for state in ('11','00','10','01'):
        label=case+' PH'+state
        result=d['PH'+state]
        if not 0<=result['max_KCL_residual_A']<1e-8:
            raise ValueError(label+' current residual')
        loss=result['board_loss_60A_each_W']
        close(loss,sum(result['board_loss_by_element_60A_each_W'].values()),label)
        close(loss,.06*sum(result['channel_drop_60A_each_mV'].values()),label)
        close(loss,4*result['board_loss_30A_each_W'],label)
        close(result['board_cycle_mean_W'],(59*loss/4+loss)/60,label)
        currents=result['pin_currents_into_pcb_60A_each_A']
        expected={'VM':120,'GND':-120}
        for channel,bit in zip('AB',state):
            expected['M1_'+channel]=-60 if bit=='1' else 60
            expected['M2_'+channel]=-expected['M1_'+channel]
        for net,total in expected.items():
            pins={k for k,land in d['terminals'].items() if land['net']==net}
            if set(currents[net])!=pins or any(i*total<=0 for i in currents[net].values()):
                raise ValueError(label+' pin count or polarity at '+net)
            close(sum(currents[net].values()),total,label)
        if run:
            actual=shared.solve(m,state,d['fet_mohm'])
            close(actual['board_loss_60A_each_W'],loss,label)
            for channel in 'AB':
                close(actual['channel_drop_60A_each_mV'][channel],
                      result['channel_drop_60A_each_mV'][channel],label)
            for net,pins in currents.items():
                for tag,value in pins.items():
                    close(actual['pin_currents_into_pcb_60A_each_A'][net][tag],value,label)
    print(f'{case} OK (4 combinations)')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--eda',type=Path,default=ROOT.parent/'eda')
    parser.add_argument('--rerun',action='store_true',help='Also solve each case again')
    args=parser.parse_args()
    geom=shared.geometry(args.eda)
    sig=sha256(json.dumps(geom,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    for case in CASES:
        check(ROOT/(case+'.json'),geom,sig,args.rerun)
    mode='recomputed and checked' if args.rerun else 'checked'
    print(f'28 cases {mode}. Geometry {sig[:12]}')
