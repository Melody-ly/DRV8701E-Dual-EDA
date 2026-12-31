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
        # Upper input rail and two return paths. Coordinates here in board mm.
        a,b=X+.55,X+pitch-.55
        if ch=='A':
            def rail(n,l,x,y,u,v):
                box(n,l,x+X,y+Y,u+X,v+Y)
            def grid(n,x,y,nx,ny,wx=1.05,wy=1.05):
                array(n,x+X,y+Y,nx,ny,wx,wy)
            rail('GND',15,18.75,58.75,68.65,63.45)
            for l in (1,16):
                rail('VM',l,.55,58.75,87.45,69.15)
                rail('VM',l,29.25,68,43.7,91)
                rail('GND',l,.55,69.85,28.05,81.4)
                rail('GND',l,44.3,69.85,87.45,81.4)
                rail('GND',l,44.3,81.1,59.6,86.9)
            for l in (2,15):
                rail('GND',l,.55,69.85,29,75.25)
                rail('GND',l,44.3,69.85,87.45,75.25)
                rail('GND',l,.55,74,87.45,81.4)
                rail('GND',l,44.3,81.1,59.6,86.9)
                rail('VM',l,29.35,69.85,43.7,73.5)
                rail('VM',l,28.7,82.05,43.7,91)
                rail('GND',l,21.8,64.5,24.8,74.3)
                rail('GND',l,62.55,64.5,66.15,74.3)
            for l in [1,2]:
                rail('VM',l,.55,82.2,42.7,90.65)
                rail('VM',l,60.3,82.2,87.45,90.65)
                rail('VM',l,41.5,87.2,64,90.65)
            for x in (30.2,41.6):
                grid('VM',x,70.5,2,3,1,1.06)
                grid('VM',x,82.6,2,4,1,1.1)
            for x in (45.3,56.2):
                grid('GND',x,70.4,2,14)
            for x in (4.9,11.3,18.4,25.2,59.5,67.0,73.0,79.4):
                grid('GND',x,74.15,4,2)
            for x in (13.35,74.65):
                grid('VM',x-2.5,84.4,6,1,1)
                grid('GND',x-2.5,81.4,6,1,1)
            for x in (13.35,27.05,60.95,74.65):
                grid('GND',x-1.5,72.48,4,1,1)
                grid('VM',x-1.5,66.25,3 if x>60 and x<62 else 4,1,1)
        box('VM',2,19.2,49.75,35.9,60.15)
        box('VM',2,44.4,49.75,60.9,60.15)
        box('GND',15,36.78,41.75,43.25,56.9)
        box('GND',1,36.8,41.75,43.0,48.55)
        box('GND',2,36.78,41.75,43.25,56.9)
        # Shunt bars, phase output lands and source fingers. Keep each gate isolated.
        for l in [1,2]:
            box('IS',l,20.56,30.3,42.55,34.58)
            box('IS',l,44.7,30.3,58.95,34.58)
            box('IS',l,42,30.3,45,33.35)
            box('IS',l,36.9,34,42.55,37.65)
            box('M1',l,44.75,37.6 if l==1 else 37.8,b,46.56 if l==1 else 48.1)
            box('M2',l,a,37.6 if l==1 else 37.8,36.1,46.56 if l==1 else 48.1)
        # Four-layer paths wrap around the control pin row to the motor terminals.
        for l in [1,2,15,16]:
            box('M2',l,a,0.05,29.0,29.5)
            box('M2',l,X+8.75,-7.1,X+21.65,10.1)
            box('M2',l,X+2.0,.05,X+21.65,10.1)
            box('M1',l,X+22.35,-7.1,X+35.25,10.1)
            box('M1',l,X+22.35,.05,X+42,10.1)
            box('M1',l,X+35.15,.05,b,29.5)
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
        for n,x in [('M2',16.92),('M1',27.08)]:
            for t in [x-3.1,x+3.1]:
                array(n,X+t,4.6+Y,1,13,1,1.08)
        for n,x in [('M2',19.65),('M1',61.2)]:
            array(n,x,38.3,1,4,1,1.1)
        array('VM',19.65,55.2,1,2)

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
        planes.append([net('VM'),16,dx+11.5,37.0,dx+33.7,68.0])
    planes.append(['GND',15,0.65,27.35,W-.65,74.6])
    return adapt(return_path(revised(dict(fills=fills,vias=vias,power=segments,planes=planes))))

