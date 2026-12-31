"""R5 native import check using a fresh directory and two isolated local sessions."""
import base64, subprocess, shutil, contextlib, tempfile, json, hashlib, math
from pathlib import Path
from cam_r5 import export
if not __debug__:
    raise RuntimeError("Run without Python optimization flags.")
R=Path(__file__).resolve().parent
NAME='DRV8701E-Dual-R5'
REPO=R
def ensure(ok,message):
    if not ok:raise ValueError(message)
def load(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def write(f,obj):
    f.parent.mkdir(exist_ok=True,parents=True)
    f.write_bytes((json.dumps(obj,indent=2,ensure_ascii=False)+'\n').encode('utf8'))
def cli(*args):
    run=subprocess.run(['lceda-pro',*args],capture_output=True,timeout=240)
    r=json.loads(run.stdout)
    if run.returncode or r.get('ok') is not True:
        raise RuntimeError(f"CLI {args[0]} failed: {r.get('error',{}).get('code')} {str(r.get('error',{}).get('message',''))[:190]}")
    return r.get('value')

require=ensure
LAYERS = """
const E=eda.dmt_EditorControl,tab=await E.openDocument(__pcb[0].uuid);
if(!tab||!await E.activateDocument(tab)||!await E.waitForDocumentReady(tab))
  throw Error('PCB is not ready');
const layers=await eda.pcb_Layer.getAllLayers(),stack=await eda.pcb_Layer.getStackup();
return {active:layers.filter(l=>l.type==='SIGNAL' && l.layerStatus===1).map(l=>l.id),
        stack:stack?.layers?.filter(l=>l.kind==='copper').map(l=>l.layerId)??[]};
"""


def check_sch(result, parts):
    count = len(parts)
    pin_count = sum(len(p["nets"]) for p in parts)
    nets = {net for p in parts for net in p["nets"].values()}
    require(result["count"] == count and result["pins"] == result["matched"] == pin_count
            and result["nets"] == len(nets) and result["errors"] == [],
            "原理图器件、料号或引脚网表与设计不符")
    overlap = result["overlap"]
    require(overlap["checkedCount"] == count and overlap["overlaps"] == []
            and overlap["uncheckedComponents"] == [], "原理图器件重叠或检查不完整")
    require(not result['drc'], 'Schematic DRC')
def same_pad(a, b):
    # Positions in mm, orientation in degrees, shape dimensions in native mil.
    return (a[:2] == b[:2] and a[4] == b[4] and a[6] == b[6]
            and all(math.isclose(a[i], b[i], rel_tol=0, abs_tol=0.002) for i in (2, 3))
            and abs((a[5] - b[5] + 180) % 360 - 180) <= 0.001)


def check_pads(result, parts, baseline=None):
    require(result["mismatch"] == [], f"PCB 引脚网表不符 {result['mismatch'][:4]}")
    placed = result["out"]
    require(set(placed) == {p["ref"] for p in parts}, "PCB 位号集合不符")
    for p in parts:
        ref = p["ref"]
        rows = placed[ref]
        require(all(len(row) == 7 and p["nets"].get(row[0]) == row[1] for row in rows)
                and {row[0] for row in rows} == set(p["nets"]), f"{ref} 焊盘与设计网表不符")
        if baseline is None:
            continue
        # Each CSD18540Q5B has two physical pad entries numbered 8.
        unmatched = list(baseline[ref])
        for row in rows:
            hit = next((i for i, item in enumerate(unmatched) if same_pad(row, item)), None)
            require(hit is not None, f"{ref}.{row[0]} 焊盘位置、层、方向或形状已变化，停止布线")
            unmatched.pop(hit)
        require(not unmatched, f"{ref} 焊盘数量减少，停止布线")


def check_board(result):
    d, rats = result["d"], result["rats"]
    print(f"DRC {d['state']}，违规 {d['totalCount']}，未能检查 {d['failedItems']}，"
          f"飞线 {rats.get('total', len(rats['items']))}，焊盘网络差异 {len(result['nets'])}")
    require(d["state"] == "passed" and d["totalCount"] == d["failedItems"] == 0
            and d["violations"] == [] and rats["items"] == [] and rats["hasMore"] is False
            and rats.get("total", 0) == 0 and result["nets"] == [],
            "板级复核未通过或检查不完整，查看本次 pcb-check.json")


@contextlib.contextmanager
def launch(f=None,mode='half_offline',visible=False):
    ids={str(v['sessionId']) for v in cli('session','list')}
    args=['open']
    if f:args+=['--path',f.resolve().as_posix()]
    resp=cli(*args,('--no-headless' if visible else '--headless'),'--mode',mode)
    sid=str(resp['sessionId'])
    assert sid not in ids and resp['headless']==(not visible)
    try:
        if f:assert Path(resp['path']).resolve() in (f.resolve(),f.resolve().parent)
        print('new session',mode,'visible' if visible else 'headless',f.name if f else 'no project',flush=True)
        def invoke(js):
            with tempfile.TemporaryDirectory() as d:
                job=Path(d)/'job.js'
                job.write_bytes(js.encode('utf-8'))
                return cli('invoke','--session',sid,'--code-file',job.as_posix(),'--timeout','180000')
        yield invoke
    finally:
        if not visible:cli('session','close','--session',sid,'--destroy')
pre="""
let __project,__sch,__pcb;
for(let i=0;i<70;i++){
 __project=await eda.dmt_Project.getCurrentProjectInfo();
 if(__project?.uuid){
  __pcb=await eda.dmt_Pcb.getAllPcbsInfo(); __sch=await eda.dmt_Schematic.getAllSchematicsInfo();
  if(__pcb?.length===1&&__sch?.length===1&&__sch[0]?.page?.length===1)break;
 }
 await new Promise(r=>setTimeout(r,300));
}
if(!__project?.friendlyName?.startsWith('DRV8701E-Dual-')||__pcb?.length!==1||__sch?.length!==1||__sch[0]?.page?.length!==1)throw Error('Unexpected project contents');
"""
def copy_project(f,t):
    t.mkdir(parents=True,exist_ok=False)
    if f.suffix=='.eprj3':
        shutil.copytree(f.parent,t/NAME)
        return t/NAME/f.name
    else:
        return Path(shutil.copyfile(f,t/f.name))
def test(f,root,mode='half_offline'):
    work=copy_project(f,root/'input')
    with launch(work,mode=mode) as call:
        def run(js):return call(pre+js)
        assert run("return [__project.friendlyName,__sch[0].page[0].name,__pcb[0].name]")==[NAME,'P1','PCB1']
        print('R5 loaded',flush=True)
        layers=run(LAYERS)
        print('layers',layers,flush=True)
        report={'layerIds':layers}
        spec=load(REPO/'design.json')
        def task(k,t):
            script=(REPO/'eda'/(k+'.js')).read_text(encoding='utf-8-sig')
            return run('const cfg='+json.dumps({'parts':spec['parts'],'task':t},ensure_ascii=False)+';\n'+script)
        sch=task('sch','check')
        report['schematic']=sch
        print('SCH',sch['count'],sch['pins'],sch['matched'],sch['nets'],len(sch['drc']),flush=True)
        info=run(LAYERS)
        assert layers==info
        stack=run("""return (await eda.pcb_Layer.getStackup()).layers.map(({layerId,layerName,layerType,kind,material,thickness,permittivity})=>({layerId,layerName,layerType,kind,material,thicknessMil:thickness,permittivity}));""")
        report['stackup']=stack
        actual=task('pcb','pins')
        report['pads']={'physical':sum(len(a) for a in actual['out'].values()),'mismatch':actual['mismatch']}
        board=task('pcb','check')
        report['pcb']=board
        write(root/'results.json',report)
        print('PCB',report['pads']['physical'],board['d']['state'],board['d']['totalCount'],board['rats'].get('total'),[board[k] for k in ('lines','vias','fills','pours')],flush=True)
        check_sch(sch,spec['parts'])
        check_pads(actual,spec['parts'],load(REPO/'eda/pads.json')['out'])
        assert sorted(layers['active'])==[1,2,15,16] and layers['stack']==[1,15,16,2]
        physical=[r for r in stack if r['kind'] in ('copper','dielectric')]
        assert [r['layerId'] for r in physical]==[1,361,15,362,16,363,2]
        assert all(abs(x['thicknessMil']*.0254-t)<.0001 for x,t in zip(physical,[.035,.25,.035,.94,.035,.25,.035]))
        check_board(board)
        assert [board[k] for k in ('lines','vias','fills','pours')]==[562,814,246,3]
        report['matchedAndConnected']=True
        report['cam']=export(run,root/'cam')['checks']
        write(root/'inspection.json',report)
def import_file(archive,folder,fmt='eprj2',mode='half_offline'):
    folder.mkdir(parents=True,exist_ok=False)
    with launch(None,mode=mode) as call:
        code="""
const bin=Uint8Array.from(atob("""+json.dumps(base64.b64encode(archive.read_bytes()).decode())+"""),s=>s.charCodeAt(0));
const file=new File([bin],"""+json.dumps(archive.name)+""",{type:'application/octet-stream'});
const result=await eda.sys_FileManager.importProjectByProjectFile(file,'JLCEDA Pro',{importOption:'ImportDocument',schematicObjectStyle:'custom'},{operation:'Offline Client Local Path',folderPath:"""+json.dumps(folder.resolve().as_posix())+""",fileFormat:"""+json.dumps(fmt)+"""});
return {ok:!!result?.uuid,name:result?.friendlyName,type:result?.itemType};
"""
        result=call(code)
        require(result['ok'] and result['name']==NAME, 'Import failed')


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='new output folder')
    parser.add_argument('--format',choices=['eprj2','eprj3'],default='eprj2')
    args=parser.parse_args()
    src=R/(NAME+'.epro2')
    require(hashlib.sha256(src.read_bytes()).hexdigest()==load(R/'inspection.json')['archive']['sha256'],'Check the archive hash')
    out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=False)
    folder=out/'local'
    import_file(src,folder,args.format)
    project=(folder/NAME/(NAME+'.eprj3') if args.format=='eprj3' else folder/(NAME+'.eprj2'))
    test(project,out/'review')
    print('Import, pad/net comparison, native DRC and CAM checks passed.')
