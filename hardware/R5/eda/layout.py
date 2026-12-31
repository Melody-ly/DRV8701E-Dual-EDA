"""Physical floor plan, millimetres, upward-positive. Shared bus, separate outputs."""
from pathlib import Path
import json
here=Path(__file__).resolve().parent
W,H,pitch=88,92.0,44
mounts=[(4.25,4.25),(83.75,4.25),(4.25,87.75),(83.75,87.75)]
X,Y=18.35,-9
def other(ref):
    return ref[0]+str(int(ref[1:])+dict(R=20,C=20,Q=10,J=10,U=1,D=1)[ref[0]])
def local():
    p={}
    def at(ref,x,y,r=0):p[ref]=[x,y,r]
    at('R1',40,40,90)
    for i,x in enumerate([47.75,55.75,47.75,55.75,23.4,31.4,23.4,31.4]):
        y=51 if i%4<2 else 39
        at('Q'+str(i+1),x,y)
        at('R'+str(i+2),round(x+3.74,3),y-2.94,90)
    at('R10',43.97,35.5,270)
    at('R11',43.97,44.5,270)
    at('U1',40,23.5,270)
    at('C6',40.5,27.65,0)
    at('C1',33.5,25.8,270)
    at('C2',35.6,25.8,90)
    at('C3',35.6,22.5,270)
    at('C4',37.4,18.1,270)
    at('C5',39.25,18.1,270)
    at('C7',33.5,22.5,90)
    at('R12',35.5,18.1,90)
    at('R13',33.5,18.1,270)
    at('R14',42.5,17.4,270)
    at('R15',44.24,17.4,90)
    at('R16',46,17.7,90)
    at('R17',48.5,23.2,270)
    at('R18',46.5,23.2,270)
    at('R19',48,17.7,270)
    at('R20',50,17.7,270)
    at('C8',52,17.7,270)
    at('J1',40,12.5)

    p={k:[round(x-X,4),round(y-Y,4),r] for k,(x,y,r) in p.items()}
    # Shared power input. Both bridges remain independently controlled.
    at('J2',44,87.4)
    at('J4',22,11.45)
    at('C11',6.20,70.2,90);at('C12',20.45,70.2,90)
    at('C9',13.35,69.4,90);at('C10',27.05,69.4,90)
    at('D1',13.35,83,270)
    return p
def design():
    a=local()
    pos={**a,**{other(k):[round(x+pitch,3),y,r] for k,(x,y,r) in a.items() if k not in ("J2","J3")}}
    for s,t in [('C9','C30'),('C10','C29'),('C11','C32'),('C12','C31'),('D1','D2')]:
        x,y,r=pos[s]
        pos[t]=[round(W-x,3),y,r]
    items=json.loads((here.parent/'design.json').read_text('utf8'))['parts']
    assert set(pos)=={p['ref'] for p in items}
    return dict(width=W,height=H,pitch=pitch,mounts=mounts,pos=pos)
if __name__=='__main__':
    (here/'layout.json').write_text(json.dumps(design(),indent=1)+'\n','utf8')
