"""Use the editor pad readback. Only route logic, gate, tap and sensing connections."""
import sys,subprocess,json,math
from pathlib import Path
from layout import local,pitch,here,X,Y,H
from power import plan
sys.path.insert(0,str(here.parents[2]/'router'))
from verify import check
def build(pads):
    pow=plan();text=[];keys=set()
    def row(*args):text.append(' '.join(str(round(x,5)) if type(x)==float else str(x) for x in args))
    row('board',pitch,H)
    def rect(n,l,x,y,u,v,join=False):
        k=n.removesuffix('_A')
        row('pad' if join else 'block',k,l,x,y,u,v)
        if join:keys.add(k)
    for key in local():
        if key in ('J2','J3'):continue
        for num,n,x,y,l,rot,(_,w,h,*_) in pads[key]:
            if round(rot)%180:w,h=h,w
            w*=.0127;h*=.0127
            enabled=y<29-Y and key not in ('J4','J5') and not (key=='U1' and int(num) in (9,10,11,13,14,15,17,18,19,22,23,24))
            rect(n,0 if l==12 else l,x-w,y-h,x+w,y+h,enabled)
    for n,l,x,y,u,v in pow['fills']:
        if n.endswith('_A') or n in ('VM','GND'):
            if x<pitch and y<40:rect(n,l,x,y,min(u,pitch),v)
    for n,x,y,d,D in pow['vias']:
        if n.endswith('_B') or x>=pitch or y>43:continue
        s=D/2
        rect(n,0,x-s,y-s,x+s,y+s,n[:2] in ('GH','GL') or (y<28-Y and not n.startswith(("M1","M2")) or (round(x+X,2),round(y+Y,2)) in [(43.05,25.25),(38.55,27.55)]) or (round(x+X,2),round(y+Y,2)) in [(45.6,43.27),(33.45,43.27)])
    for n,l,x,y,u,v,w in pow['power']:
        if n.endswith('_B') or x>=pitch or y>43:continue
        length=math.hypot(u-x,v-y)
        count=max(1,math.ceil(length/.2))
        for i in range(count):
            a=x+(u-x)*i/count;b=y+(v-y)*i/count
            c=x+(u-x)*(i+1)/count;d=y+(v-y)*(i+1)/count
            rect(n,l,min(a,c)-w/2,min(b,d)-w/2,max(a,c)+w/2,max(b,d)+w/2)
    for x in (4.25,pitch-4.25):rect('MECH',0,x-3.9,.35,x+3.9,8.15)
    widths={'VM':.24,'GND':.23,'GH1':.22,'GH2':.22,'GL1':.22,'GL2':.22,'VCP':.2,'CPH':.2,'CPL':.2}
    order='SP SN CPH CPL VCP VM AVDD DVDD VREF IDRIVE M1 M2 GH1 GH2 GL1 GL2 PH PWM SLEEP FAULT SNS SO GND'.split()
    for k in order+sorted(keys-set(order)):
        assert k in keys,k
        row('link',k,widths.get(k,.18))
    return '\n'.join(text)+'\n'
def run(padfile,exe,folder):
    inp=build(json.loads(Path(padfile).read_text('utf8'))['out'])
    (folder/'signals.txt').write_text(inp,'utf8')
    r=subprocess.run([exe,'--strict','--grid','.0625','--edge','.65','--clearance','.16','--passes','4','--layers','1,2,16','--verbose'],input=inp,capture_output=True,text=True)
    (folder/'signal_result.txt').write_text(r.stdout,'utf8')
    print(r.stderr[-500:],flush=True)
    errors,warnings=check(inp,r.stdout,.16,.65)
    print('Errors',len(errors),errors[:8], 'Warnings',len(warnings),warnings[:6])
    if errors or r.returncode:raise ValueError([s for s in r.stdout.splitlines() if s.startswith('fail')])
    lines=[];vias=[]
    for ch,dx in [('A',0),('B',pitch)]:
        for row in r.stdout.splitlines():
            kind,n,*args=row.split()
            if n not in ('VM','GND'):n+='_'+ch
            if kind=='line':
                l,x,y,u,v,w=map(float,args)
                lines.append([n,int(l),x+dx,y,u+dx,v,w])
            elif kind=='via':
                x,y,d,D=map(float,args)
                vias.append([n,x+dx,y,d,D])
    # Join a circular through pad near its centre, even at diagonal grid entries.
    anchors=plan()['vias']
    def center(net,x,y):
        for k,u,v,drill,diam in anchors:
            if k==net and max(abs(x-u),abs(y-v))<=diam/2+.001:
                return u,v
        return x,y
    extra=[]
    for p in lines:
        for a,b in (p[2:4],p[4:6]):
            u,v=center(p[0],a,b)
            if math.hypot(a-u,b-v)>.20:
                q=[p[0],p[1],a,b,u,v,p[-1]]
                if q not in extra:extra.append(q)
    pads=json.loads(Path(padfile).read_text('utf8'))['out']
    for j in ['J1','J11']:
        for num,n,x,y,*_ in pads[j]:
            starts=[(math.hypot(x-u,y-v),l,u,v,w) for k,l,a,b,c,d,w in lines if k==n for u,v in [(a,b),(c,d)]]
            if min(starts)[0]>1.1: raise ValueError((n,min(starts)))
            # Several tracks may terminate at the same round pad on different layers.
            for layer in sorted({q[1] for q in starts if q[0]<1.07}):
                dist,l,u,v,w=min(q for q in starts if q[1]==layer)
                if dist>.02:extra.append([n,l,u,v,x,y,w])
    lines.extend(extra)
    lines=[p for p in lines if p[2:4]!=p[4:6]]
    (folder/'signals.json').write_text(json.dumps(dict(signals=lines,svias=vias),indent=1)+'\n','utf8')
    print(len(lines),'signal segments and',len(vias),'vias')
if __name__=='__main__':run(sys.argv[1],sys.argv[2],Path(sys.argv[3]))
