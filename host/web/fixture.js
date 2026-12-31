"use strict";
// Kelvin fixture diagnostics. Never promote a low-signal channel to a valid DUT
// reading. Divide by the strong channel only, and retain the signed residual.
const Fixture = ((pb) => {
  const count=24;
  function point(kind,m) {
    if(!["open","short"].includes(kind) || m.bias || !Number.isFinite(m.hz) || m.hz<=0 ||
        !Number.isFinite(m.mv) || m.mv<100 || m.mv>300 || !Number.isInteger(m.gain) ||
        m.gain<0 || m.gain>3 || !Number.isInteger(m.flag) || m.flag<0 || m.flag>15)
      return {error:"需要有效的无偏置交流采样。"};
    if(m.flag&3) return {error:"通道削顶，请检查接线和电平。"};
    if((m.flag&12)===12) return {error:"两路信号都太低。请确认四根线均已插好，每只夹子的两片夹爪都接触金属。"};
    const {vr,vi,ar,ai}=pb.phasors(m);
    const v=Math.hypot(vr,vi)/(2000*Math.SQRT2), i=Math.hypot(ar,ai)/Math.SQRT2;
    if(!Number.isFinite(v+i)) return {error:"通道数据无效。"};
    const w=2*Math.PI*m.hz;
    // Gross wiring guards for this board, not component tolerance limits.
    if(kind==="open") {
      if((m.flag&4) || v < .60*m.mv || v > 1.25*m.mv)
        return {error:"开路端电压异常。请先取下元件，确认红黑夹分开、同色的电流端和取样端导通。"};
      if(m.gain!==3) return {error:"开路未进入 G3。请检查两夹之间是否仍有通路。"};
      const den=vr*vr+vi*vi;
      const re=2*(ar*vr+ai*vi)/den, im=2*(ai*vr-ar*vi)/den; // Y, S
      if(Math.hypot(re,im)>1.5e-6+w*150e-12)
        return {error:"开路电流偏大。请确认两夹分开、没有夹住元件或碰到其他导体。"};
      return {re,im,main:im/w*1e12,v,i}; // signed parallel capacitance, pF
    }
    if((m.flag&8) || i<3*m.mv || i>10*m.mv)
      return {error:"短路电流异常。请让四片夹爪都接触同一段短而粗的裸铜线。"};
    const den=2*(ar*ar+ai*ai);
    const re=(vr*ar+vi*ai)/den, im=(vi*ar-vr*ai)/den; // Z, Ω
    if(Math.hypot(re,im)>.5)
      return {error:"残余超过 0.5 Ω。请取下元件，检查短接片和四个接触点。"};
    return {re,im,main:re*1000,v,i}; // signed series resistance, mΩ
  }

  function analyze(kind,rows) {
    const first=rows[0], points=[];
    for(const m of rows) {
      if(m.hz!==first.hz || m.mv!==first.mv || m.gain!==first.gain)
        return {error:"频率、电平或挡位改变，已停止本次测试。"};
      const p=point(kind,m);
      if(p.error) return p;
      points.push(p);
    }
    if(!points.length) return {error:"还没有采样。"};
    const n=points.length;
    const mean=k=>points.reduce((s,p)=>s+p[k],0)/n;
    const main=mean("main"), re=mean("re"), im=mean("im");
    const sd=n>1?Math.sqrt(points.reduce((s,p)=>s+(p.main-main)**2,0)/(n-1)):null;
    return {n,main,re,im,abs:Math.hypot(re,im),sd,v:mean("v"),i:mean("i"),
      weak:sd!==null && Math.abs(main)<=3*sd/Math.sqrt(n)};
  }

  function csv(kind,rows,status) {
    const headings=["UTC_or_date","source","seq","fixture","batch_state","set_Hz","actual_Hz",
      "drive_mVrms","gain","flags","V_mVrms","I_uArms","Vre_uVpk","Vim_uVpk","Ire_uVpk","Iim_uVpk",
      "Gopen_S","Bopen_S","Copen_pF","Rshort_ohm","Xshort_ohm"];
    const lines=[headings.join(",")];
    for(const m of rows) {
      const p=point(kind,m);
      const open=kind==="open" && !p.error, short=kind==="short" && !p.error;
      lines.push([m.utc,"PB2/"+m.image,m.seq,kind,status,m.request,m.hz,m.mv,m.gain,m.quality,
        m.v,m.i,m.vr,m.vi,m.ir,m.ii,open?p.re:"",open?p.im:"",open?p.main:"",
        short?p.re:"",short?p.im:""].join(","));
    }
    return lines.join("\r\n")+"\r\n";
  }
  return {count,point,analyze,csv};
})(typeof module==="object"?require("./bridge.js"):PB);
if(typeof module==="object") module.exports=Fixture;
