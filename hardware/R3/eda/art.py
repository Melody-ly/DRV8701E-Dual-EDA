"""R3 top legend, viewed from the component side. All coordinates in mm."""
from layout import here, pitch
import json
silk=[]
def add(x,y,t,h=1,r=0):silk.append([round(x,3),y,t,h,r])
add(5.7,62.9,'DUAL',1.7)
add(5.7,59.25,'PH / PWM',1.1)
add(25.8,63.05,'DRV8701E',1.74)
add(25.8,59.45,'R3   /   12 V',1.18)
add(34.93,61.8,'+12V',1.63)
add(67.62,61.8,'- GND',1.46)
add(81.95,62.9,'DC  IN',1.68)
add(81.95,59.25,'FUSE EXT',1.06)
for off,ch in ((0,'A'),(pitch,'B')):
    for x,t in [(5.35,'2'),(38.45,'1')]:
        add(x+off,20.48,ch+' - M'+t,1.42)
    for i,s in enumerate(['G','3V3','PH','PW','SL','FL','SN','AD']):
        add(12.76+2.54*i+off,4.73,s,.78)
    add(10+off,5.3,ch,1.44)
add(38.8,4.15,'A',2.7)
add(49.2,4.15,'B',2.7)
add(44,4.15,'CTRL',1.13)
if __name__=='__main__':
    (here/'art.json').write_text(json.dumps(dict(silk=silk),indent=1)+'\n','utf8')
