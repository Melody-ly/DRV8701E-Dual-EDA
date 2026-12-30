"""Component-side legend. Coordinates in mm, +Y up."""
from layout import here, pitch
import json
silk=[]
def add(x,y,t,h=1,r=0):silk.append([round(x,3),y,t,h,r])
add(15.7,96.2,'DRV8701E',1.62)
add(15.7,92.1,'DUAL   /   R4',1.25)
add(21.5,87.4,'+12V',2.54)
add(66.5,87.4,'- GND',2.40)
add(72.3,96.2,'DC   IN',1.62)
add(72.3,92.1,'FUSE   EXT',1.25)
for off,ch in ((0,'A'),(pitch,'B')):
    for x,t in [(5.4,'2'),(38.6,'1')]:
        add(x+off,15.95,ch,2.92)
        add(x+off,11.63,'M'+t,1.76)
    for i,s in enumerate(['G','3V3','PH','PW','SL','FL','SN','AD']):
        add(12.76+2.54*i+off,23.85,s,.78)
    add(9.65+off,21.5,ch,1.4)
add(44,5,'MOTOR',1.52)
if __name__=='__main__':
    (here/'art.json').write_text(json.dumps(dict(silk=silk),indent=1)+'\n','utf8')
