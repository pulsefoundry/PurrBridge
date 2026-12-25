"""Offline series capacitance and differential-voltage checks for the 47 uF bench run."""
from meter import *
import contextlib,io
from collections import defaultdict

def cs(f,z):
    if z.imag>=0: raise ValueError('non-capacitive impedance')
    return -1e6/(math.tau*f*z.imag)

def analyze():
    frames=[]; checks=[]; batches=defaultdict(list)
    for d in sorted((ROOT/'data').iterdir()):
        if not (d/'header.bin').exists():continue
        with contextlib.redirect_stdout(io.StringIO()): rows=parse(d)
        assert 'IDLE A=0 B=1 DAC=2048 TIM2=0 TIM6=0' in (d/'probe.log').read_text()
        frames.extend(rows)
        n=struct.unpack_from('<I',(d/'header.bin').read_bytes(),80)[0]
        v,i=dft(codes(d,'v'),n),dft(codes(d,'i'),n)
        last=rows[-1];hz=last['f_Hz']
        err=max(abs(v-complex(last['Vre_uVpk'],last['Vim_uVpk'])),abs(i-complex(last['Ire_uVpk'],last['Iim_uVpk'])))
        diff=''
        if last['flags']=='OK' and last['Xs_ohm']<0:
            rawz=-0.5*feedback(0,hz)*v/i
            diff=abs(cs(hz,rawz)-cs(hz,complex(last['Rs_ohm'],last['Xs_ohm'])))
        checks.append(dict(ticket=last['ticket'],label=d.name,max_dft_delta_uVpk=err,last_Cs_diff_uF=diff))
    frames.sort(key=lambda r:(r['ticket'],r['index']))
    checks.sort(key=lambda r:r['ticket'])
    ref=st.mean(r['Vdc_uV'] for r in frames if r['label'] in ('open_off_a','open_off_b'))
    for r in frames:
        for k,code in [('bias_mV','Vdc_uV'),('lo_mV','Vlo_uV'),('hi_mV','Vhi_uV')]:
            r[k]=(r[code]-ref)/2000
        r['Cs_uF']=''
        if r['flags']=='OK' and r['set_mVrms'] and r['Xs_ohm']<0 and r['lo_mV']>0:
            r['Cs_uF']=cs(r['f_Hz'],complex(r['Rs_ohm'],r['Xs_ohm']))
        case='open' if r['label'].startswith('open_') else 'DUT'
        batches[(case,r['f_Hz'],r['set_mVrms'])].append(r)
    save(ROOT/'frames.csv',frames)
    save(ROOT/'verification.csv',checks)
    summary=[]
    for (case,f,mv),a in sorted(batches.items()):
        v=[r['Cs_uF'] for r in a if r['Cs_uF']!='']
        def avg(k):return st.mean(r[k] for r in a)
        tickets=sorted({r['ticket'] for r in a})
        b=dict(case=case,Hz=f,DAC_mVrms=mv,tickets=','.join(map(str,tickets)),N=len(a),valid_C=len(v),flags=','.join(sorted({r['flags'] for r in a})),bias_mV=avg('bias_mV'),min_mV=min(r['lo_mV'] for r in a),max_mV=max(r['hi_mV'] for r in a),Vac_mVrms=avg('Vdut_mVrms'),Iac_mArms=avg('I_uArms')/1000,Cs_uF='',s_uF='',min_uF='',max_uF='',delta_from_nominal_pct='')
        if len(v)==len(a):
            m=st.mean(v)
            b.update(Cs_uF=m,s_uF=st.stdev(v) if len(v)>1 else '',min_uF=min(v),max_uF=max(v),delta_from_nominal_pct=100*(m/47-1))
        summary.append(b)
        print(case,round(f,4),mv,len(a),b['flags'],'DC/min/max mV',*[round(b[k],3) for k in ['bias_mV','min_mV','max_mV']],'Cs',b['Cs_uF'],'s',b['s_uF'])
    save(ROOT/'summary.csv',summary)
    print('N,baseline_uV,max_DFT_error',len(frames),ref,max(r['max_dft_delta_uVpk'] for r in checks))
if __name__=='__main__':analyze()