def revised(g):
    """Return the changed plan. Only fixed fills are modified."""
    before=len(g['fills'])
    remove=[
        ['VM',16,29.25,68,43.7,91],
        ['GND',16,.55,69.85,28.05,81.4],
        ['GND',16,44.3,69.85,87.45,81.4],
    ]
    if any(g['fills'].count(row)!=1 for row in remove):
        raise ValueError('Unexpected R5 input rail, check the starting plan')
    out=[row for row in g['fills'] if row not in remove]
    out.append(['GND',16,44.3,69.85,59.6,81.4])
    # Reinforce the bridge ABOVE the negative lead. The positive upper copper
    # sits outside the corner fastening zones, with the front row left solid.
    for layer in (1,2,16):
        out.append(['VM',layer,16.7,87.2,71.0,91.0])

    # Inner layer 2. Eight grouped clearances around the bypass returns,
    # including the PTH ground pads of C11/C12/C31/C32. The second row of
    # clearances covers both TVS return stitch arrays. Overlap adjacent
    # bands by 0.2 mm to eliminate seams without sliver fills.
    def bands(xranges,y,v):
        for x,u in xranges:
            out.append(['VM',16,x,y,u,v])
    sides=[(.55,43.7),(60.3,87.45)]
    bands(sides,68.5,71.5)
    bands([(.55,4.25),(8.75,10.65),(15.5,17.75),(22.2,24.55),(29.25,43.7),
           (63.35,66.35),(70.8,72.35),(76.8,78.75),(83.2,87.45)],71.3,76.1)
    bands(sides,75.9,80.7)
    bands([(.55,10.2),(16.5,43.7),(60.3,71.5),(77.8,87.45)],80.5,82.3)
    bands(sides,82.1,90.65)
    assert len(out)==before+20
    g['fills']=out
    return g


def return_path(g):
    """Optional inner-1 bus reinforcement between high-side via arrays."""
    spans=[
        # Continue over and between the upper VM via arrays.
        (21.65,67.0,66.3,69.45),
        (44.3,68.95,66.3,70.3),
        (21.65,68.95,28.95,70.3),
        (32.2,63.1,34.5,67.45),
        (40.2,63.1,44.6,67.45),
        (51.85,63.1,54.15,67.45),
        # Pass the two electrolytics on both sides of their positive pads.
        (15.9,63.1,19.25,70.3),
        (15.9,63.1,21.95,66.5),
        (68.75,63.1,70.5,70.3),
        (65.9,63.1,70.5,66.5),
    ]
    g['fills'].extend([['GND',15,*box] for box in spans])
    return g

def adapt(g):
    # Two isolated retention tabs and 8.5 mm corner mounting keepouts.
    for a,b,c in [(0,8.5,83.5),(79.5,88,83.5),(36.12,38.38,88.78),(49.62,51.88,88.78)]:
        out=[]
        for n,l,x,y,u,v in g['fills']:
            if u<=a or x>=b or v<=c:
                out.append([n,l,x,y,u,v])
                continue
            if c-y>.10:out.append([n,l,x,y,u,c])
            if a-x>.10:out.append([n,l,x,max(c,y),a,v])
            if u-b>.10:out.append([n,l,b,max(c,y),u,v])
        g['fills']=out
    g['vias']=[r for r in g['vias'] if min((r[1]-p)**2+(r[2]-84.4)**2 for p in (40.4,47.6))>2.96**2]
    for n,xs in [('VM',[36.1,37.15]),('GND',[50.85,51.9])]:
        for x in xs:
            for y in (82.4,83.45,84.5,85.55):g['vias'].append([n,x,y,.4,.8])
    return g

if __name__=='__main__':
    p=plan()
    print({k:len(v) for k,v in p.items()})
    (here/'power.json').write_text(json.dumps(p,indent=1)+'\n','utf8')
