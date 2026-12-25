"""Offline, short-circuit diagnostics only. Keep V_LOW visible and normal impedance blank."""
from meter import *
from collections import defaultdict
import contextlib,io

def process():
    rows=[]
    for path in sorted((ROOT/'data').iterdir()):
        if not (path/'header.bin').is_file():continue
        with contextlib.redirect_stdout(io.StringIO()):
            data=parse(path)
        raw=(path/'header.bin').read_bytes()
        n=struct.unpack_from('<I',raw,80)[0]
        last=data[-1]
        dv=dft(codes(path,'v'),n)
        di=dft(codes(path,'i'),n)
        err=max(abs(dv-complex(last['Vre_uVpk'],last['Vim_uVpk'])),abs(di-complex(last['Ire_uVpk'],last['Iim_uVpk'])))
        for q in data:
            f=q['f_Hz']
            v=complex(q['Vre_uVpk'],q['Vim_uVpk'])/(2*math.sqrt(2))
            i=-complex(q['Ire_uVpk'],q['Iim_uVpk'])/(math.sqrt(2)*feedback(q['g'],f))
            on=q['set_mVrms']!=0
            assert q['g']==0 and q['flags']==('V_LOW' if on else 'V_LOW|I_LOW')
            z=1000*v/i if on else None
            rows.append(dict(setup=('B' if path.name.startswith('second_') else 'A'),ticket=q['ticket'],frame=q['index'],label=path.name,f_Hz=f,set_mVrms=q['set_mVrms'],g=q['g'],flags=q['flags'],Vreal_uVrms=v.real,Vimag_uVrms=v.imag,Vmag_uVrms=abs(v),I_uArms=abs(i) if on else '',Rdiag_mohm=z.real if on else '',Xdiag_mohm=z.imag if on else '',dft_err_uVpk_last=err if q is last else ''))
    rows.sort(key=lambda q:(q['ticket'],q['frame']))
    save(ROOT/'residual-frames.csv',rows)
    def describe(rows):
        r=rows[0]
        avg=lambda key:st.mean(a[key] for a in rows)
        s=lambda key:st.stdev(a[key] for a in rows)
        on=r['set_mVrms']!=0
        d=dict(setup=r['setup'],f_Hz=r['f_Hz'],set_mVrms=r['set_mVrms'],g=r['g'],flags=r['flags'],N=len(rows),Vmag_mean_uVrms=avg('Vmag_uVrms'),Vvector_abs_uVrms=abs(complex(avg('Vreal_uVrms'),avg('Vimag_uVrms'))),I_mean_mArms='',Rdiag_mean_mohm='',Rdiag_sd_mohm='',Xdiag_mean_mohm='',Xdiag_sd_mohm='',Zdiag_vector_abs_mohm='')
        if on:
            d.update(I_mean_mArms=avg('I_uArms')/1e3,Rdiag_mean_mohm=avg('Rdiag_mohm'),Rdiag_sd_mohm=s('Rdiag_mohm'),Xdiag_mean_mohm=avg('Xdiag_mohm'),Xdiag_sd_mohm=s('Xdiag_mohm'),Zdiag_vector_abs_mohm=abs(complex(avg('Rdiag_mohm'),avg('Xdiag_mohm'))))
        return d
    batches=defaultdict(list)
    conditions=defaultdict(list)
    for q in rows:
        batches[q['ticket']].append(q)
        conditions[(q['setup'],q['f_Hz'],q['set_mVrms'])].append(q)
    save(ROOT/'batches.csv',[dict(ticket=k,**describe(v)) for k,v in batches.items()])
    save(ROOT/'summary.csv',[describe(conditions[k]) for k in sorted(conditions)])
    print('total',len(rows),'enabled',sum(bool(q['set_mVrms']) for q in rows),'DFT err uVpk',max(q['dft_err_uVpk_last'] for q in rows if q['dft_err_uVpk_last']!=''))
if __name__=='__main__':process()
