"""Reopen a temporary copy, verify native data and export local CAM review files."""
import argparse, tempfile, json, shutil
from pathlib import Path
from finish import cli, ensure, NAME, REPO, manifest, load, write, audit, validate_all, NATIVE
from replay import check_sch, check_pads, check_board, LAYERS
from cam import export

def run(project,output):
    project=project.resolve(strict=True)
    output=output.resolve()
    source=project.parent
    ensure(project.name==NAME+'.eprj3' and load(project)['name']==NAME,'Unexpected input')
    ensure(not output.exists() and not output.is_relative_to(source),'Use a new external destination')
    ensure(not any(p.is_symlink() for p in source.rglob('*')), 'Do not follow links')
    hashes=manifest(source)
    ensure(len(hashes)==5 and set(Path(f).suffix for f in hashes)==NATIVE|{'.eprj3'},'Expect a clean R1 project')
    checks=validate_all(source)
    ensure(not any(d['summary']['warning'] for d in checks.values()),'Review format warnings')
    report={'sha256':hashes}
    audit(source,set())
    spec=load(REPO/'design.json')
    cfg={'parts':spec['parts'],'task':'check'}
    with tempfile.TemporaryDirectory(prefix='reopen-') as tmp:
        temp=Path(tmp)
        copy=temp/NAME
        shutil.copytree(source,copy)
        ensure(manifest(copy)==hashes,'Copy mismatch')
        f=copy/(NAME+'.eprj3')
        existing={str(v['sessionId']) for v in cli('session','list')}
        opened=cli('open','--path',f.as_posix(),'--headless','--mode','half_offline')
        sid=str(opened['sessionId'])
        ensure(sid not in existing,'Refusing preexisting session')
        try:
            ensure(opened.get('headless') is True,'CLI did not create headless window')
            bound=Path(opened['path']).resolve()
            ensure(bound in {f.resolve(),copy.resolve()},'CLI opened wrong copy')
            print('Independent headless verification session confirmed',flush=True)
            def invoke(js):
                pre="""let __project;
for(let __try=0;__try<48;__try++){
 __project=await eda.dmt_Project.getCurrentProjectInfo();
 if(__project?.uuid)break;
 await new Promise(r=>setTimeout(r,260));
}
if(!__project)throw Error('Not loaded');

if(__project?.friendlyName!=="""+json.dumps(NAME)+""")throw Error('Unexpected project name');
let __pcb=[],__sch=[];
for(let j=0;j<60;j++){
 __pcb=await eda.dmt_Pcb.getAllPcbsInfo();__sch=await eda.dmt_Schematic.getAllSchematicsInfo();
 if(__pcb.length===1 && __sch.length===1 && __sch[0].page.length===1)break;
 await new Promise(r=>setTimeout(r,300));
}
if(__pcb.length!==1||__sch.length!==1||__sch[0].page.length!==1)throw Error('Unexpected project count');
"""
                job=temp/'verify.js'
                job.write_bytes((pre+js).encode('utf8'))
                return cli('invoke','--session',sid,'--code-file',job.as_posix(),'--timeout','180000')
            def task(key,step):
                script=(REPO/'eda'/(key+'.js')).read_text(encoding='utf-8-sig')
                payload={**cfg,'task':step}
                return invoke('const cfg='+json.dumps(payload,ensure_ascii=False)+';\n'+script)
            sch=task('sch','check')
            report['schematic']=sch
            print('SCH',sch['count'],sch['pins'],sch['matched'],sch['nets'],len(sch['drc']),flush=True)
            layers=invoke(LAYERS)
            info=invoke("""const ls=(await eda.pcb_Layer.getStackup()).layers;
return ls.map(({layerId,layerName,layerType,kind,material,thickness,permittivity})=>({layerId,layerName,layerType,kind,material,thicknessMil:thickness,permittivity}));""")
            report['layerIds']=layers
            report['stackup']=info
            print('Layers',layers,flush=True)
            actual=task('pcb','pins')
            report['pads']={'physical':sum(len(a) for a in actual['out'].values()),'mismatch':actual['mismatch']}
            board=task('pcb','check')
            report['pcb']=board
            print('PCB',board['d']['state'],board['d']['totalCount'],board['rats'].get('total'),flush=True)
            check_sch(sch,spec['parts'])
            check_pads(actual,spec['parts'],load(REPO/'eda/pads.json')['out'])
            ensure(sorted(layers['active'])==[1,2,15,16] and layers['stack']==[1,15,16,2],'Physical layer mismatch')
            physical=[r for r in info if r['kind'] in ('copper','dielectric')]
            ensure([r['layerId'] for r in physical]==[1,361,15,362,16,363,2],'Stack order')
            target=[.035,.25,.035,.94,.035,.25,.035]
            ensure(all(abs(x['thicknessMil']*.0254-t)<.0001 for x,t in zip(physical,target)),'Stack thickness')
            check_board(board)
            ensure([board[k] for k in ('lines','vias','fills','pours')]==[552,468,84,4],'PCB primitive counts')
            report['matchedAndConnected']=True
            cam=export(invoke,output)
            report['cam']=cam['checks']
        finally:
            cli('session','close','--session',sid,'--destroy')
    ensure(manifest(source)==hashes,'Input changed during verification')
    write(output/'inspection.json',report)
    print('检查完成。CAM 仅供复核，尚无载流及温升实测。')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    opts=p.parse_args()
    run(opts.project,opts.output)
