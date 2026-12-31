/* PB2. The board controls the output gate. The host accepts only complete,
 * checksummed frames from the requested transaction, with the gate off. */
"use strict";
const PB = (() => {
  const flags = ["V_CLIP", "I_CLIP", "V_LOW", "I_LOW"];
  function requireThat(ok, message) { if (!ok) throw Error(message); }
  function crc(body) {
    let c = 0xffff;
    for (let i = 0; i < body.length; i++) {
      c ^= body.charCodeAt(i) << 8;
      for (let j = 0; j < 8; j++) c = ((c << 1) ^ (c & 0x8000 ? 0x1021 : 0)) & 0xffff;
    }
    return c.toString(16).toUpperCase().padStart(4, "0");
  }
  const packet = body => body + "*" + crc(body) + "\n";
  function decode(line) {
    const body = line.slice(0, -6);
    requireThat(line.length <= 1500 && /^[\x20-\x7e]+$/.test(body) && packet(body) === line,
      "串口校验未通过，请重新连接。");
    const a = body.split(",");
    requireThat(a[0] !== "ERR", "电桥拒绝了请求 · " + a.slice(1).join(" "));
    return a;
  }
  function ints(values) {
    requireThat(values.every(s => /^-?\d{1,10}$/.test(s)), "响应含有无效数字。");
    return values.map(Number);
  }
  function identity(s) {
    requireThat(s.length === 8 && s[0] === "PB2" && s[1] === "R1B" && /^2\.\d+\.\d+$/.test(s[2]),
      "未识别出 PurrBridge R1B 的 PB2 固件。");
    requireThat(s[6] === "READY", "启动自检未通过 · " + s[6]);
    const [clock, max, level] = ints(s.slice(3, 6));
    requireThat(((clock === 64000000 && max === 20000) || (clock === 8000000 && max === 1000)) &&
      level === 300 && ["FLASH", "RAM"].includes(s[7]), "固件参数不兼容。");
    return {version:s[2], clock, max, level, image:s[7]};
  }
  function status(s) {
    requireThat(s.length === 5 && s[0] === "S" && s[1] === "IDLE", "无法确认激励已关断，请检查设备。");
    const [captures, rejects, seq] = ints(s.slice(2));
    requireThat(seq >= 0 && seq <= 999999 && captures >= 0 && rejects >= 0, "计数异常。");
    return {captures, rejects, seq};
  }
  function measure(seq, hz, mv, gain, max) {
    requireThat([seq,hz,mv].every(Number.isInteger) && seq >= 1 && seq <= 999999 &&
      hz >= 100 && hz <= max && ["A","0","1","2","3"].includes(gain) &&
      ((mv >= 100 && mv <= 300) || (mv === 0 && gain === "0")), "频率、电平或挡位超出范围。");
    return ["M", seq, hz, mv, gain].join(",");
  }
  function parse(s, request, clock) {
    const [kind, seq, set, drive, gain] = request.split(",");
    requireThat(s.length === 22 && s[0] === "Z" && s[1] === seq && s[2] === kind && s[3] === set &&
      s[6] === drive && (gain === "A" || s[7] === gain) && s[21] === "IDLE", "响应与请求不符，或激励关断未确认。");
    const [ticks,n,mv,g,flag,vr,vi,ir,ii,vdc,idc,vl,vh,il,ih,dn,dt] = ints(s.slice(4,21));
    const hz = clock / (ticks*n);
    requireThat([32,64,128].includes(n) && g >= 0 && g <= 3 && flag >= 0 && flag < 16 &&
      ticks > 0 && ticks <= 65536 && dn > 0 && dn <= 1024 && dt > 0 && dt <= 65536 &&
      ticks*n === dn*dt && Math.abs(hz/Number(set)-1) <= .03 &&
      0 <= vl && vl <= vdc && vdc <= vh && vh <= 3300000 &&
      0 <= il && il <= idc && idc <= ih && ih <= 3300000 &&
      [vr,vi,ir,ii].every(a => Math.abs(a) < 4000000), "电桥返回的采样或时钟参数异常。");
    return evaluate({utc:new Date().toISOString(),seq:Number(seq),request:Number(set),hz,n,mv,gain:g,
      flag,vdc,idc,vl,vh,il,ih,vr,vi,ir,ii,ticks,dn,dt,bias:false});
  }
  function wave(s, frame) {
    requireThat(s.length === 3 + frame.n * 2 && s[0] === "W" && s[1] === String(frame.seq) && s[2] === String(frame.n),
      "波形与读数来自不同帧。");
    const a = ints(s.slice(3));
    requireThat(a.every(v => v >= 0 && v <= 4095), "波形超出 12 位 ADC 范围。");
    return Array.from({length:frame.n}, (_, i) => [a[2*i], a[2*i+1]]);
  }
  // The selected R || C is in series with the switch resistance.
  // Using the admittance directly avoids subtracting two large impedances.
  function phasors(m) {
    const {hz,gain:g,vr,vi,ir,ii} = m, w = 2*Math.PI*hz;
    let yr = 1/100000, yi = w*22e-12;
    if (g < 3) {
      const a = 1/[100,1000,10000][g], b = w*[330,100,33][g]*1e-12;
      const d = (1+3.7*a)**2 + (3.7*b)**2;
      yr += (a+3.7*(a*a+b*b))/d;
      yi += b/d;
    }
    const ar = ii*yi-ir*yr, ai = -ir*yi-ii*yr;
    // Peaks in µV (voltage ADC, gain 2) and µA (sign-corrected DUT current).
    return {vr,vi,ar,ai};
  }
  function evaluate(m) {
    const {flag,mv}=m, w=2*Math.PI*m.hz;
    const {vr,vi,ar,ai}=phasors(m);
    const v = Math.hypot(vr,vi)/(2*Math.SQRT2*1000), i = Math.hypot(ar,ai)/Math.SQRT2;
    const quality = flags.filter((_,j) => flag & (1<<j)).join("|") || "OK";
    const out = {...m, v, i, quality, valid:!!(v && i && !flag && mv)};
    if (!out.valid) return out;
    const den = 2*(ar*ar + ai*ai);
    const r = (vr*ar+vi*ai)/den, x = (vi*ar-vr*ai)/den;
    const z = Math.hypot(r,x), phase = Math.atan2(x,r) * 180 / Math.PI;
    return {...out,r,x,z,phase,rp:r>0?z*z/r:null,xp:x?z*z/x:null,
      cs:x<0?-1/(w*x):null,cp:x<0?-x/(w*z*z):null,ls:x>0?x/w:null,lp:x>0?z*z/(w*x):null,
      q:r>0?Math.abs(x/r):null,d:r>0 && x?Math.abs(r/x):null};
  }
  function replay(item) {
    return item.frames.map(([vr,vi,ir,ii,vdc,idc], index) => evaluate({
      ...item,frames:undefined,flag:0,archive:true,seq:index+1,utc:"2026-12-25",vr,vi,ir,ii,vdc,idc,
      wave:index===item.frames.length-1 ? item.wave : null
    }));
  }
  function csv(records) {
    const names = {utc:"UTC_or_date",source:"source",seq:"seq",request:"set_Hz",hz:"actual_Hz",mv:"drive_mVrms",
      gain:"gain",bias:"positive_bias",quality:"flags",z:"Z_ohm",phase:"phase_deg",r:"Rs_ohm",x:"Xs_ohm",
      cs:"Cs_F",ls:"Ls_H",q:"Q",d:"D",rp:"Rp_ohm",xp:"Xp_ohm",cp:"Cp_F",lp:"Lp_H",v:"V_mVrms",i:"I_uArms",
      vr:"Vre_uVpk",vi:"Vim_uVpk",ir:"Ire_uVpk",ii:"Iim_uVpk",vdc:"Vdc_uV",idc:"Idc_uV",
      n:"samples_per_period",ticks:"adc_ticks",dn:"dac_samples",dt:"dac_ticks"};
    const rows = [Object.values(names).join(",")];
    for (const data of records) {
      const t = {...data, source:data.archive?data.path:"PB2/"+data.image};
      rows.push(Object.keys(names).map(k => t[k] ?? "").join(","));
    }
    return rows.join("\r\n")+"\r\n";
  }
  function traceCSV(m) {
    requireThat(m?.wave?.length && m.wave.length===m.n,"当前记录未保留采样波形。");
    const rows=["UTC_or_date,source,seq,actual_Hz,gain,drive_mVrms,positive_bias,t_us,ADC1_V_code,ADC2_TIA_code"];
    for(let j=0;j<m.wave.length;j++) rows.push([m.utc,m.archive?m.path:"PB2/"+m.image,
      m.seq,m.hz,m.gain,m.mv,m.bias,j*1e6/(m.hz*m.n),...m.wave[j]].join(","));
    return rows.join("\r\n")+"\r\n";
  }
  return {crc,packet,decode,identity,status,measure,parse,wave,phasors,evaluate,replay,csv,traceCSV};
})();
if (typeof module === "object") module.exports = PB;
