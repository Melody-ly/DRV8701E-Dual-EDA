"""Hand routed power paths and sense pick-up. Coordinates follow layout.py."""
# Use the original bridge coordinate system internally, then translate to 44 mm bays.
from layout import local,pitch,here,W,H,X,Y
import json
def plan():
    fills=[];vias=[];segments=[];planes=[];aux=[]
    for ch,dx in [('A',0),('B',pitch)]:
        def net(n):return n if n in ('VM','GND') else n+'_'+ch
        def box(n,l,x1,y1,x2,y2):
            assert x1<x2 and y1<y2
            fills.append([net(n),l,round(x1+dx-X,4),round(y1-Y,4),round(x2+dx-X,4),round(y2-Y,4)])
        def hole(n,x,y,d=.4,D=.8):
            vias.append([net(n),round(x+dx-X,4),round(y-Y,4),d,D])
        def track(n,l,w,*p):
            for (x,y),(u,v) in zip(p,p[1:]):
                segments.append([net(n),l,round(x+dx-X,4),round(y-Y,4),round(u+dx-X,4),round(v-Y,4),w])
        def array(n,x,y,nx,ny,sx=1.05,sy=1.05):
            for i in range(nx):
                for j in range(ny):hole(n,x+i*sx,y+j*sy)
        # Split VM and return on different layers under the single power pair.
        # The high-side drains and bypass capacitors share a full-width rail.
        a,b=X+.55,X+pitch-.55
        if ch=='A':
            box('GND',15,37.1,49.75,87.0,54.45)
            for l in (1,16):
                box('VM',l,a,49.75,b+pitch,60.15)
                box('VM',l,56.3,59.5,67.7,76.8)
                box('GND',l,a,60.85,55.65,66.45)
                box('GND',l,68.35,60.85,b+pitch,66.45)
                box('GND',l,68.35,66.0,87.4,76.8)
                box('GND',l,43.5,66.0,55.65,76.8)
            for l in (2,15):
                box('GND',l,a,60.85,b+pitch,66.3)
                box('GND',l,a,63.4,55.65,66.45)
                box('GND',l,68.35,63.4,b+pitch,66.45)
                box('GND',l,37.0,66.2,55.65,76.8)
                box('GND',l,68.35,66.2,87.4,76.8)
                box('VM',l,56.25,66.75,67.75,76.8)
            # Reinforce the shared source aperture on both sides of the board.
            for x in (56.42,67.58):
                array('VM',x,67.44,1,9)
            for x in (57.5,66.5):
                array('VM',x,67.4,1,2,1,.93)
                array('VM',x,75.1,1,2,1,.93)
            for x in (71.45,83.05):
                array('GND',x,67.7,1,8,1,1)
            array('GND',73.35,65.95,9,1,1)
            box('GND',15,55.62,57.8,68.37,61.25)
            box('GND',2,55.62,57.8,68.37,61.25)
            array('GND',51.4,61.25,3,2,1,1)
            array('GND',70.2,61.25,3,2,1,1)
        box('VM',2,19.2,49.75,35.9,57.14)
        box('VM',2,19.2 if ch=='A' else 25.05,56.9,35.9,60.15)
        box('VM',2,44.4,49.75,60.9,57.14)
        box('VM',2,44.4,56.7,52.8,60.15)
        if ch=='A':
            box('VM',2,52.7,57.0,55.1,60.15)
        else:box('VM',2,52.7,57.0,60.9,60.15)
        box('GND',15,36.78,41.75,43.25,63)
        box('GND',1,36.8,41.75,43.0,48.55)
        box('GND',2,36.78,41.75,43.25,63)
        # Shunt bars, phase output lands and source fingers. Keep each gate isolated.
        for l in [1,2]:
            box('IS',l,20.56,30.3,42.55,34.58)
            box('IS',l,44.7,30.3,58.95,34.58)
            box('IS',l,42,30.3,45,33.35)
            box('IS',l,36.9,34,42.55,37.65)
            box('M1',l,44.75,37.6 if l==1 else 37.8,b,46.56 if l==1 else 48.1)
            box('M2',l,a,37.6 if l==1 else 37.8,36.1,46.56 if l==1 else 48.1)
        # Motor pads lie next to the driver, directly below their own MOS banks.
        for l in [1,2,15,16]:
            box('M2',l,a,18.35,29.0,29.5)
            box('M1',l,53.5,18.35,b,29.5)
            box('M2',l,a,29,20.28 if l in (1,2) else 20.5,44.5)
            box('M1',l,59.25 if l in (1,2) else 57.7,29,b,34.7 if l==1 else 36.25)
            box('M1',l,61.1,34.4,b,44.5)
        # Additional phase copper reaches both MOS banks on inner 2.
        for l in [15,16]:
            box('M1',l,53.8,35.25,59.75,47.9)
            box('M1',l,59.5,37.8,b,47.9)
            box('M2',l,a,35.25,26.6 if l==16 else 27.45,47.9)
            box('M2',l,a,29.0,27.45,32.75)
            box('M2',l,25.05,32.45,26.6 if l==16 else 27.45,35.60)
            box('M1',l,53.8,29.0,b,32.75)
        box('M1',15,49.55,29.0,54.25,32.75)
        box('M1',15,49.55,32.45,52.55,35.75)
        box('M1',15,49.55,35.25,54.2,36.35)

        for n,x in [('M2',23.7),('M1',56.8)]:
            array(n,x-2.4,28.6,6,1,.96)
            array(n,x-2.4,18.75,6,1,.96)
        for n,x in [('M2',19.65),('M1',61.2)]:
            array(n,x,38.3,1,4,1,1.1)
        array('VM',19.65,55.2,1,2)
        array('GND',49.2,63.8,3,2)
        for i in range(1,9):
            x,y,_=local()['Q'+str(i)];x+=X;y+=Y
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
        # VM driver tap. A fixed track bridges the split in the L3 pour.
        track('VM',16,.42,(32,26.5),(29.75,28.75),(29.75,29.95),(28.1,31.6),(28.1,32.85),
              (27.25,33.7),(27.25,50.9))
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
        planes.append([net('VM'),16,dx+11.5,18.0,dx+33.7,49.0])
    planes.append(['GND',15,0.65,8.35,W-.65,55.6])
    return dict(fills=fills,vias=vias,power=segments,planes=planes)
if __name__=='__main__':
    p=plan()
    print({k:len(v) for k,v in p.items()})
    (here/'power.json').write_text(json.dumps(p,indent=1)+'\n','utf8')
