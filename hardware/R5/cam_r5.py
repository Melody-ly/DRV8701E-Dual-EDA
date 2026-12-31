"""Export local review files through JLCEDA Pro from an already-verified PCB tab."""
import base64
import csv
from io import StringIO
from zipfile import ZipFile
from pathlib import Path
import hashlib
import json
import re


def verify_exports(folder):
    """Check R5 layer artwork, placement and probe net names independently of DRC."""
    folder=Path(folder)
    layout=json.loads((Path(__file__).resolve().parent/'eda/layout.json').read_bytes())
    root=Path(__file__).resolve().parent
    def check(ok,what):
        if not ok:raise ValueError('CAM check: '+what)
    with (folder/'positions.tsv').open(encoding='utf-8-sig',newline='') as f:
        parts=list(csv.DictReader(f,delimiter='\t'))
    check(len(parts)==89 and {row['Designator'] for row in parts}==set(layout['pos']),'positions')
    for row in parts:
        ref=row['Designator']
        x,y,r=layout['pos'][ref]
        check(row['Layer']=='T' and abs(float(row['Mid X'].removesuffix('mm'))-x)<.002
              and abs(float(row['Mid Y'].removesuffix('mm'))-y)<.002
              and abs((float(row['Rotation'])-r+180)%360-180)<.01,ref+' position')
    with ZipFile(folder/'gerber-review.zip') as z:
        if z.testzip() is not None:raise ValueError('Gerber ZIP failed CRC')
        layers={}
        for ext in ['GTL','G1','G2','GBL']:
            name,=[n for n in z.namelist() if n.endswith('.'+ext)]
            g=z.read(name)
            check(b'%MOMM*%' in g and b'G36*' in g and g.strip().endswith(b'M02*'),name)
            layers[ext]=dict(filename=name,regions=g.count(b'G36*'))
        outline=z.read('Gerber_BoardOutlineLayer.GKO')
        coords=[(int(x),int(y)) for x,y in re.findall(rb'X(-?\d+)Y(-?\d+)',outline)]
        check(b'%FSLAX45Y45*%' in outline and b'%MOMM*%' in outline and
              [(min(a),max(a)) for a in zip(*coords)]==[(0,8800000),(0,9200000)],'outline')
        drills={}
        for name,count in [('NPTH_Through',4),('PTH_Through_Via',814),('PTH_Through',814+16+2*8+2+2)]:
            d=z.read('Drill_'+name+'.DRL')
            drills[name]=sum(line.startswith(b'X') for line in d.splitlines())
            check(drills[name]==count,name)
        probe=json.loads(z.read('FlyingProbeTesting.json'))
        check(probe['lengthUnit']=='mil','probe units')
        spec=json.loads((root/'design.json').read_bytes())
        nets={p['ref']+'_'+n:net for p in spec['parts'] for n,net in p['nets'].items()}
        records=probe['pins']['rows']
        # EDA assigns synthetic test names to the two blank isolated tabs.
        tabs=[p for p in records if p[1]=='J2_999']
        rows=[p for p in records if p[1]!='J2_999']
        tab_xy=lambda p:(round(p[2]*.0254,3),round(p[3]*.0254,3))
        names={p[6] for p in tabs}
        check(len(tabs)==4 and len(names)==2 and not names.intersection(nets.values())
              and all(re.fullmatch(r'NET_[0-9]+',name) and
                      len({tab_xy(p) for p in tabs if p[6]==name})==1 for name in names)
              and sorted(tab_xy(p) for p in tabs)==[(37.25,90.4)]*2+[(50.75,90.4)]*2,
              'isolated mechanical tabs')
        lines=z.read('Drill_PTH_Through.DRL').decode('ascii').splitlines()
        tools={s.split('C')[0]:float(s.split('C')[1]) for s in lines if s.startswith('T') and 'C' in s}
        slots=set()
        inputs=set()
        for line in lines:
            if line in tools: tool=tools[line]
            if 'G85' in line: slots.add((tool,line))
            elif line.startswith('X') and tool==2.95: inputs.add(line)
        check(slots=={(.85,'X37.25Y90.95G85X37.25Y89.85'),(.85,'X50.75Y90.95G85X50.75Y89.85')}
              and inputs=={'X40.4Y84.4','X47.6Y84.4'},'XT60PW-F30 finished hole pattern')
        check({p[1] for p in rows}==set(nets) and all(nets[p[1]]==p[6] for p in rows),'probe nets')
        points={(p[1],p[2],p[3]) for p in rows}
        check(len(points)==352,'physical probe points')
        pads=json.loads((root/'eda/pads.json').read_bytes())['out']
        for ref,ps in pads.items():
            for n,net,x,y,*_ in ps:
                check(any(pin==ref+'_'+n and abs(a*.0254-x)<.002 and abs(b*.0254-y)<.002
                          for pin,a,b in points),ref+'.'+n+' position')
        return dict(copper=layers,outline_mm=[88,92.0],drills=drills,
                    placed=len(parts),uniquePadLocations=len(points),
                    logicalPins=len(nets),distinctNets=len(set(nets.values())),
                    probeRecords=len(records),electricalProbeRecords=len(rows),isolatedMechanicalSlots=2)

BASE = """
const E=eda.dmt_EditorControl, T=await E.openDocument(__pcb[0].uuid);
if(!T||!await E.activateDocument(T)||!await E.waitForDocumentReady(T))
 throw Error('PCB not available');
const M=eda.pcb_ManufactureData;
const layers=(await eda.pcb_Layer.getStackup()).layers.filter(x=>x.kind==='copper');
if(layers.map(x=>x.layerId).join(',')!=='1,15,16,2')throw Error('Wrong physical layers');
async function read(file){
 if(!file?.size)throw Error('Empty export');
 return await new Promise((ok,fail)=>{
  const r=new FileReader();r.onload=()=>ok(String(r.result).split(',')[1]);r.onerror=fail;r.readAsDataURL(file);
 });
}
"""
def export(invoke,folder):
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=False)
    jobs={
      'gerber-review.zip':"return await read(await M.getGerberFile('DRV8701E-Dual-R5',false,'mm'));",
      'positions.tsv':"return await read(await M.getPickAndPlaceFile('DRV8701E-Dual-R5','csv','mm'));",
      'pcb.png':"""await eda.pcb_Document.zoomToBoardOutline();
        await new Promise(r=>setTimeout(r,750));
        return await read(await E.getCurrentRenderedAreaImage(T));"""
    }
    result={}
    for name,js in jobs.items():
        data=base64.b64decode(invoke(BASE+js),validate=True)
        if name=='positions.tsv':
            content=data.decode('utf-16').strip()
            rows=list(csv.reader(StringIO(content),delimiter='\t'))
            if len(rows)<2 or len(rows[0])<2: raise ValueError('Unknown placement format')
            data=(content+'\n').encode('utf-8-sig')
        (folder/name).write_bytes(data)
        result[name]={'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
        print(name,len(data),flush=True)
    with ZipFile(folder/'gerber-review.zip') as z:
        if z.testzip() is not None:raise ValueError('Gerber ZIP failed CRC')
        files={f.filename:f.file_size for f in z.infolist()}
        print(files,flush=True)
        result['gerber-review.zip']['files']=files
    result['checks']=verify_exports(folder)
    (folder/'manifest.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n','utf8')
    return result
