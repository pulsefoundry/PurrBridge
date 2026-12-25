"""Usage: python3 report.py sample.log [sample2.log ...]. Pure stdlib."""
from pathlib import Path
import sys,csv,re,statistics as stats
def line(s,key):
    return [int(x,0) for x in re.search('^'+key+' (.*)',s,re.M)[1].split()]
def signed_delta_u32(a,b):
    return ((int(a)-int(b)+2**31)%2**32)-2**31
def analyze(filename):
    text=Path(filename).read_text()
    r=line(text,'RESULTS')
    a=line(text,'AFTER')
    assert len(r)==105 and r[0]==0x50425242 and r[1]==5 and r[2]==0
    assert r[103:]==[0x600d600d,0] and r[102]==2048 and r[10]==13
    assert r[4]&0x30000==0x30000 and (r[5]&0x3fff)==10
    regs={int(k,16):int(v,16) for k,v in re.findall(r'^REG (\w+) (\w+)',text,re.M)}
    assert regs[0x40000028]==0 and regs[0x4000002c]==0xffffffff and regs[0x40000000]&1
    assert regs[0xe000ed28]==0 and regs[0xe000ed2c]==0
    assert regs[0x40021008]&0x3fff==10 and regs[0x40021000]&0x20000
    rows=[[int(x)for x in s.split()[1:]] for s in text.splitlines() if s.startswith('TIM ')]
    x=[(signed_delta_u32(v[0],rows[0][0])+signed_delta_u32(v[1],rows[0][0]))/2 for v in rows]
    y=[(v[2]-rows[0][2])%2**32 for v in rows]
    assert max(y)<2**31 and (x[-1]-x[0])>1000
    slope,offset=stats.linear_regression(x,y)
    edges=sum(p[3]!=q[3]for p,q in zip(rows,rows[1:]))
    print(filename, 'TIM2/host MHz %.6f'% (slope/1000), 'ms',x[-1]-x[0], 'LED changes',edges,'pin matches',sum(t[3]==t[4]for t in rows),'of',len(rows),'timer period(s)',round(8000000/(1000*slope),4))
    print('Vref+ estimate (V)',round(3*r[8]*r[9]/r[16],4),'cal',r[6:8],'HSE ready @ nominal HSI16 (ms)',r[3]/16000)
    n=r[9]
    table=[]
    def group(name,j,num='',code='',dor=''):
        sm,low,high=r[j:j+3]
        mean=sm/n
        assert low<=mean<=high<=4095
        table.append([Path(filename).stem,name,num,code,dor,n,sm,mean,low,high,mean-code if code!='' else ''])
        return mean
    for i,v in enumerate(('VREFINT_ADC1','PA0_VMEAS_ADC1','PA1_IMEAS_ADC2','PA0_VMEAS_ADC2','PA1_IMEAS_ADC1','TEMP_ADC1')):
        mean=group(v,16+i*3)
        print(v,mean,'min/max',r[17+i*3:19+i*3],'V @3.294',round(mean*3.294/4095,5))
    means=[]; diffs=[]
    for i in range(13):
        j=34+i*5
        code,dor=r[j:j+2]
        assert code==dor==512*(7-abs(6-i))
        mean=group('PA4_DAC1_ADC2',j+2,i+1,code,dor)
        means.append(mean); diffs.append(mean-code)
    assert all((b-a)*(1 if k<6 else -1)>0 for k,(a,b) in enumerate(zip(means,means[1:])))
    print('Mids',means,'delta min/max',min(diffs),max(diffs),'up/down max diff',max(abs(v-w)for v,w in zip(means,means[::-1])))
    print('DAC restored',group('PA4_RESTORED',99,14,2048,r[102]))
    return table
if __name__=='__main__':
    data=[r for fn in (sys.argv[1:] or ['sample.log','sample2.log']) for r in analyze(fn)]
    with open('measurements.csv','w',newline='') as f:
        w=csv.writer(f)
        w.writerow('run path step dac_code dac_register samples sum adc_mean adc_min adc_max adc_minus_dac'.split())
        w.writerows(data)
