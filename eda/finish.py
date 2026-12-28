"""Publish just the checked eprj3 tree, never the live database or working folder."""
from pathlib import Path
import argparse, subprocess, tempfile, shutil, re, json, hashlib, collections, os, concurrent.futures

HERE=Path(__file__).resolve().parent
REPO=HERE.parent
NAME='DRV8701E-Dual-R1'
NATIVE={'.epcb2','.esch2','.ecfg','.epan2'}
# Public LCSC library ID used by the parts in this project.
LIBS={'0819f05c4eef4c71ace90d822a990e87'}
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
def manifest(base):
    return {f.relative_to(base).as_posix():hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(base.rglob('*')) if f.is_file()}
def validate(f):
    r=cli('format','validate','--file',str(f),'--max-problems','250')
    summary=r['summary']
    print(f.name,r['ok'],summary,flush=True)
    if not r['ok'] or summary.get('error')!=0:
        issues=[(a.get('type'),a.get('line'),a.get('field'),a.get('code')) for a in r.get('problems',[])][:8]
        raise ValueError(f'{f.name} invalid {issues}')
    return {k:r[k] for k in ('ok','summary','problems')}
def validate_all(base):
    files=sorted(f for f in base.rglob('*') if f.suffix in NATIVE)
    ensure(len(files)==4,'Expected four record files')
    with concurrent.futures.ThreadPoolExecutor(2) as ex:
        return {f.relative_to(base).as_posix():r for f,r in zip(files,ex.map(validate,files))}

def clean_stream(source,out,private,stats):
    result=[]
    raw_lines=source.read_bytes().splitlines(keepends=True)
    deleted_pours={json.loads(row.split(b'||',1)[0])['id'] for row in raw_lines if row.startswith(b'{"type":"POUR"') and row.strip().endswith(b'|||')}
    ticket=max(json.loads(row.split(b'||',1)[0])['ticket'] for row in raw_lines if row.strip())+1
    doc=None
    canvas=False
    for line in raw_lines:
        raw=line.rstrip(b'\r\n')
        if not raw:result.append(line); continue
        a,b=raw.split(b'||',1)
        kind=json.loads(a)['type']
        body=b.removesuffix(b'|')
        if not body:result.append(line);continue
        obj=json.loads(body)
        dirty=False
        if kind=='DOCHEAD':
            doc=obj['docType']
            canvas=False
            user=obj.pop('user',{}) or {}
            uid=user.get('uuid')
            if uid and uid not in LIBS and uid!=obj['uuid'] and len(uid)>=24:private.add(uid)
            client=obj.get('client')
            if client and client!='0'*16:private.add(client)
            obj['client']='0'*16
            stats['documentHeaders']+=1;dirty=True
        if kind=='CANVAS':canvas=True
        if kind=='POURED' and json.loads(json.loads(a)['id'])[1] in deleted_pours:
            stats['removedOrphanPourCache']+=1
            continue
        if doc=='SCH_PAGE' and kind=='ATTR' and obj.get('key') in ('Size','Page Size') and not obj.get('value'):
            obj['value']='A2'
            stats['sheetSizeA2']+=1;dirty=True
        # Make the A2 border explicit. A null value produces 288 false
        # OBJECTOUTSIDESHEET warnings on reopen in EDA Pro 4.1.140.
        if doc=='SCH_PAGE' and kind=='ATTR' and obj.get('key')=='Border' and not obj.get('value'):
            obj['value']='1'
            stats['explicitSheetBorder']+=1;dirty=True
        if kind=='META' and obj.get('source'):
            lib=obj['source'].split('|')[-1]
            if lib not in LIBS:
                obj['source']='';dirty=True;stats['clearedPrivateSource']+=1
            else:stats['publicLibraryLinks']+=1
        if kind=='EDIT_HEAD':raise ValueError('Unexpected editor state')
        defaults={'PREFERENCE':('preferenceConfig',''),'PRIMITIVE':('display',True),'TEXT':('strikeout',False)}
        if kind in defaults and ((source.suffix=='.epcb2' and kind!='TEXT') or (source.suffix=='.esch2' and kind=='TEXT')):
            key,value=defaults[kind]
            if key not in obj:
                obj[key]=value;dirty=True;stats[key]+=1
        if dirty:
            result.append(a+b'||'+json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode('utf8')+b[len(body):]+line[len(raw):])
        else:result.append(line)
    out.parent.mkdir(parents=True,exist_ok=True)
    raw=b''.join(result).rstrip(b'\r\n')
    if not raw.endswith(b'|'):raw+=b'|'
    if not canvas and doc in ('SCH_PAGE','PANEL'):
        c={'originX':0,'originY':0}
        if doc=='SCH_PAGE':c['yAxisDirection']='up'
        else:c.update(width='393mm',height='579mm',orderWidth='393mm',orderHeight='579mm',material='acrylic',thickness='0.8mm',print='Bottom Side',craft='Transparent',desc='',coverColor='white')
        dump=lambda obj:json.dumps(obj,separators=(',',':')).encode('utf8')
        raw+=b'\n'+dump({'type':'CANVAS','ticket':ticket,'id':'CANVAS'})+b'||'+dump(c)+b'|'
        stats['defaultCanvas']+=1
    out.write_bytes(raw+b'\n')

