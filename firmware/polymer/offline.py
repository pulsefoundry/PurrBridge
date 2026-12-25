from meter import *
import ctypes as ct,tempfile
with tempfile.TemporaryDirectory() as td:
 d=Path(td)
 subprocess.run(['cc','-shared','-fPIC','-O2','bridge.c','-o',str(d/'test.so')],cwd=ROOT,check=True)
 lib=ct.CDLL(str(d/'test.so'))
 t=(ct.c_uint32*6)()
 lut=(ct.c_uint16*1024)()
 assert not lib.timing(t,120,201)
 for mv in (100,150,200):
  for hz in (100,120,200,500,1000):
   assert lib.timing(t,hz,mv)
   m,dt,_,_,n,at=t
   assert 0<m<=1024 and m*dt==n*at and not m%2
   lib.sine_codes(t,lut)
   assert min(lut[:m])>=2130 and max(lut[:m])<=2834 and st.mean(lut[:m])==2482
   frame=(ct.c_uint16*1024)()
   ch=(ct.c_int32*5)()
   f=8000000/(at*n)
   z=complex(0.05,-1/(math.tau*f*47e-6))
   i=mv/1000*0.9515*math.sqrt(2)/(147+z)
   a=[]
   for s,dc in [(2*z*i,2.314),(-i*feedback(0,f),1.647)]:
    for k in range(1024): frame[k]=round((dc+(s*cmath.exp(2j*math.pi*k/n)).real)*4096/3.3)
    lib.demodulate(frame,n,ch)
    assert abs(complex(ch[0],ch[1])-dft(frame,n))<20
    a.append(complex(ch[0],ch[1]))
   zm=-0.5*feedback(0,f)*a[0]/a[1]
   val=-1e6/(math.tau*f*zm.imag)
   print(hz,mv,m,n,round(f,4),min(lut[:m]),max(lut[:m]),'synthetic uF',round(val,3))
   if hz<=200:assert abs(val-47)<0.4
