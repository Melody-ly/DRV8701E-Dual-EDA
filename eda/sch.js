// Native schematic authoring for the DRV8701E dual-channel design.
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
async function zoom(a,b,c,d){
  if(!await E.zoomToRegion(a,b,c,d,tab))throw Error('Zoom failed');
}
const all=()=>zoom(0,2340,1655,0);
const task=cfg.task||'all';
if(!['all','frame','place','wire','polish','check','png','review'].includes(task))throw Error('Unknown schematic task '+task);
const stage=q=>task==='all'||task===q;
const rows=[['A',1490],['B',790]];
const design=new Map(cfg.parts.map(c=>[c.ref,c]));
const accent='#106870', ink='#153149', dim='#425A70', edge='#8099A7';
async function label(x,y,s,size=12,colour=dim,bold=false,align=2){
  if(!await eda.sch_PrimitiveText.create(x,y,s,0,colour,'Arial',size,bold,false,false,align))throw Error('Text '+s);
}
async function frame(x,y,w,h,colour=edge,thick=1){
  if(!await eda.sch_PrimitiveRectangle.create(x,y,w,h,0,0,colour,'none',thick))throw Error('Frame');
}
if(stage('frame')){
  const existing=JSON.parse(await eda.sch_Netlist.getNetlist());
  if(Object.keys(existing.components||{}).length||(await eda.sch_PrimitiveText.getAll()).length)throw Error('Use an empty project');
  const field=value=>({showTitle:false,showValue:false,value});
  const f=await D.getSchematicPageInfo(page.uuid);
  if(f.showTitleBlock||f.titleBlockData?.Size?.value!=='A2'){
    if(!await D.modifySchematicPageTitleBlock(false,{Size:field('A2'),Version:field('R1')}))throw Error('Sheet size');
    if(!await eda.dmt_Project.waitForReady())throw Error('Sheet busy');
    await wait(800);
  }
  await sync();
  await all();
  await label(50,1580,'DRV8701E    /    DUAL BRUSHED DC MOTOR DRIVER',32,ink,true);
  await label(50,1530,'12 V   MOTOR BUS       /       3.3 V   PH + PWM       /       2 x 30 A   CONTINUOUS DESIGN TARGET       /       2 x 60 A   PULSE TARGET   1 s PER 60 s',15,dim,true);
  await label(2280,1580,'R1    /    01',30,accent,true,8);
  await label(2280,1530,'PROTOTYPE     ·     BENCH VALIDATION REQUIRED',15,'#974123',true,8);
  for(const [ch,t] of rows){
    const c=ch==='A'?accent:'#31598F';
    for(const [x,w,title] of [[50,720,'01     /     CONTROL & BIAS'],[790,870,'02     /     DUAL N-FET HALF BRIDGES'],[1680,600,'03     /     BUS & CURRENT SENSE']]){
      await frame(x,t,w,665);
      await frame(x,t,w,52,c);
      await label(x+20,t-26,ch+'    ·    '+title,19,c,true);
    }
    await label(75,t-310,'CHARGE PUMP  /  DECOUPLING                    THRESHOLD  /  CONTROL  /  ADC',12,dim,true);
    await label(825,t-95,'LEG  1     /     M1_'+ch,15,ink,true);
    await label(1250,t-95,'LEG  2     /     M2_'+ch,15,ink,true);
    await label(825,t-626,'CSD18540Q5B   × 8      /      INDIVIDUAL  2.2 Ω  GATE RESISTORS      /      IS_'+ch+'  RETURNS THROUGH THE SHUNT',12,dim,true);
    await label(1710,t-91,'M5 TERMINALS     /     SEPARATE POWER FEED',13,ink,true);
    await label(1710,t-295,'INPUT CLAMP & LOCAL ENERGY STORAGE',13,ink,true);
    await label(1710,t-480,'SHUNT     /     KELVIN PICKUP AT THE RESISTOR PADS',13,ink,true);
  }
  await label(50,74,'VIO = 3.3 V     /     SLEEP HIGH TO ENABLE     /     PWM LOW BRAKES     /     PH SELECTS DIRECTION',14,dim,true);
  await label(2280,74,'EXTERNAL DC FUSE PER FEED     /     JOIN RETURNS AT THE EXTERNAL STAR POINT',14,dim,true,8);
  if(!await eda.sch_Document.save())throw Error('Save frame');
  await sync();
}
// Coordinates are page units of 10 mil. Both channels use the same layout.
const loc=new Map();
for(const [ch,t] of rows){
  const dc=ch==='A'?0:20, dq=dc/2, du=dc/20;
  function at(ref,x,y,rotation=0){if(!design.has(ref)||loc.has(ref))throw Error('Unmapped '+ref);loc.set(ref,{x,y:t-y,rotation,ch})}
  at('U'+(1+du),210,185); at('J'+(1+dq),465,185);
  const grid=[['C1','C2','C3','C4'],['C5','R14','R12','R13'],['C7','R15','R16','R17'],['R18','R19','R20','C8']];
  grid.forEach((items,i)=>items.forEach((key,k)=>at(key[0]+(+key.slice(1)+dc),150+175*k,370+80*i)));
  for(let i=0;i<8;i++){
    const x=850+195*(i%2)+425*Math.floor(i/4),y=220+240*(Math.floor(i/2)%2);
    at('Q'+(dq+i+1),x,y,90);
    at('R'+(dc+i+2),x+85,y+45,180);
  }
  for(let i=0;i<4;i++)at('J'+(dq+i+2),1760+i*140,180);
  at('D'+(du+1),1750,380,270);
  for(let i=0;i<4;i++)at('C'+(dc+i+9),1860+i*110,380,270);
  at('R'+(dc+1),1770,565);
  at('R'+(dc+10),1960,545);
  at('R'+(dc+11),1960,615);
  at('C'+(dc+6),2170,580);
}
if(loc.size!==cfg.parts.length||loc.size!==design.size)throw Error('Unexpected part count');
const library=new Map();
const src=eda.sch_SourcePrimitiveComponent;
if(stage('place')){
  // Preflight every library part before the first placement.
  for(const p of cfg.parts){
    if(library.has(p.code))continue;
    const dev=await eda.lib_Device.getByLcscIds(p.code);
    if(!dev)throw Error('Missing device '+p.code);
    const g=await eda.lib_Symbol.getGeometry(dev.symbolUuid,dev.libraryUuid);
    if(!g||g.pins.length!==Object.keys(p.nets).length||g.pins.some(q=>!p.nets[q.pinNumber]))throw Error('Library pins '+p.code);
    if(p.role==='driver'&&g.pins.some(q=>({'13':'nSLEEP','14':'EN','15':'PH','25':'EP'})[q.pinNumber]&&({'13':'nSLEEP','14':'EN','15':'PH','25':'EP'})[q.pinNumber]!==q.pinName))throw Error('Invalid DRV8701E pin map');
    library.set(p.code,dev);
  }
  if(Object.keys(JSON.parse(await eda.sch_Netlist.getNetlist()).components).length&&!cfg.recover)throw Error('Operation blocked. Schematic already populated.');
  for(const [ref,pos] of loc){
    const {x,y,rotation,ch}=pos;
    if(cfg.recover&&(await src.get({...id,designator:ref})).ok)continue;
    const t=rows.find(a=>a[0]===ch)[1];
    if(ref[0]==='U')await zoom(30,800,t+5,t-680);
    if(ref==='Q1'||ref==='Q11')await zoom(770,1670,t+5,t-680);
    if(ref==='J2'||ref==='J12')await zoom(1650,2310,t+5,t-680);
    const device=library.get(design.get(ref).code);
    let added;
    for(let tries=0;tries<3;tries++){
      const r=await src.add({...id,x,y,rotation,designator:ref,libraryUuid:device.libraryUuid,name:device.name});
      if(r.ok){added=r.value;break}
      if(!r.error.message.includes('整批未提交')||tries===2)throw Error(ref+' '+r.error.message);
      await wait(900);
    }
    if(!added?.primitiveId)throw Error('Missing id '+ref);
    await wait(85);
  }
  await sync();
  await all();
}
if(stage('wire')){
  const pins=new Map(), plan=[],points=new Map(),touched=new Set(),expected=new Set();
  const key=(r,n)=>r+'.'+n;
  function claim(pt,net){
    const k=pt.join(',');
    if(points.has(k)&&points.get(k)!==net)throw Error('Net conflict at '+k);
    points.set(k,net);
  }
  for(const [ref,pos] of loc){
    const c=ok(await src.get({...id,designator:ref}));
    const geom=ok(await eda.sch_SourcePin.getGeometry({...id,primitiveId:c.primitiveId}));
    for(const q of geom){
      const k=key(ref,q.pinNumber),pt=[q.x,q.y],net=design.get(ref).nets[q.pinNumber];
      if(!net||pins.has(k))throw Error('Invalid pin '+k);
      claim(pt,net); expected.add(pt.join(','));
      pins.set(k,{pt,net,side:q.side});
    }
  }
  const pin=(r,n)=>pins.get(key(r,n)).pt;
  const signal=(r,n)=>pins.get(key(r,n)).net;
  function wire(net,pts,show=true){
    pts.forEach((p,i)=>{
      claim(p,net); touched.add(p.join(','));
      if(i&&((p[0]===pts[i-1][0])===(p[1]===pts[i-1][1])))throw Error('Invalid geometry '+p);
    });
    plan.push({line:pts.flat(),...(show?{net}:{})});
  }
  function rail(y,leads){
    const net=signal(...leads[0]), xs=new Set();
    for(const [r,n] of leads){
      if(signal(r,n)!==net)throw Error('Unexpected rail assignment '+r+'.'+n);
      const pt=pin(r,n);
      wire(net,[pt,[pt[0],y]],false);
      xs.add(pt[0]);
    }
    const vs=[...xs].sort((a,b)=>a-b).map(x=>[x,y]);
    let k=0;
    for(let i=1;i<vs.length-1;i++)if(vs[i+1][0]-vs[i][0]>vs[k+1][0]-vs[k][0])k=i;
    wire(net,vs.slice(k));
    if(k)wire(net,vs.slice(0,k+1),false);
  }
  for(const [ch,t] of rows){
    const dc=ch==='A'?0:20,dq=dc/2,du=dc/20;
    const q=i=>'Q'+(i+dq),r=i=>'R'+(i+dc),cap=i=>'C'+(i+dc);
    plan.push({zoom:[30,800,t+5,t-680]});
    for(const [ref,pos] of loc){
      if(pos.ch!==ch||pos.x>770)continue;
      for(const num of Object.keys(design.get(ref).nets)){
        const {pt,net,side}=pins.get(key(ref,num));
        const end=pos.x+(side==='left'?-1:1)*(ref[0]==='U'?125:ref[0]==='J'?90:80);
        wire(net,[pt,[end,pt[1]]]);
      }
    }
    plan.push({zoom:[770,1670,t+5,t-680]});
    const drains=idx=>idx.flatMap(i=>[5,6,7,8].map(n=>[q(i),n]));
    const sources=idx=>idx.flatMap(i=>[1,2,3].map(n=>[q(i),n]));
    for(const offset of [0,4]){
      rail(t-145,drains([1+offset,2+offset]));
      rail(t-340,[...sources([1+offset,2+offset]),...drains([3+offset,4+offset])]);
      rail(t-560,sources([3+offset,4+offset]));
      for(let i=1+offset;i<=4+offset;i++){
        const a=pin(r(i+1),2),b=pin(q(i),4),c=pin(r(i+1),1);
        wire(signal(q(i),4),[a,[b[0],a[1]],b]);
        wire(signal(r(i+1),1),[c,[c[0]+55,c[1]]]);
      }
    }
    plan.push({zoom:[1650,2310,t+5,t-680]});
    for(let i=2;i<=5;i++){
      const j='J'+(dq+i),{x,y}=loc.get(j),net=signal(j,1);
      for(const k of [-1,1]){
        const a=x+40*k,vs=[];
        for(const n of (k===-1?[1,3,5]:[2,4,6])){
          const pt=pin(j,n),p=[a,pt[1]];
          wire(net,[pt,p],false);
          vs.push(p);
        }
        wire(net,[...vs,[a,y-60]],false);
      }
      wire(net,[[x-40,y-60],[x+40,y-60]]);
    }
    const filter=['D'+(du+1),cap(9),cap(10),cap(11),cap(12)];
    rail(t-335,filter.map(ref=>[ref,1]));
    rail(t-430,filter.map(ref=>[ref,2]));
    wire(signal(r(1),1),[[1860,t-515],[1710,t-515],[1710,t-565],pin(r(1),1)]);
    wire(signal(r(1),1),[[1860,t-515],[1860,t-545],pin(r(10),1)],false);
    wire(signal(r(1),2),[pin(r(11),1),[1830,t-615],[1830,t-565],pin(r(1),2)]);
    wire(signal(r(10),2),[pin(r(10),2),[2090,t-545],[2090,t-580],pin(cap(6),1)]);
    wire(signal(r(11),2),[pin(r(11),2),[2240,t-615],[2240,t-580],pin(cap(6),2)]);
  }
  for(const k of expected)if(!touched.has(k))throw Error('Unwired pin '+k);
  // In 4.1.140 two Source additions can touch and show a junction
  // while the netlist still sees two separate WIRE groups. Give the editor
  // every branch of one connected component in a single add call.
  const owner=new Map(),groups=[];
  function root(i){while(groups[i].parent!==i)i=groups[i].parent;return i}
  for(const [i,w] of plan.entries()){
    groups.push({parent:i,lines:[]});
    if(w.zoom)continue;
    for(let j=0;j<w.line.length;j+=2){
      const k=w.line[j]+','+w.line[j+1];
      if(owner.has(k)){
        const a=root(i),b=root(owner.get(k));
        groups[Math.max(a,b)].parent=Math.min(a,b);
      }
      owner.set(k,i);
    }
  }
  for(const [i,w] of plan.entries()){
    if(w.zoom)continue;
    const g=groups[root(i)];
    if(w.net){
      if(g.net)throw Error('More than one net label '+g.net);
      g.net=w.net;g.lines.unshift(w.line);
    }else g.lines.push(w.line);
  }
  if(groups.some(g=>g.lines.length&&!g.net))throw Error('Unnamed wire group');
  if((await eda.sch_PrimitiveWire.getAll()).length)throw Error('Wiring already present');
  for(const [i,w] of plan.entries()){
    if(w.zoom){await zoom(...w.zoom);continue}
    if(root(i)!==i)continue;
    const {lines,net}=groups[i];
    const response=await eda.sch_SourcePrimitiveWire.add({...id,line:lines,net});
    if(!response.ok)throw Error('Wire '+i+': '+JSON.stringify(response.error));
    await wait(40);
  }
  await sync();
  await all();
}
if(stage('polish')){
  for(const [ch,t] of rows){
    await sync();await wait(800);
    const dc=ch==='A'?0:20;
    await zoom(40,780,t+5,t-680);
    const notes=['INPUT     /     VIO = 3.3 V','PH selects direction','PWM drives EN','SLEEP high enables outputs','FAULT and SNS are active low','ADC measures SO / 2'];
    for(const [i,note] of notes.entries())await label(525,t-118-25*i,note,12,i?dim:accent,!i);
    for(const n of [1,3,7,9,10,11,12]){
      const ref='C'+(n+dc),{x,y}=loc.get(ref),c=ok(await src.get({...id,designator:ref}));
      ok(await src.updateAttribute({...id,primitiveId:c.primitiveId,key:'Value',valueVisible:true,keyVisible:false,x:n<9?x-12:x+14,y:n<9?y-14:n<11?y-15:y-6,rotation:0}));
    }
  }
  await sync();
  if(!await eda.sch_Document.save())throw Error('Save failed');
  await sync();
  await all();
}
if(task==='png'){
  await sync();
  const blob=ok(await eda.sch_Document.renderRegion({...id,region:{minX:23,minY:24,maxX:2310,maxY:1620},width:6000,format:'png'}));
  return await new Promise((resolve,reject)=>{const f=new FileReader();f.onload=()=>resolve(String(f.result).split(',')[1]);f.onerror=reject;f.readAsDataURL(blob)});
}
if(task==='review'){
  await zoom(45,550,1410,1190);await wait(4000);
  await zoom(775,1280,1390,880);await wait(4000);
  await zoom(1660,2300,1210,800);await wait(4000);
  await all();
}
if(stage('check')){
  await sync();
  const doc=JSON.parse(await eda.sch_Netlist.getNetlist()),errors=[],seen=new Set(),nets=new Set();
  let pins=0,matched=0;
  for(const c of Object.values(doc.components)){
    const ref=c.props.Designator,p=design.get(ref);
    if(!p||seen.has(ref)){errors.push('Unexpected '+ref);continue}
    seen.add(ref);
    if(c.props['Supplier Part']!==p.code)errors.push([ref,'LCSC mismatch',c.props['Supplier Part'],p.code]);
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

}
