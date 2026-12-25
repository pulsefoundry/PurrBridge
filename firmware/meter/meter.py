"""PurrBridge R1B RAM test. Requires an already running meter and an isolated unpowered DUT."""
from pathlib import Path
import cmath, math, statistics as st, csv, datetime, struct, os, re, subprocess, sys

ROOT=Path(__file__).resolve().parent
ERR='OK ADC1 ADC2 DMA DAC_UNDERRUN ADC_OVERRUN TIMEOUT ADC_STOP ADC_SYNC RANGE OTHER HSE BAD_ARG'.split()
def feedback(g,f):
    y=1/100000+2j*math.pi*f*22e-12
    if g<3:
        y+=1/(3.7+1/(1/[100,1000,10000][g]+2j*math.pi*f*[330,100,33][g]*1e-12))
    return 1/y
def codes(d,name):
    x=struct.unpack('<1024H',(d/(name+'.bin')).read_bytes())
    if max(x)>4095: raise ValueError('frame is not 12-bit')
    return x
def dft(x,n):
    return (3300000/4096)*2/len(x)*sum((q-2048)*cmath.exp(-2j*math.pi*(k%n)/n) for k,q in enumerate(x))
def save(file,rows):
    with file.open('w',newline='') as out:
        w=csv.DictWriter(out,fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
def parse(d):
    raw=(d/'header.bin').read_bytes()
    sig,state,err,ticket,hz,mv,sel,rep,count,vp,ip,last,cr,cfgr,idle,cyc,m,dt,hz1,mv1,n,at,fs,ep=struct.unpack_from('<24I',raw)
    if err or state!=2: raise RuntimeError((ERR[err] if err<len(ERR) else err,hex(fs)))
    if not (sig==0x50424d32 and ticket==last and 0<count<=rep<=12 and idle==1
            and n in (64,128) and m*dt==at*n and (hz,mv)==(hz1,mv1)
            and not fs and cfgr&255==10 and cr&0x20000==0x20000):
        raise ValueError('unexpected packet')
    f=8000000/(n*at)
    rows=[]
    for k in range(count):
        vr,vi,vd,vl,vh,ir,ii,idc,il,ih,g,flags=struct.unpack_from('<10i2I',raw,96+k*48)
        v,i=complex(vr,vi),complex(ir,ii)
        if g>3 or (sel!=4 and sel!=g): raise ValueError('range')
        z=-.5*feedback(g,f)*v/i if not flags and mv and i else None
        flags_text='|'.join(s for j,s in enumerate(('V_CLIP','I_CLIP','V_LOW','I_LOW')) if flags&(1<<j)) or 'OK'
        r=dict(label=d.name,index=k+1,ticket=ticket,f_Hz=f,set_mVrms=mv,g=g,flags=flags_text,
               Vre_uVpk=vr,Vim_uVpk=vi,Vdc_uV=vd,Vlo_uV=vl,Vhi_uV=vh,Ire_uVpk=ir,Iim_uVpk=ii,Idc_uV=idc,Ilo_uV=il,Ihi_uV=ih,
               Vadc_mVpk=abs(v)/1000,TIA_mVpk=abs(i)/1000,Vdut_mVrms=abs(v)/2000/math.sqrt(2),I_uArms=abs(i/feedback(g,f))/math.sqrt(2),
               Rs_ohm=z.real if z is not None else '',Xs_ohm=z.imag if z is not None else '',
               Z_ohm=abs(z) if z is not None else '',angle_deg=math.degrees(cmath.phase(z)) if z is not None else '')
        rows.append(r)
    xs,ys=codes(d,'v'),codes(d,'i')
    delta=max(abs(dft(xs,n)-v),abs(dft(ys,n)-i))
    if delta>80: raise ValueError(f'raw frame vs firmware DFT error {delta:.2f} uV')
    for x,dc,lo,hi in [(xs,vd,vl,vh),(ys,idc,il,ih)]:
        for val,got in [(st.mean(x),dc),(min(x),lo),(max(x),hi)]:
            if abs(val*(3300000/4096)-got)>2: raise ValueError('raw ADC values disagree')
    save(d/'frames.csv',rows)
    save(d/'last-wave.csv',[dict(t_us=k*at/8,ADC1_V_code=a,ADC2_TIA_code=b) for k,(a,b) in enumerate(zip(xs,ys))])
    def mean(name):return st.mean(q[name] for q in rows)
    print(f'{d.name} #{ticket} {count}/{rep}  {f:.3f} Hz  {mv}mVrms  G{g} '+','.join(sorted({q['flags'] for q in rows}))+f'  V/TIA {mean("Vadc_mVpk"):.3f}/{mean("TIA_mVpk"):.3f}mVpk  DC {mean("Vdc_uV")/1e6:.5f}/{mean("Idc_uV")/1e6:.5f}V  DFT error {delta:.2f}uV')
    if all(q['Rs_ohm']!='' for q in rows):
        print(f'  Rs={mean("Rs_ohm"):.4f}  s={st.stdev(q["Rs_ohm"] for q in rows) if count>1 else 0:.4f}  Xs={mean("Xs_ohm"):.4f}  |Z|={mean("Z_ohm"):.4f} angle={mean("angle_deg"):.4f}°  DUT={mean("Vdut_mVrms"):.3f}mVrms I={mean("I_uArms"):.4f}uArms')
    return rows
def main():
    if len(sys.argv)==3 and sys.argv[1]=='--read':
        parse(Path(sys.argv[2]));return
    if len(sys.argv)!=6: raise SystemExit('meter.py label hz mVrms gain[0..3,4=auto] repeats[1..12] | --read directory')
    sn=os.environ.get('PROBE_SN','')
    if not re.fullmatch('[0-9A-Fa-f]{16}',sn): raise SystemExit('export PROBE_SN first')
    name=sys.argv[1]
    if not re.fullmatch('[a-z0-9][a-z0-9_-]{0,49}',name): raise ValueError('label')
    hz,mv,g,reps=map(int,sys.argv[2:])
    if not (100<=hz<=1000 and (mv==0 or 100<=mv<=300) and 0<=g<=4 and 1<=reps<=12): raise ValueError('request out of bounds')
    d=ROOT/'data'/name
    d.mkdir(parents=True)
    (d/'request.txt').write_text(datetime.datetime.now().astimezone().isoformat()+'\n'+' '.join(sys.argv[1:])+'\n')
    cmd=f'set PROBE_SN {sn}; set hz {hz}; set mv {mv}; set g {g}; set reps {reps}; set dest data/{name}'
    rr=subprocess.run(['openocd','-c',cmd,'-f','capture.cfg'],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=25)
    (d/'probe.log').write_text(rr.stdout.replace(sn,'<serial>'))
    if rr.returncode or 'CAPTURED ' not in rr.stdout:
        print(rr.stdout[-1000:]);raise SystemExit('capture error. Check pins before proceeding')
    print(next(x for x in rr.stdout.splitlines() if 'IDLE A=' in x))
    parse(d)
if __name__=='__main__':main()
