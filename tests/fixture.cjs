"use strict";
// No serial I/O. Compare the signed diagnostic estimates with the independent
// bench summaries, including runs which ordinary DUT mode correctly rejects.
const assert=require("node:assert/strict");
const path=require("node:path");
const pb=require("../host/web/bridge.js");
const fx=require("../host/web/fixture.js");
const raw=JSON.parse(require("node:child_process").execFileSync("python3",["-B","-c",String.raw`
import csv, json, zipfile, sys, io, pathlib
folder=pathlib.Path(sys.argv[1])
groups=[]
with zipfile.ZipFile(folder/'raw.zip') as z:
    for name in sorted(z.namelist()):
        if name.endswith('/frames.csv') and (name.startswith('SHORT/') or name=='SWD/open_g3/frames.csv'):
            groups.extend(csv.DictReader(io.StringIO(z.read(name).decode())))
with next(folder.glob('*SHORT*.csv')).open() as f:
    print(json.dumps([groups,list(csv.DictReader(f))]))
`,path.resolve(__dirname,"../measurements/2026-12-25")],{encoding:"utf8"}));
const rows=raw[0].map(r=>pb.evaluate({
  hz:+r.f_Hz,mv:+r.set_mVrms,gain:+r.g,seq:+r.index,flag:r.flags==="I_LOW"?8:r.flags==="V_LOW"?4:12,
  vr:+r.Vre_uVpk,vi:+r.Vim_uVpk,ir:+r.Ire_uVpk,ii:+r.Iim_uVpk,bias:false,
  setup:r.label==="open_g3"?"open":r.label.startsWith("second_")?"B":"A"
}));
function near(x,y,tol=1e-8){assert.ok(Math.abs(x-y)<tol,x+" vs "+y);}
let short=0,off=0;
for(const group of raw[1]) {
  const batch=rows.filter(r=>r.setup===group.setup && r.hz===+group.f_Hz && r.mv===+group.set_mVrms);
  assert.equal(batch.length,+group.N);
  assert.ok(batch.every(r=>!r.valid && r.z==null));
  const result=fx.analyze("short",batch);
  if(!+group.set_mVrms){assert.ok(result.error);off+=batch.length;continue;}
  near(result.main,+group.Rdiag_mean_mohm);
  near(result.sd,+group.Rdiag_sd_mohm);
  near(result.im*1000,+group.Xdiag_mean_mohm);
  near(result.abs*1000,+group.Zdiag_vector_abs_mohm);
  near(result.i/1000,+group.I_mean_mArms);
  short+=result.n;
}
assert.equal(short,288);assert.equal(off,48);
const opens=rows.filter(r=>r.setup==="open");
assert.equal(opens.length,4);
const open=fx.analyze("open",opens);
assert.ok(!open.error && opens.every(r=>!r.valid && !r.z));
const reference=opens.map(m=>{
  // Independently divide the phasors, then apply the permanent 100k || 22pF branch.
  const den=m.vr*m.vr+m.vi*m.vi;
  const a=-2*(m.ir*m.vr+m.ii*m.vi)/den,b=-2*(m.ii*m.vr-m.ir*m.vi)/den;
  return 22*a+b*1e7/(2*Math.PI*m.hz);
});
near(open.main,reference.reduce((s,y)=>s+y,0)/reference.length);
near(open.sd,Math.sqrt(reference.reduce((s,y)=>s+(y-open.main)**2,0)/(reference.length-1)));
const o=opens[0],s=rows.find(m=>m.setup==="A" && m.mv>0);
const invalid=(mode,m)=>assert.ok(fx.point(mode,m).error);
invalid("open",s); invalid("short",o);
for (const [kind,m] of [["open",o],["short",s]]) {
  for(const f of [1,2,3,12,15]) invalid(kind,{...m,flag:f});
  for(const extra of [{mv:0},{bias:true},{hz:0},{vr:NaN},{ii:Infinity}])invalid(kind,{...m,...extra});
  assert.ok(fx.analyze(kind,[m,{...m,hz:m.hz*2}]).error);
  assert.ok(fx.analyze(kind,[m,{...m,mv:m.mv+50}]).error);
  assert.ok(fx.analyze(kind,[m,{...m,gain:1}]).error);
  assert.ok(fx.analyze(kind,[]).error);
  const csv=fx.csv(kind,[m],"complete").trim().split("\r\n");
  assert.equal(csv.length,2);
  assert.equal(csv[0].split(",").length,csv[1].split(",").length);
  assert.ok(csv[1].includes(m.quality));
}
invalid("open",{...o,vr:0,vi:0}); invalid("short",{...s,ir:0,ii:0});
invalid("open",{...o,ir:30000,ii:30000,flag:0});
invalid("short",{...s,vr:100000,vi:100000,flag:0});
near(fx.point("open",{...o,ir:0,ii:0}).main,0);
near(fx.point("short",{...s,vr:0,vi:0}).main,0);
assert.equal(fx.analyze("open",[o,{...o,ir:-o.ir,ii:-o.ii}]).weak,true);
assert.equal(fx.analyze("short",[s,{...s,vr:-s.vr,vi:-s.vi}]).weak,true);
console.log("Fixture: 288 SHORT and 4 OPEN archive frames, 48 gate-off rejections, signed zeros, bad wiring and mixed batches OK");
