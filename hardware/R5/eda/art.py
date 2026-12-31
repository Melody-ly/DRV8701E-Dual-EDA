"""Component-side legend. Coordinates in mm, +Y up."""
from layout import here, pitch
import json
silk=[]
def add(x,y,t,h=1,r=0):silk.append([round(x,3),y,t,h,r])
add(16.3,89.7,'DRV8701E',1.44)
add(28,89.7,'R5',1.44)
add(23.5,84.6,'+12V',2.25)
add(64.5,84.6,'- GND',2.20)
add(38.1,78.7,'J2  XT60-F',1.55)
add(69,89.7,'FUSE EXT',1.28)
add(33.75,84.45,'+',2.50)
add(54.05,84.45,'-',2.50)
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
