"""Hand routed power paths and sense pick-up. Coordinates follow layout.py."""
from layout import local,pitch,here
import json
def plan():
    fills=[];vias=[];segments=[];planes=[];aux=[]
    for ch,dx in [('A',0),('B',pitch)]:
        def net(n):return n+'_'+ch
        def box(n,l,x1,y1,x2,y2):
            assert x1<x2 and y1<y2
            fills.append([net(n),l,x1+dx,y1,x2+dx,y2])
        def hole(n,x,y,d=.4,D=.8):
            vias.append([net(n),round(x+dx,4),round(y,4),d,D])
        def track(n,l,w,*p):
            for (x,y),(u,v) in zip(p,p[1:]):
                segments.append([net(n),l,x+dx,y,u+dx,v,w])
        def array(n,x,y,nx,ny,sx=1.05,sy=1.05):
            for i in range(nx):
                for j in range(ny):hole(n,x+i*sx,y+j*sy)
        # Input terminals, TVS, capacitor banks. Never share A and B return current.
        for l in [1,2,16]:
            box('VM',l,14.5,66.6,39.4,85.8)
            box('VM',l,14.5,53,22.8,68)
            box('GND',l,40.6,62.5,65.5,85.8)
            box('GND',l,23.45,60.85,63.5,66.0)
            if l==2:
                box('VM',l,20,49.75,35.9,60.15)
                box('VM',l,44.4,49.75,60.2,60.15)
            else:box('VM',l,20,49.6 if l==1 else 49.75,60.2,60.15)
        box('GND',1,36.8,41.75,43.0,48.55)
        box('GND',2,36.78,41.75,43.25,63)
        # Shunt bars, phase output lands and source fingers. Keep each gate isolated.
        for l in [1,2]:
            box('IS',l,20,30.3,42.55,34.58)
            box('IS',l,44.7,30.3,59.5,34.58)
            box('IS',l,42,30.3,45,33.35)
            box('IS',l,36.9,34,42.55,37.65)
            box('M1',l,61.12,33.6,78.75,52.4)
            box('M1',l,44.75,37.6 if l==1 else 37.8,62.5,46.56 if l==1 else 48.1)
            box('M2',l,1.25,33.6,19.15,52.4)
            box('M2',l,17,37.6 if l==1 else 37.8,36.1,46.56 if l==1 else 48.1)
        for i in range(1,9):
            x,y,_=local()['Q'+str(i)]
            s=('M1' if i<5 else 'M2') if y==51 else 'IS'
            d='VM' if y==51 else ('M1' if i<5 else 'M2')
            gate=('GH' if y==51 else 'GL')+('1' if i<5 else '2')
            box(s,1,x-2.55,y-5.2,x+1.12,y-2.22)
            track('G'+str(i),1,.4,(x+1.906,y-3),(x+2.927,y-3),(x+3.74,y-2.187))
            track(gate,1,.3,(x+3.74,y-3.693),(x+4.8,y-3.693),(x+4.8,y-2.02))
            hole(gate,x+4.8,y-2.02,.3,.6)
            # high-current copper stitching just outside solder mask openings
            array(s,x-2.12,y-5.49,4,2,1,1.02)
            array(d,x-2.15,y+4.27,5,2)
        # Ground and sense ends of shunt, capacitor and driver bypass returns
        array('GND',37.4,46.97,6,2)
        array('GND',37.4,42.1,6,1)
        array('IS',36.55,31.05,5,3,1)
        for x in [33.6,46.4]:
            array('GND',x-1.5,63.48,4,1,1)
            array('VM',x-1.5,57.25,4,1,1)
        # Pick up potential from the shunt terminations on their inner edges.
        track('GND',1,.38,(41.9,44.45),(42.703,45.253),(43.97,45.253))
        track('IS',1,.38,(41.9,36.253),(43.97,36.253))
        track('SN',1,.2,(43.97,43.747),(43.85,42.55))
        track('SP',1,.2,(43.97,34.747),(43.97,34.69),(43.25,33.97))
        for n,x,y in [('SN',43.85,42.55),('SP',43.25,33.97),('SP',39.8,28.85),('SN',41.2,28.85)]:
            hole(n,x,y,.3,.6)
        track('SN',16,.2,(43.85,42.55),(43.85,31.7),(41.2,29.05),(41.2,28.85))
        track('SP',16,.2,(43.25,33.97),(43.25,32.4),(39.8,28.95),(39.8,28.85))
        for x,n in [(39.8,'SP'),(41.2,'SN')]:track(n,1,.2,(x,28.85),(x,27.65))
        # The driver supply tap is deliberately separate from high-current top copper.
        hole('VM',32,26.5,.3,.65)
        for x,y in [(36.9,16.3),(43.65,20.2),(40.25,16.35),(32.3,17.35),(32.35,24.15),(45.7,26.6),(51,15.75)]:
            hole('GND',x,y,.3,.65)
        # Stagger fanout on a 0.5 mm pitch. The via is the starting point for the router.
        escapes={
          'GH2':[(38.75,25.45),(38.75,25.8),(37.95,26.6)],
          'M2':[(39.25,25.45),(39.25,25.95),(38.55,26.65),(38.55,27.55)],
          'GL2':[(39.75,25.45),(39.75,26.14),(39.64,26.25),(39.64,26.52)],
          'GL1':[(41.25,25.45),(41.25,25.8),(41.95,26.5)],
          'M1':[(41.94,24.75),(42.55,24.75),(43.05,25.25)],
          'GH1':[(41.94,24.25),(43.15,24.25)],
          'PH':[(41.94,23.25),(42.65,23.25),(42.85,23.45),(43.15,23.45)],
          'PWM':[(41.94,22.75),(44.15,22.75)],
          'SLEEP':[(41.94,22.25),(42.6,22.25),(43.05,21.8)],
          'FAULT':[(39.75,21.55),(39.75,20.9),(39.55,20.7),(39.55,20.45)],
          'SNS':[(40.25,21.55),(40.25,19.55)],
          'SO':[(40.75,21.55),(40.75,20.9),(40.95,20.7),(40.95,20.45)]
        }
        for k,pts in escapes.items():
            track(k,1,.2 if k.startswith('G') else .18,*pts)
            hole(k,*pts[-1],.3,.6)
        planes.extend([[net('GND'),15,dx+1,1,dx+79,87],[net('VM'),16,dx+15,25,dx+60.2,59.5]])
    return dict(fills=fills,vias=vias,power=segments,planes=planes)
if __name__=='__main__':
    p=plan()
    print({k:len(v) for k,v in p.items()})
    (here/'power.json').write_text(json.dumps(p,indent=1)+'\n','utf8')