def audit(folder,private):
    # Never disclose matched text in diagnostics.
    check=re.compile(r'(?i)(?:[a-z]:[\\/](?!/)|file:(?:/|\\)|/users/|/home/|[\w.+-]{2,}@[\w.-]+\.\w{2,}|"(?:password|token|access_token|nickname|username|avatar|email|phone|userid|user_uuid|user|owner_uuid|creator_uuid|modifier_uuid)"\s*:)')
    for f in folder.rglob('*'):
        if not f.is_file():continue
        s=f.read_text(encoding='utf-8-sig')
        ensure(not check.search(s),f'Unexpected local metadata in {f.name}')
        ensure(not any(uid and uid in s for uid in private),f'Unexpected ID in {f.name}')

def package(idx,dest):
    idx=Path(idx).resolve(strict=True)
    src=idx.parent
    dest=Path(dest).resolve()
    ensure(idx.suffix=='.eprj3' and not dest.exists() and not dest.is_relative_to(src),'Use a new external destination')
    ensure([idx]==list(src.glob('*.eprj3')),'Ambiguous project')
    index=load(idx)
    ensure(index['name'].startswith('DRV8701E-Dual-'),'Wrong project index')
    files=[f for f in src.rglob('*') if f.is_file() and f.suffix in NATIVE]
    ensure(len(files)==4 and set(f.suffix for f in files)==NATIVE,'Unexpected project structure')
    ensure(all(not f.is_symlink() and f.resolve().is_relative_to(src.resolve()) for f in files+[idx]),'Unexpected link')
    before={f:hashlib.sha256(f.read_bytes()).digest() for f in files+[idx]}
    stats=collections.Counter()
    private=set()
    for k in ('owner_uuid','creator_uuid','modifier_uuid'):
        uid=index.pop(k,None)
        if uid and uid not in LIBS:private.add(uid)
    index['profile'].pop('owner',None)
    index['name']=NAME
    with tempfile.TemporaryDirectory(prefix='checked-',dir=None) as temp:
        stage=Path(temp)/NAME
        write(stage/(NAME+'.eprj3'),index)
        for f in files:clean_stream(f,stage/f.relative_to(src),private,stats)
        ensure(all(hashlib.sha256(f.read_bytes()).digest()==sha for f,sha in before.items()),'Source changed, save and retry')
        import stackfix
        stackfix.patch(next(stage.rglob('*.epcb2')))
        audit(stage,private)
        print(dict(stats),flush=True)
        checks=validate_all(stage)
        digest=manifest(stage)
        dest.parent.mkdir(exist_ok=True,parents=True)
        shutil.copytree(stage,dest)
        ensure(manifest(dest)==digest,'Copy mismatch')
    print('已生成独立副本，请执行 inspect_board.py 重新打开并检查。',flush=True)
    return dest

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    opts=p.parse_args()
    package(opts.source,opts.output)
