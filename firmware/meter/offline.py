"""Offline only. Model tests live in a temporary directory and never enter bench data."""
from meter import *
import ctypes as c, tempfile
with tempfile.TemporaryDirectory() as folder:
    d=Path(folder)
    so=d/'bridge.so'
    subprocess.run(['cc','-shared','-fPIC','-O2','bridge.c','-o',so],cwd=ROOT,check=True)
    lib=c.CDLL(str(so))
    t=(c.c_uint32*6)()
    lut=(c.c_uint16*1024)()
    frame=(c.c_uint16*1024)()
    ch=(c.c_int32*5)()
    for hz in (100,120,200,500,1000):
        assert lib.timing(t,hz,100)
        lib.sine_codes(t,lut)
        m,dt,_,mv,n,at=t
        assert 0<m<=1024 and m*dt==n*at
        f=8000000/(n*at)
        print(hz,round(f,3),m,dt,n,at,min(lut[:m]),max(lut[:m]))
        assert min(lut[:m])>=1872 and max(lut[:m])<=2224
        if hz!=1000:continue
        for g in [2,3]:
            v=0.26j
            i=-v/2*feedback(g,f)/10000
            head=struct.pack('<24I',0x50424d32,2,0,7,hz,mv,g,1,1,0,0,7,0x020000,10,1,0,*t,0,0)
            body=[]
            for z,name in [(v,'v'),(i,'i')]:
                for k in range(1024):
                    frame[k]=round(2048+(z*cmath.exp(2j*math.pi*k/n)).real*4096/3.3)
                lib.demodulate(frame,n,ch)
                body.extend(ch)
                (d/(name+'.bin')).write_bytes(bytes(frame))
            (d/'header.bin').write_bytes(head+struct.pack('<10i2I',*body,g,0)+bytes(528))
            r=parse(d)[0]
            assert abs(r['Rs_ohm']-10000)<15 and abs(r['Xs_ohm'])<15
    print('Offline timing and synthetic frame checks passed')
