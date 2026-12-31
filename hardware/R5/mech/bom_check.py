"""Compare R5 shopping list with embedded schematic and PCB libraries."""
import csv
import json
from pathlib import Path
from argparse import ArgumentParser


def read_parts(path):
    records = {}
    doc = uid = None
    for line in path.read_bytes().splitlines():
        if not line:
            continue
        h,b = line.split(b'||',1)
        h = json.loads(h)
        t = h['type']
        b = b.removesuffix(b'|')
        if t=='DOCHEAD':
            h = json.loads(b)
            doc,uid = h['docType'],h['uuid']
        elif ((doc in ('DEVICE','FOOTPRINT') and t=='META') or
              (doc in ('PCB','SCH_PAGE') and t in ('ATTR','COMPONENT'))):
            key=doc,uid,t,h.get('id')
            if b:
                records[key] = json.loads(b)
            else:
                records.pop(key,None)
    parts,footprints,attrs,placed = {},{},{},set()
    for (doc,uid,t,i),v in records.items():
        if doc=='DEVICE':
            parts[uid]=v['attributes']
        elif doc=='FOOTPRINT':
            footprints[uid]=v['title']
        elif t=='ATTR':
            attrs.setdefault(v['parentId'],{})[v['key']]=v['value']
        elif t=='COMPONENT':
            placed.add(i)
    result={}
    for i in sorted(placed):
        a=attrs.get(i,{})
        name=a.get('Designator')
        if not name and not a.get('Device'):
            continue
        if not name or name in result:
            raise ValueError('Missing or duplicate reference '+str(name))
        d=parts[a['Device']]
        f=footprints[a.get('Footprint') or d['Footprint']]
        result[name]=(d['Supplier Part'],d.get('Manufacturer Part'),f)
    return result


def check(project,bom):
    pcb=read_parts(project/'pcb'/'PCB1.epcb2')
    sch=read_parts(project/'sch'/'Schematic1'/'P1.esch2')
    if pcb!=sch:
        raise ValueError('Part mismatches '+str([ref for ref in set(pcb)|set(sch) if pcb.get(ref)!=sch.get(ref)]))
    seen=set()
    product_codes=set()
    terminal_rows={}
    unlisted=[]
    with bom.open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            refs=row['位号'].split()
            code=row['立创编号']
            if len(refs)!=int(row['数量']) or code in product_codes:
                raise ValueError('Check quantities and duplicate product code '+code)
            product_codes.add(code)
            for ref in refs:
                if ref in seen or ref not in pcb:
                    raise ValueError('Unknown or duplicate '+ref)
                seen.add(ref)
                actual,mpn,footprint=pcb[ref]
                if actual!=code or (mpn and row['厂商型号或库名']!=mpn):
                    raise ValueError('Wrong supplier code or manufacturer Part for '+ref)
                if not mpn:
                    unlisted.append(ref)
                if ref in ('J2','J4','J14'):
                    if footprint!=row['封装']:
                        raise ValueError('Custom terminal footprint differs for '+ref)
                    terminal_rows[ref]=dict(code=code,mpn=mpn,footprint=footprint)
    if seen!=set(pcb) or len(seen)!=89 or len(product_codes)!=17 or len(terminal_rows)!=3:
        raise ValueError('Incomplete R5 bill of materials')
    if terminal_rows['J2']!=dict(code='C428722',mpn='XT60PW-F30.G.Y',footprint='R5_XT60PW-F30_P7.20_H2.95'):
        raise ValueError('R5-specific XT60 footprint missing')
    return dict(incoming_verification='C428722 is a search reference. Check AMASS XT60PW-F30.G.Y variant and dimensions before use.',
                references=len(seen),supplier_codes=len(product_codes),schematic_matches_pcb=True,
                manufacturer_part_not_in_embedded_library=sorted(unlisted),
                custom_terminals=terminal_rows)


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('project',type=Path)
    ap.add_argument('bom',type=Path)
    args=ap.parse_args()
    print(json.dumps(check(args.project,args.bom),indent=2))
