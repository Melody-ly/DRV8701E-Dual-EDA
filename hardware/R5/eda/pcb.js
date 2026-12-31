// Run in a dedicated, identity-checked CLI session. cfg includes task, parts and layout.
const project=await eda.dmt_Project.getCurrentProjectInfo();
const [S]=await eda.dmt_Schematic.getAllSchematicsInfo(),[P]=await eda.dmt_Pcb.getAllPcbsInfo();
const E=eda.dmt_EditorControl,pcb=eda.pcb_Document,C=eda.pcb_PrimitiveComponent,A=eda.pcb_PrimitiveAttribute;
const task=cfg.task,L=cfg.layout,mm=x=>Math.round(x/.0254*10000)/10000,round=x=>Math.round(x*.0254*10000)/10000;
if(!project||!P||!S||!project.friendlyName.startsWith('DRV8701E-Dual-'))throw Error('Wrong project');
const tab=await E.openDocument(P.uuid);
if(!tab||!await E.activateDocument(tab)||!await E.waitForDocumentReady(tab))throw Error('Board not ready');
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const zoom=(x0,x1,y1,y0)=>E.zoomToRegion(...[x0,x1,y1,y0].map(mm),tab);
const poly=a=>eda.pcb_MathPolygon.createPolygon(a);
const rect=(x,y,w,h,r=0)=>poly(['R',mm(x),mm(y),mm(w),mm(h),0,mm(r)]);
const check=(x,k)=>{if(!x)throw Error('Failed '+k);return x};
const line=eda.pcb_PrimitiveLine,via=eda.pcb_PrimitiveVia,fill=eda.pcb_PrimitiveFill,pour=eda.pcb_PrimitivePour,str=eda.pcb_PrimitiveString;
const board=()=>pcb.zoomToBoardOutline();
async function pins(){
 const out={},mismatch=[],lookup=Object.fromEntries(cfg.parts.map(p=>[p.ref,p.nets]));
 for(const c of await C.getAll()){
  const ref=c.getState_Designator(),ps=await C.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
  const row=out[ref]=[];
  for(const p of ps){
    const n=p.getState_PadNumber(),net=p.getState_Net(),pad=p.getState_Pad();
    if(ref==='J2' && n==='' && !net) continue;
    if(lookup[ref]?.[n]!==net)mismatch.push([ref,n,net,lookup[ref]?.[n]]);
    row.push([n,net,round(p.getState_X()),round(p.getState_Y()),p.getState_Layer(),p.getState_Rotation(),pad]);
  }
  for(const n in lookup[ref])if(!row.some(p=>p[0]==n))mismatch.push([ref,n,'missing']);
 }
 if(Object.keys(out).length!==cfg.parts.length)throw Error('Component count');
 return {mismatch,out};
}
if(task==='pins')return await pins();
if(task==='check'){
 await board();const d=await eda.pcb_Drc.checkDetailed({includeGroups:true});
 const rats=await pcb.getRatlines({limit:500});
 return {nets:(await pins()).mismatch,rats,d,lines:(await line.getAll()).length,vias:(await via.getAll()).length,fills:(await fill.getAll()).length,pours:(await pour.getAll()).length};
}
