"""Complete missing physical records on a detached copy of the R1 4.1.140 PCB.
Use native mil as observed in 4.1.140 files and require independent getStackup verification.
"""
from pathlib import Path
import json

def encode(data):
    return json.dumps(data,ensure_ascii=False,separators=(',',':'))

def patch(pcb_path):
    p=Path(pcb_path)
    lines=p.read_text('utf-8').splitlines()
    head=None
    records={}
    maxTicket=0
    for i,line in enumerate(lines):
        if not line: continue
        a,b=line.split('||',1)
        hdr=json.loads(a)
        data=json.loads(b.removesuffix('|')) if len(b)>1 else None
        kind=hdr['type']
        if kind=='DOCHEAD':
            head=data['docType']
        if head!='PCB':continue
        maxTicket=max(maxTicket,hdr['ticket'])
        if kind in ('LAYER','LAYER_PHYS'):
            key=tuple(json.loads(hdr['id']))
            records[key]=(i,hdr,data)
    if head!='PCB': raise ValueError('PCB must be final stream')
    if {num for (kind,num),(_,_,v) in records.items() if kind=='LAYER' and v and v['use'] and v['layerType'] in {'TOP','BOTTOM','SIGNAL'}}!={1,2,15,16}:
        raise ValueError('Not the R1 logical layer configuration')
    if any(('LAYER_PHYS',k) in records for k in (15,16,362,363)) or ('LAYER',362) in records:
        raise ValueError('Physical records already exist')
    _,_,base=records['LAYER',361]
    _,_,orig=records['LAYER_PHYS',361]
    if base['layerType']!='SUBSTRATE' or orig['thickness']!=59.449:raise ValueError('Unknown dielectric')
    if abs(records['LAYER_PHYS',1][2]['thickness']-1.378)>=0.002:raise ValueError('Unknown copper thickness')
    def add(kind,num,v):
        nonlocal maxTicket
        key=(kind,num)
        if key in records:
            i,h,_=records[key]
        else:
            maxTicket+=1
            i=len(lines)
            h=dict(type=kind,ticket=maxTicket,id=encode(key))
            lines.append('')
        lines[i]=encode(h)+'||'+encode(v)+'|'
    for num in (362,363):
        add('LAYER',num,dict(base,layerId=num,layerName='Dielectric'+str(num-360)))
    for num,z,mm in [(361,1001,0.25),(15,2000,0.035),(362,2001,0.94),(16,3000,0.035),(363,3001,0.25)]:
        ref=orig if num>360 else records['LAYER_PHYS',2][2]
        add('LAYER_PHYS',num,dict(ref,zIndex=z,thickness=round(mm/0.0254,3)))
    p.write_bytes(('\n'.join(lines)+'\n').encode('utf-8'))

