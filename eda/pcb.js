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
    if(lookup[ref]?.[n]!==net)mismatch.push([ref,n,net,lookup[ref]?.[n]]);
    row.push([n,net,round(p.getState_X()),round(p.getState_Y()),p.getState_Layer(),p.getState_Rotation(),pad]);
  }
  for(const n in lookup[ref])if(!row.some(p=>p[0]==n))mismatch.push([ref,n,'missing']);
 }
 if(Object.keys(out).length!==cfg.parts.length)throw Error('Component count');
 return {mismatch,out};
}
if(task==='import'){
 if((await C.getAll()).length||(await line.getAll()).length||(await eda.pcb_PrimitivePolyline.getAll()).length)throw Error('Expected blank PCB');
 check(await pcb.importChanges(S.uuid,true),'import');
 check(await eda.pcb_Layer.setTheNumberOfCopperLayers(4),'layers');
 check(await pcb.save(),'save');
 return {stack:await eda.pcb_Layer.getStackup(),...await pins()};
}
if(task==='layout'){
 const comps=await C.getAll(),ids={},byRef={};
 if(comps.length!==cfg.parts.length||(await pins()).mismatch.length||(await line.getAll()).length)throw Error('Check imported PCB');
 for(let c of comps){ids[c.getState_PrimitiveId()]=c.getState_Designator();byRef[c.getState_Designator()]=c}
 if(!(await eda.pcb_PrimitivePolyline.getAll()).length){
  check(await eda.pcb_PrimitivePolyline.create('',11,rect(0,L.height,L.width,L.height,3),6),'outline');
  for(let [x,y] of L.mounts)check(await eda.pcb_PrimitivePad.create(12,'',mm(x),mm(y),0,['ELLIPSE',mm(3.2),mm(3.2)],'',['ROUND',mm(3.2)],0,0,0,false,0),'NPTH');
 }
 await board();await wait(650);
 for(let [ref,[x,y,r]] of Object.entries(L.pos)){
  if(ref==='J2'||ref==='J12')await zoom(x-26,x+56,90,-2);
  if(ref==='U1'||ref==='U2')await zoom(x-26,x+26,31,0);
  check(await C.modify(byRef[ref],{x:mm(x),y:mm(y),rotation:r}),ref);
  await wait(72);
 }
 for(const a of await A.getAll()){
  const ref=ids[a.getState_ParentPrimitiveId()];
  if(!ref||a.getState_Key()!=='Designator')continue;
  const [x,y,r]=L.pos[ref],n=Number(ref.slice(1)),k=ref[0];
  let dx=0,dy=0,sz=.85,visible=true,rot=0;
  if(k==='Q')dy=4.45;
  else if(k==='J'&&n%10===1){dx=-12;sz=1}
  else if(k==='J'){dy=0;visible=false}
  else if(k==='D')dy=4.25;
  else if(k==='R'&&n%20===1){dx=-4.15;rot=90;sz=1}
  else if(k==='U'){dx=5;dy=3.6;sz=1}
  else if(k==='C'&&[11,12].includes(n%20)){dx=x%80<40?-7:7;sz=1}
  else if(k==='C'&&[9,10].includes(n%20)){dx=x%80<40?2.4:-2.4;rot=90}
  else if(k==='R'&&n%20>=2&&n%20<=9){dy=-1.45;sz=.76}
  else visible=false;
  check(await A.modify(a,{x:mm(x+dx),y:mm(y+dy),alignMode:5,rotation:rot,fontSize:mm(sz),lineWidth:6,valueVisible:visible}),ref+' tag');
 }
 await board();check(await pcb.save(),'save');return await pins();
}
if(task==='pins')return await pins();
if(task==='check'){
 await board();const d=await eda.pcb_Drc.checkDetailed({includeGroups:true});
 const rats=await pcb.getRatlines({limit:500});
 return {nets:(await pins()).mismatch,rats,d,lines:(await line.getAll()).length,vias:(await via.getAll()).length,fills:(await fill.getAll()).length,pours:(await pour.getAll()).length};
}

async function writeTracks(data,holes,slow){
 for(let [n,x,y,d,D] of holes){
   check(await via.create(n,mm(x),mm(y),mm(d),mm(D)),'via '+n);
 }
 let j=0;
 for(const [n,l,x,y,u,v,w] of data){
   check(await line.create(n,l,mm(x),mm(y),mm(u),mm(v),mm(w)),'line '+n);
   if(slow&&++j%4===0)await wait(90);
 }
}
if(task==='power'){
 if((await line.getAll()).length||(await fill.getAll()).length||(await via.getAll()).length)throw Error('Power already present');
 const layers=(await eda.pcb_Layer.getAllLayers()).filter(l=>l.type==='SIGNAL'&&l.layerStatus===1).map(l=>l.id);
 for(const l of [1,2,15,16])if(!layers.includes(l))throw Error('Missing layer '+l);
 await board();await wait(700);
 const pick=(a,c)=>a.filter(p=>p[0].endsWith('_'+c));
 for(const ch of ['A','B']){
   let dx=ch==='A'?0:80;
   await zoom(dx-3,dx+83,90,25);
   for(const [n,l,x,y,u,v] of pick(cfg.fills,ch)){
     check(await fill.create(l,rect(x,v,u-x,v-y),n,0,0,false),'fill '+n);await wait(95);
   }
   await zoom(dx+12,dx+66,61,24);
   await writeTracks(pick(cfg.power,ch),pick(cfg.vias,ch),true);
 }
 await board();check(await pcb.save(),'save power');
 return {layers,fills:(await fill.getAll()).length,vias:(await via.getAll()).length,lines:(await line.getAll()).length};
}
if(task==='route'){
 if((await fill.getAll()).length!==84||(await via.getAll()).length!==450||(await pour.getAll()).length)throw Error('Expected power stage');
 for(const ch of ['A','B']){
   let dx=ch==='A'?0:80;
   await zoom(dx+18,dx+62,33,3);
   await writeTracks(cfg.signals.filter(p=>p[0].endsWith('_'+ch)),cfg.svias.filter(p=>p[0].endsWith('_'+ch)),true);
 }
 await board();check(await pcb.save(),'save route');
 return {vias:(await via.getAll()).length,lines:(await line.getAll()).length};
}
if(task==='planes'){
 if((await pour.getAll()).length)throw Error('Planes already present');
 for(const [n,l,x,y,u,v] of cfg.planes)check(await pour.create(n,l,rect(x,v,u-x,v-y),'solid',false,n+' internal',10,6,false),'plane '+n);
 const p=await pour.rebuildAllCopperRegions();check(await pcb.save(),'planes');
 return {pours:(await pour.getAll()).length,rebuilt:p.length};
}
if(task==='art'){
 if((await str.getAll()).length)throw Error('Silk already present');
 await board();
 for(const [x,y,text,size,rot] of cfg.silk){
   check(await str.create(3,mm(x),mm(y),text,'default',mm(size),size>1.45?10:6,5,rot,false,0,false,false),text);
   await wait(55);
 }
 check(await pcb.save(),'silk');
 return {strings:(await str.getAll()).length};
}
if(task==='show'){
 await board();await wait(2300);
 await zoom(17,64,63,29);await wait(3500);
 await zoom(27,55,31,12);await wait(3000);
 await board();await wait(2500);
 const t=await E.openPcb3DPreview(tab);check(t,'3d');
 return await E.waitForDocumentReady(t);
}
