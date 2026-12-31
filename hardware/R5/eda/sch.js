// Schematic inspection for the DRV8701E dual-channel design.
// Inject const cfg = <design.json>; before this file inside a guarded CLI session.
const D=eda.dmt_Schematic, E=eda.dmt_EditorControl, proj=await eda.dmt_Project.getCurrentProjectInfo();
const sheets=await D.getAllSchematicsInfo();
if(!proj||sheets.length!==1||sheets[0].page.length!==1)throw Error('Expected a single schematic page');
const page=sheets[0].page[0],tab=await E.openDocument(page.uuid);
if(!tab||!await E.activateDocument(tab)||!await E.waitForDocumentReady(tab))throw Error('Schematic not ready');
const id={projectId:proj.uuid,schematicName:sheets[0].name,pageName:page.name};
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
function ok(r){if(!r?.ok)throw Error(JSON.stringify(r?.error||r));return r.value}
async function sync(){
  ok(await eda.sch_SourceDocument.waitForPersistReady({projectId:id.projectId,timeoutMs:120000}));
  const status=await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:120000});
  if(!status.ok)throw Error('SCH did not converge');
}
const design=new Map(cfg.parts.map(c=>[c.ref,c]));

  await sync();
  const doc=JSON.parse(await eda.sch_Netlist.getNetlist()),errors=[],seen=new Set(),nets=new Set();
  let pins=0,matched=0;
  for(const c of Object.values(doc.components)){
    const ref=c.props.Designator,p=design.get(ref);
    if(!p||seen.has(ref)){errors.push('Unexpected '+ref);continue}
    seen.add(ref);
    if((c.props['Supplier Part']||'')!==p.code)errors.push([ref,'LCSC mismatch',c.props['Supplier Part'],p.code]);
    for(const n of new Set([...Object.keys(p.nets),...Object.keys(c.pinInfoMap)])){
      const net=c.pinInfoMap[n]?.net;
      pins++;
      if(!net||p.nets[n]!==net)errors.push([ref,n,p.nets[n],net]);
      else {matched++;nets.add(net)}
    }
  }
  for(const ref of design.keys())if(!seen.has(ref))errors.push('Missing '+ref);
  const drc=await eda.sch_Drc.check(true,false,true);
  const overlap=await eda.sch_Document.checkComponentOverlaps();
  // Keep the report portable across copies of the native project.
  const findings=drc.map(v=>({...v,primitives:(v.primitives||[]).map(p=>({name:p.name}))}));
  const {checkedCount,overlaps,uncheckedComponents}=overlap;
  return {count:seen.size,pins,matched,nets:nets.size,errors,drc:findings,overlap:{checkedCount,overlaps,uncheckedComponents}};
