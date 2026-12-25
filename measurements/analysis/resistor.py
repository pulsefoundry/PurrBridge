"""Summarize all successful capture transactions. Existing samples only."""
from meter import *
def summary(group):
    batches=[]
    for d in (ROOT/'data').iterdir():
        if not (d/'header.bin').exists():continue
        rows=parse(d)
        flag='|'.join(sorted(set(q['flags'] for q in rows)))
        vals=[q['Rs_ohm'] for q in rows if q['Rs_ohm']!='']
        r=rows[-1]
        n=struct.unpack_from('<I',(d/'header.bin').read_bytes(),80)[0]
        data=[codes(d,s) for s in ('v','i')]
        D=[dft(x,n) for x in data]
        dft_err=max(abs(D[0]-complex(r['Vre_uVpk'],r['Vim_uVpk'])),abs(D[1]-complex(r['Ire_uVpk'],r['Iim_uVpk'])))
        def avg(name):return st.mean(q[name] for q in rows)
        line=dict(ticket=r['ticket'],label=d.name,hz=r['f_Hz'],set_mVrms=r['set_mVrms'],gain=r['g'],frames=len(rows),flags=flag,Vadc_mVpk=avg('Vadc_mVpk'),TIA_mVpk=avg('TIA_mVpk'),Vdut_mVrms=avg('Vdut_mVrms'),I_uArms=avg('I_uArms'),Rs_mean='',Rs_std='',Rs_min='',Rs_max='',Xs_mean='',Z_abs_mean='',angle_deg='',DFT_maxerr_uVpk_last=dft_err)
        if len(vals)==len(rows):
            line.update(Rs_mean=st.mean(vals),Rs_std=st.stdev(vals) if len(vals)>1 else '',Rs_min=min(vals),Rs_max=max(vals),Xs_mean=avg('Xs_ohm'),Z_abs_mean=avg('Z_ohm'),angle_deg=avg('angle_deg'))
        for x,z,ch in zip(data,D,('V','TIA')):
            dc=st.mean(x)
            residual=[(q-dc)*3300/4096-(z*cmath.exp(2j*math.pi*k/n)).real/1000 for k,q in enumerate(x)]
            line[ch+'_residual_mVrms_last']=st.pstdev(residual)
            line[ch+'_residual_max_mV_last']=max(map(abs,residual))
        if group in ('10R','100R'):
            is_ref = group=='100R'
            target = 99.99 if is_ref else 10.0
            line['reference_ohm' if is_ref else 'nominal_ohm'] = target
            delta = line['Rs_mean']-target if line['Rs_mean']!='' else ''
            line['deviation_ohm'] = delta
            line['deviation_pct'] = (delta/target*100 if is_ref else delta*10) if delta!='' else ''
        batches.append(line)
    batches.sort(key=lambda x:x['ticket'])
    save(ROOT/'summary.csv',batches)
    return batches
if __name__=='__main__':summary(sys.argv[1])
