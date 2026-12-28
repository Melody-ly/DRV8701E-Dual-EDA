"""Dual 12 V brushed bridge • source of truth for the two identical circuits."""
from pathlib import Path
import json
root=Path(__file__).resolve().parent
parts=[]
for i,ch in enumerate('AB'):
    def add(k,n,code,value,role,nets):
        base={'U':1,'Q':10,'R':20,'C':20,'D':1,'J':10}[k]*i
        nets=nets.split() if type(nets)==str else nets
        parts.append(dict(ref=k+str(n+base),code=code,value=value,ch=ch,role=role,
                          nets={str(j+1):x+'_'+ch for j,x in enumerate(nets)}))
    add('U',1,'C90964','DRV8701E','driver','VM VCP CPH CPL GND VREF AVDD DVDD FAULT SNS SO IDRIVE SLEEP PWM PH GND GH1 M1 GL1 SN SP GL2 M2 GH2 GND')
    add('J',1,'C124381','CTRL 3V3','control','GND VIO PH PWM SLEEP FAULT SNS ADC')
    for n,net in enumerate(['VM','GND','M1','M2'],2):
        add('J',n,'C9900009176','M5 '+net,'terminal',[net]*6)
    add('D',1,'C3007583','SMDJ16A','tvs','VM GND')
    add('R',1,'C844088','1mR 9W','shunt','IS GND')
    for j,(gate,d,s) in enumerate([('GH1','VM','M1'),('GL1','M1','IS'),('GH2','VM','M2'),('GL2','M2','IS')]):
        for g in range(2):
            n=2*j+g+1
            add('Q',n,'C86513','CSD18540Q5B',gate,[s]*3+['G'+str(n)]+[d]*4)
            add('R',n+1,'C22939','2R2','gate',[gate,'G'+str(n)])
    for j,(code,val,role,nets) in enumerate([
        ('C21189','0R','kelvin+','IS SP'),('C21189','0R','kelvin-','GND SN'),
        ('C22967','27k','ref-hi','AVDD VREF'),('C25804','10k','ref-lo','VREF GND'),
        ('C23231','68k','idrive','AVDD IDRIVE'),
        ('C25804','10k','fault-pu','VIO FAULT'),('C25804','10k','sns-pu','VIO SNS'),
        ('C25804','10k','sleep-pd','SLEEP GND'),('C25804','10k','en-pd','PWM GND'),
        ('C25804','10k','so-scale','SO ADC'),('C25804','10k','adc-lo','ADC GND')],10):
        add('R',j,code,val,role,nets)
    for j,(code,val,role,nets) in enumerate([
        ('C14663','100n','vm-bypass','VM GND'),('C15849','1u','cp-store','VCP VM'),
        ('C14663','100n','cp-fly','CPH CPL'),('C15849','1u','analog','AVDD GND'),
        ('C15849','1u','digital','DVDD GND'),('C1588','1n','sense','SP SN'),
        ('C14663','100n','ref','VREF GND'),('C1588','1n','adc','ADC GND'),
        ('C13585','10u 50V','bridge1','VM GND'),('C13585','10u 50V','bridge2','VM GND'),
        ('C46867056','470u 35V','bulk1','VM GND'),('C46867056','470u 35V','bulk2','VM GND')],1):
        add('C',j,code,val,role,nets)
assert len({p['ref'] for p in parts})==len(parts)==94
(root/'design.json').write_text(json.dumps(dict(parts=parts),ensure_ascii=False,indent=2)+'\n','utf8')
print(len(parts),'components',sum(len(p['nets']) for p in parts),'symbol pins')

