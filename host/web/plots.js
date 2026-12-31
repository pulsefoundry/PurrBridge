"use strict";
function createPlot() {
  const $ = id => document.getElementById(id);
  const canvas = $("chart"), plot = $("plot"), cursor = $("cursor"), ctx = canvas.getContext("2d");
  const style=getComputedStyle($("meter"));
  const color=token=>style.getPropertyValue("--"+token).trim();
  let left,right,grey,grid,origin;
  function palette() {
    left=color("trace"); right=color("trace2"); grey=color("dim");
    grid=color("grid"); origin=color("axis");
  }
  let points = [], overlay = [], config, bounds;
  const num = v => Number(v.toPrecision(4)).toString();
  const magLabel = z => {
    const [scale,unit]=z>=1e6?[1e6,"M"]:z>=1e4?[1000,"k"]:z<.1?[.001,"m"]:[1,""];
    return String(Number((z/scale).toPrecision(5)))+unit;
  };
  const amplitude = data => {
    const a = Math.max(.5, ...data.map(Math.abs)), p = 10**Math.floor(Math.log10(a));
    return [1,1.25,1.5,2,2.5,3,4,5,6,8,10,12].find(x => x*p > a*1.03)*p;
  };
  function text(s, x, y, align="center", color=grey) {
    ctx.fillStyle = color; ctx.textAlign=align; ctx.textBaseline="middle";
    ctx.fillText(s,x,y);
  }
  function path(ps,color,width=1) {
    ctx.beginPath(); ctx.strokeStyle=color; ctx.lineWidth=width;
    let on=false;
    for(const p of ps) {
      if (p == null) {on=false;continue;}
      if(on) ctx.lineTo(p[0],p[1]); else ctx.moveTo(p[0],p[1]);
      on=true;
    }
    ctx.stroke();
  }
  function formatFreq(f) { return f>=1000?num(f/1000)+"k":num(f); }
  function empty(title,msg,showExamples) {
    $("blankTitle").textContent=title;
    $("blankText").textContent=msg;
    $("blank").hidden=false;
    $("tryArchive").hidden=!showExamples;
    const {x0,x1,y0,y1}=bounds;
    for(let i=0;i<=16;i++) {
      const x=x0+(x1-x0)*i/16;
      path([[x,y0],[x,y1]],color("grid-empty"));
    }
    for(let i=0;i<=6;i++) {
      const y=y0+(y1-y0)*i/6;
      path([[x0,y],[x1,y]],color("grid-empty"));
    }
  }
  function draw() {
    if(!config || $("scope").hidden) return;
    palette();
    const {mode,m,items,sweep,connected,archive}=config;
    const w=plot.clientWidth, h=plot.clientHeight;
    if(!w||!h) return;
    const scale=window.devicePixelRatio || 1;
    canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale);
    ctx.setTransform(scale,0,0,scale,0,0);ctx.font="11.5px Menlo, monospace";
    ctx.lineCap="round";ctx.lineJoin="round";
    const wave=mode==="wave", freq=mode==="sweep";
    const x0=wave?(w>480?51:42):(w>480?63:54), x1=w-(wave?x0:43), y0=12, y1=h-23, ww=x1-x0, hh=y1-y0;
    bounds={x0,x1,y0,y1};overlay=[];points=[];cursor.hidden=true;
    $("blank").hidden=true;
    $("legend").innerHTML=wave?"<span>电压通道</span><span>跨阻通道</span>":"<span>|Z|</span><span>相位</span>";
    $("chartNote").textContent=wave?"ADC 交流分量 · 两轴均为 mV":freq?"横轴为实际频率 · Hz":"横轴为采样序号";
    $("chartRight").textContent=wave&&m?.wave?m.n+" 点 / 周期 · μs":wave?"同步采样":"左轴 Ω · 右轴 °";
    if(wave && !m?.wave) {
      if(m?.archive) return empty("此帧未保存波形","选择第 12 帧查看原始波形",false);
      return empty("等待采样", connected?"请确认接线后点击单次测量":"选择串口并连接电桥",!connected);
    }
    let count=4;
    if (wave) {
      const values=m.wave.map(([v,i])=>[(v*3300/4096-m.vdc/1000),(i*3300/4096-m.idc/1000)]);
      const av=amplitude(values.map(p=>p[0])),ai=amplitude(values.map(p=>p[1]));
      const duration=1e6/m.hz;
      for(let k=0;k<=count;k++) {
        const y=y0+hh*k/count, t=1-2*k/count;
        path([[x0,y],[x1,y]],k===2?origin:grid);
        text(num(t*av),x0-7,y,"right",left);text(num(t*ai),x1+7,y,"left",right);
      }
      for(let k=0;k<=8;k++) {
        const x=x0+ww*k/8;
        path([[x,y0],[x,y1]],grid);
        if(!(k%2)) text(num(duration*k/8),x,y1+14);
      }
      points=values.map(([v,i],j)=>[x0+ww*j/values.length,y0+hh*(.5-.5*v/av),y0+hh*(.5-.5*i/ai)]);
      overlay=values.map(([v,i],j)=>num(duration*j/values.length)+" μs\nV  "+num(v)+" mV\nI  "+num(i)+" mV");
    } else {
      const all = freq?sweep:items.slice(-100);
      const ok = all.filter(v=>v.valid && v.z>0);
      if (!ok.length) {
        if(freq && archive) return empty("历史批次为单一频率","选择采样波形或读数趋势查看",false);
        return empty(freq?"尚无有效扫频点":"暂无有效阻抗读数",
          freq?"完成扫频后显示阻抗与相位":"仅绘制信号充足、没有削顶的测量帧",false);
      }
      const mag = ok.map(a=>Math.log10(a.z));
      const lo=Math.min(...mag),hi=Math.max(...mag);
      const dz=Math.max((hi-lo)*.12,.0005);
      const logMin=lo-dz, logMax=hi+dz;
      let fmin=2,fmax=Math.log10(config.max||20000);
      const fx=f=>x0+ww*(Math.log10(f)-fmin)/(fmax-fmin);
      const tx=k=>x0+ww*(all.length===1?.5:k/(all.length-1));
      const phaseMax=ok.some(a=>Math.abs(a.phase)>100)?180:100;
      for(let k=0;k<=count;k++) {
        const y=y0+hh*k/count,t=1-k/count;
        path([[x0,y],[x1,y]],k===2?origin:grid);
        const z=10**(logMin+t*(logMax-logMin));
        text(magLabel(z),x0-7,y,"right",left);
        text(num((t*2-1)*phaseMax),x1+7,y,"left",right);
      }
      const ft=w>525?[100,200,500,1000,2000,5000,10000,20000]:[100,500,2000,10000,20000];
      const ticks=freq?ft.filter(f=>f<=config.max):Array.from({length:Math.min(5,all.length)},(_,j)=>Math.round(j*(all.length-1)/Math.max(1,Math.min(4,all.length-1))));
      for(const k of ticks) {
        const x=freq?fx(k):tx(k);
        path([[x,y0],[x,y1]],grid);
        text(freq?formatFreq(k):String(all[k].seq),x,y1+14);
      }
      points=all.map((a,j)=>a.valid?[freq?fx(a.hz):tx(j),y0+hh*(logMax-Math.log10(a.z))/(logMax-logMin),
        y0+hh*(.5-.5*a.phase/phaseMax)]:null);
      overlay=all.map(a=>a.valid?"#"+a.seq+"  "+num(a.hz)+" Hz\n|Z|  "+num(a.z)+" Ω\nθ   "+num(a.phase)+"°":null);
    }
    for (let i=1;i<=2;i++) {
      const col=i===1?left:right;
      if(i===2) ctx.setLineDash([6,4]);
      path(points.map(p=>p?[p[0],p[i]]:null),col,1.8);
      ctx.setLineDash([]);
      if(!wave && points.length<=32) {
        ctx.fillStyle=col;
        for (const p of points) if (p) {
          ctx.beginPath();ctx.arc(p[0],p[i],3,0,2*Math.PI);ctx.fill();
        }
      }
    }
  }
  canvas.addEventListener("mousemove",e=>{
    if(!points.length) return;
    let pick=-1,d=Infinity;
    points.forEach((p,i)=>{if(p && Math.abs(e.offsetX-p[0])<d){pick=i;d=Math.abs(e.offsetX-p[0]);}});
    if(pick<0 || d>32) {cursor.hidden=true;return;}
    cursor.textContent=overlay[pick]; cursor.hidden=false;
    const x=points[pick][0];
    cursor.style.left=Math.max(0,x+cursor.offsetWidth+16>plot.clientWidth?x-cursor.offsetWidth-10:x+10)+"px";
    cursor.style.top="5px";
  });
  canvas.addEventListener("mouseleave",()=>{cursor.hidden=true;});
  new ResizeObserver(draw).observe(plot);
  new MutationObserver(draw).observe(document.documentElement,{attributes:true,attributeFilter:["data-screen"]});
  return data=>{config=data;draw();};
}
