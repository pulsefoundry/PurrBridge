"""Offline analysis of the unpolarized capacitor runs. Never modify calibration or the hardware."""
from meter import *
from collections import defaultdict
import contextlib,io

def cs(f,z):
    return -1e9/(math.tau*f*z.imag) if z.imag<0 else None

def analyze(nominal):
    rows=[]; checks=[]
    for d in sorted((ROOT/'data').iterdir()):
        if not (d/'header.bin').exists():continue
        with contextlib.redirect_stdout(io.StringIO()):
            batch=parse(d)
        n=struct.unpack_from('<I',(d/'header.bin').read_bytes(),80)[0]
        v,i=dft(codes(d,'v'),n),dft(codes(d,'i'),n)
        t=batch[-1]
        err=max(abs(v-complex(t['Vre_uVpk'],t['Vim_uVpk'])),abs(i-complex(t['Ire_uVpk'],t['Iim_uVpk'])))
        isopen=d.name.startswith('open_')
        mode='open' if isopen else ('auto' if 'auto' in d.name else 'fixed')
        if not isopen and t['flags']=='OK':
            c1=cs(t['f_Hz'],-.5*feedback(t['g'],t['f_Hz'])*v/i)
            c2=cs(t['f_Hz'],complex(t['Rs_ohm'],t['Xs_ohm']))
            dc=abs(c1-c2)*1000 if c1 is not None and c2 is not None else ''
        else: dc=''
        checks.append(dict(ticket=t['ticket'],label=d.name,last_dft_maxerr_uVpk=err,last_Cs_diff_pF=dc))
        for q in batch:
            f,g=q['f_Hz'],q['g']
            v=complex(q['Vre_uVpk'],q['Vim_uVpk'])
            i=complex(q['Ire_uVpk'],q['Iim_uVpk'])
            ok=q['flags']=='OK' or (isopen and q['flags']=='I_LOW')
            y=-2*i/(v*feedback(g,f)) if ok and v and q['set_mVrms'] else None
            z=1/y if y and not isopen else None
            c=cs(f,z) if z is not None else None
            cp=y.imag*1e9/(math.tau*f) if y is not None else None
            rows.append(dict(label=d.name,ticket=q['ticket'],rep=q['index'],mode=mode,f_Hz=f,set_mVrms=q['set_mVrms'],gain=g,flags=q['flags'],Vdut_mVrms=q['Vdut_mVrms'],I_uArms=q['I_uArms'],Xs_ohm=q['Xs_ohm'],phase_deg=q['angle_deg'],Cs_nF=c if c is not None else '',Cp_nF=cp if cp is not None and not isopen else '',open_Cp_est_pF=cp*1000 if cp is not None and isopen else '',Yreal_uS=y.real*1e6 if y is not None else '',Yimag_uS=y.imag*1e6 if y is not None else ''))
    rows.sort(key=lambda x:(x['ticket'],x['rep']))
    checks.sort(key=lambda x:x['ticket'])
    save(ROOT/'verification.csv',checks)
    save(ROOT/'cap-frames.csv',rows)
    bycond=defaultdict(list)
    for q in rows:bycond[(q['mode'],q['f_Hz'],q['set_mVrms'],q['gain'])].append(q)
    stats=[]
    for (mode,f,mv,g),batch in sorted(bycond.items()):
        r=dict(mode=mode,f_Hz=f,set_mVrms=mv,gain=g,frames=len(batch),tickets=','.join(str(i) for i in sorted(set(q['ticket'] for q in batch))),flags=','.join(sorted(set(q['flags'] for q in batch))))
        def mean(k):return st.mean(q[k] for q in batch) if all(q[k]!='' for q in batch) else ''
        def sd(k):return st.stdev(q[k] for q in batch) if len(batch)>1 and mean(k)!='' else ''
        cm=mean('Cs_nF')
        r.update(Cs_mean_nF=cm,Cs_sd_nF=sd('Cs_nF'),**{f'from_{nominal}_pct':100*(cm/nominal-1) if cm!='' else ''},Cp_mean_nF=mean('Cp_nF'),phase_deg=mean('phase_deg'),Xs_ohm=mean('Xs_ohm'),Vdut_mVrms=mean('Vdut_mVrms'),I_uArms=mean('I_uArms'),open_Cp_est_pF=mean('open_Cp_est_pF'),open_Cp_sd_pF=sd('open_Cp_est_pF'),Cs_after_open_est_nF='')
        op=bycond.get(('open',f,mv,g),[])
        if mode!='open' and cm!='' and op and all(a['Yreal_uS']!='' and a['Vdut_mVrms']>mv*.6 for a in op):
            y0=sum(complex(a['Yreal_uS'],a['Yimag_uS']) for a in op)/len(op)*1e-6
            copen=[cs(f,1/(complex(a['Yreal_uS'],a['Yimag_uS'])*1e-6-y0)) for a in batch]
            if None not in copen:r['Cs_after_open_est_nF']=st.mean(copen)
        stats.append(r)
    save(ROOT/'summary.csv',stats)
    print(len(rows),'total frames,',len(checks),'groups, DFT max err',max(a['last_dft_maxerr_uVpk'] for a in checks),'uVpk, Cs max delta',max(a['last_Cs_diff_pF'] for a in checks if a['last_Cs_diff_pF']!=''),'pF')
    for r in stats:
        print(r['mode'],round(r['f_Hz'],3),r['set_mVrms'],r['gain'],r['frames'],*(f'{r[k]:.5f}' if r[k]!='' else '-' for k in ('Cs_mean_nF','Cs_sd_nF','phase_deg','open_Cp_est_pF','Cs_after_open_est_nF')))
if __name__=='__main__':analyze(int(sys.argv[1]))
