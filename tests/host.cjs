"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path");
const pb = require("../host/web/bridge.js");
global.window = {};
require("../host/web/archive.js");
const samples=window.PB_ARCHIVE;
assert.equal(pb.crc("123456789"),"29B1");
assert.equal(pb.packet("S,IDLE,0,0,0"),"S,IDLE,0,0,0*1FCF\n");
assert.equal(pb.status(pb.decode("S,IDLE,0,0,0*1FCF\n")).seq,0);
assert.equal(pb.identity(pb.decode("PB2,R1B,2.0.0,64000000,20000,300,READY,FLASH*8D01\n")).max,20000);
assert.throws(()=>pb.identity(pb.decode(pb.packet("PB2,R1B,2.0.0,64000000,20000,300,HSE,FLASH"))));
assert.throws(()=>pb.decode("Z*0101\n"));
assert.throws(()=>pb.decode(pb.packet("ERR,RANGE")));
assert.throws(()=>pb.status(["S","ACTIVE","0","0","0"]));
for(const args of [[0,100,100,"0"],[1,100,0,"A"],[1,100,50,"0"],[1,100,301,"A"],[2,99,100,"0"],[2,20001,100,"0"],[1,100,200,"4"]])
  assert.throws(()=>pb.measure(...args,20000));
function close(a,b) {
  assert.ok(Math.abs(a-b)<=Math.max(1e-8,1e-9*Math.max(Math.abs(a),Math.abs(b))),a+" vs "+b);
}
const expected = JSON.parse(require("node:child_process").execFileSync("python3",["-B","-c",
  'import json,csv,zipfile,sys\nwith zipfile.ZipFile(sys.argv[1]) as z:\n print(json.dumps([list(csv.DictReader(z.read(k+"/frames.csv").decode().splitlines())) for k in sys.argv[2:]]))',
  path.resolve(__dirname,"../measurements/2026-12-25/raw.zip"),...samples.map(x=>x.path)],{encoding:"utf8"}));
let count=0;
for(const [i,item] of samples.entries()) {
  const rows=pb.replay(item);
  assert.equal(rows.length,12);
  assert.equal(pb.csv(rows).trim().split("\n").length,13);
  for(const [k,m] of rows.entries()) {
    assert.ok(m.valid);
    const ref=expected[i][k];
    for(const [a,b] of Object.entries({v:"Vdut_mVrms",i:"I_uArms",r:"Rs_ohm",x:"Xs_ohm",
        z:"Z_ohm",phase:"angle_deg",vdc:"Vdc_uV",idc:"Idc_uV"})) close(m[a],Number(ref[b]));
    if(m.r>0 && m.x) {
      close(m.rp,m.z*m.z/m.r);close(m.xp,m.z*m.z/m.x);close(m.d*m.q,1);
      if(m.cs) close(m.cp,m.cs/(1+m.d*m.d));
      if(m.ls) close(m.lp,m.ls*(1+m.d*m.d));
    }
    if(k<11) assert.throws(()=>pb.traceCSV(m));
    else assert.equal(pb.traceCSV(m).trim().split("\n").length,item.n+1);
    count++;
  }
}
assert.equal(count,96);
const raw = fs.readFileSync(path.resolve(__dirname,"../measurements/2026-12-31/usb.jsonl"),'utf8').trim().split('\n').map(JSON.parse);
let usb=0;
for(const b of raw) for(const a of b.rows.filter(v=>v.seq)) {
  const cmd=pb.measure(a.seq,a.requested_Hz,a.drive_mVrms,String(a.gain),b.info.max_Hz);
  const body=["Z",a.seq,"M",a.requested_Hz,a.adc_ticks,a.adc_n,a.drive_mVrms,a.gain,a.flags,
              a.Vre_uV,a.Vim_uV,a.Ire_uV,a.Iim_uV,a.Vdc_uV,a.Idc_uV,a.Vmin_uV,a.Vmax_uV,a.Imin_uV,
              a.Imax_uV,a.dac_n,a.dac_ticks,"IDLE"].join(",");
  const fields = pb.decode(pb.packet(body));
  const m=pb.parse(fields,cmd,b.info.clock);
  assert.ok(!m.valid && m.z==null);
  close(m.v,a.V_mVrms);close(m.i,a.I_uArms);close(m.hz,a.actual_Hz);
  const wave = pb.decode(pb.packet(["W",m.seq,m.n,...a.wave.flat()].join(",")));
  assert.deepEqual(pb.wave(wave,m),a.wave);
  assert.throws(()=>pb.wave(wave.slice(0,-2),m));
  for(const [field,v] of [[1,"0"],[4,"0"],[7,"4"],[8,"16"],[16,"9999999"],[21,"ACTIVE"]]) {
    const reject=fields.slice();reject[field]=v;
    assert.throws(()=>pb.parse(reject,cmd,b.info.clock));
  }
  usb++;
}
assert.equal(usb,67);
console.log("App: 96 archived readings, 67 PB2 frames, waveforms, export, series/parallel conversion and errors OK");
