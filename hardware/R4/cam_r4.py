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
    """Check R4 layer artwork, placement and probe net names independently of DRC."""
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
        if ref=='J2':
            # Ref is the housing centre. Mid is the centre of the eight solder pins.
            check(abs(float(row['Ref X'].removesuffix('mm'))-x)<.002 and
                  abs(float(row['Ref Y'].removesuffix('mm'))-y)<.002, 'J2 body centre')
            y-=6.25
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
              [(min(a),max(a)) for a in zip(*coords)]==[(0,8800000),(0,9950000)],'outline')
        drills={}
        for name,count in [('NPTH_Through',4),('PTH_Through_Via',811),('PTH_Through',811+16+2*8+4*2)]:
            d=z.read('Drill_'+name+'.DRL')
            drills[name]=sum(line.startswith(b'X') for line in d.splitlines())
            check(drills[name]==count,name)
        probe=json.loads(z.read('FlyingProbeTesting.json'))
        check(probe['lengthUnit']=='mil','probe units')
        spec=json.loads((root/'design.json').read_bytes())
        nets={p['ref']+'_'+n:net for p in spec['parts'] for n,net in p['nets'].items()}
        rows=probe['pins']['rows']
        check({p[1] for p in rows}==set(nets) and all(nets[p[1]]==p[6] for p in rows),'probe nets')
        points={(p[1],p[2],p[3]) for p in rows}
        check(len(points)==358,'physical probe points')
        pads=json.loads((root/'eda/pads.json').read_bytes())['out']
        for ref,ps in pads.items():
            for n,net,x,y,*_ in ps:
                check(any(pin==ref+'_'+n and abs(a*.0254-x)<.002 and abs(b*.0254-y)<.002
                          for pin,a,b in points),ref+'.'+n+' position')
        return dict(copper=layers,outline_mm=[88,99.5],drills=drills,
                    placed=len(parts),uniquePadLocations=len(points),
                    logicalPins=len(nets),distinctNets=len(set(nets.values())),
                    probeRecords=len(rows))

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
      'gerber-review.zip':"return await read(await M.getGerberFile('DRV8701E-Dual-R4',false,'mm'));",
      'positions.tsv':"return await read(await M.getPickAndPlaceFile('DRV8701E-Dual-R4','csv','mm'));",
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
