"use strict";
const $ = id => document.getElementById(id);
const bridge = window.webkit?.messageHandlers?.bridge;
const native = (op,arg="") => bridge.postMessage({op,arg});
const wait = ms => new Promise(resolve=>setTimeout(resolve,ms));
const presets = [100,120,200,500,1000,2000,5000,10000,20000];
const historyItems = window.PB_ARCHIVE;
const draw = createPlot();
const limit = 5000;
const names = {Z:"阻抗模值",R:"等效电阻",C:"等效电容",L:"等效电感"};
const unit = {Z:"Ω",R:"Ω",C:"F",L:"H"};
let info=null, status=null, seq=0, busy=false, run="", stopping=false, archive=false,
    current=null, past=null, items=[], shots=[], sweep=[], chart="read", disconnected=false;
let serialPort=null, reader=null, writer=null;
function say(s) {
  $("notice").hidden=!s;
  $("notice").querySelector("span").textContent=s||"";
}
function addOption(el,value,title) { el.add(new Option(title,value)); }
function active(parent,prop,selected) {
  for (const b of $(parent).querySelectorAll("button")) {
    const on=b.dataset[prop]===selected;
    b.classList.toggle("active",on);
    b.setAttribute("aria-pressed",String(on));
  }
}
function human(x, u, digits=5, fixedWidth=false) {
  if(!Number.isFinite(x)) return ["—",u];
  const prefixes={"-12":"p","-9":"n","-6":"µ","-3":"m","0":"","3":"k","6":"M","9":"G"};
  const exp=x===0?0:Math.max(-12,Math.min(9,Math.floor(Math.log10(Math.abs(x))/3)*3));
  const number=(x/10**exp).toPrecision(digits);
  // Keep trailing zeros on the main display so its decimal point stays put.
  const text=fixedWidth?number:String(Number(number));
  return [text.replace("-","−"),prefixes[String(exp)]+u];
}
function q(x,u,d=4) { return Number.isFinite(x)?human(x,u,d).join(" "):"—"; }
function freq(f) {return Number(f.toFixed(3)).toString()+" Hz";}
function theta(m) { return m?.valid?m.phase.toFixed(2).replace("-","−"):"—"; }
function state(m) {
  if (!m) return info?"已连接 · 激励已关":"未连接";
  if (!m.mv) return "关断采样";
  if (m.flag&3) return (m.flag&3)===3?"双通道过载":m.flag&1?"电压削顶":"电流削顶";
  if ((m.flag&12)===12) return "双路信号低 · 检查夹具";
  if (m.flag&8) return "电流低 · 可能开路";
  if (m.flag&4) return "电压低 · 检查短路";
  return m.valid?"有效":"信号不足";
}
function field(m) {
  const model=$("model").value;
  let tag=$("quantity").value;
  if(tag==="auto") {
    tag=!m?.valid?"Z":Math.abs(m.phase)<15?"R":m.phase>45?"L":m.phase< -45?"C":"Z";
  }
  const key=tag==="Z"?"z":(tag==="R"&&model==="s"?"r":tag.toLowerCase()+model);
  const symbol=tag==="Z"?"|Z|":tag+model;
  return {tag,key,symbol};
}
function display() {
  const m=archive?past:current;
  const {tag,key,symbol}=field(m);
  const on=!!(archive||info);
  $("meter").dataset.page=chart;
  $("scope").hidden=!["wave","trend","sweep"].includes(chart);
  $("log").hidden=chart!=="log";
  $("details").hidden=chart!=="detail";
  $("primaryTag").textContent=symbol;
  $("readingLabel").textContent=names[tag];
  const [value,units]=human(m?.[key],unit[tag],5,true);
  drawDigits($("reading"),$("number"),value);
  $("unit").textContent=units;
  drawDigits($("phase"),$("angle"),theta(m));
  const tone=archive?"recall":!info?"":m?.mv && !m?.valid?"warn":"live";
  $("state").className="state "+tone;
  let title=archive?"回放  "+m.seq+" / "+shots.length:run?(stopping?"等候关断":"采集中"):
    !info?(m?"断开 · 保留读数":disconnected?"已断开":"未连接"):
    !m?"已连接 · 激励已关":(m!==items.at(-1)||m.seq!==seq?"保留 #"+m.seq+"  ":"")+
    (m.valid?"激励已关":state(m));
  if(on && m?.valid && !Number.isFinite(m[key])) title+=" · 模型不适用";
  else if(!archive && info && !run && capacitiveLoss(m,tag)) {
    title+=" · 高损耗，见 F5";
    $("state").className="state warn";
  }
  $("stateText").textContent=title;
  const setHz=$("hz").checkValidity()?$("hz").value+" Hz":"— Hz";
  const gain=$("gain").value==="A"?"AUTO":"G"+$("gain").value;
  $("sampleTag").textContent=m?freq(m.hz)+"   "+m.mv+" mV   G"+m.gain:
    "预置   "+setHz+"   "+$("level").value+" mV   "+gain;
  const metrics=$("metrics");
  const p=$("model").value==="p";
  const cards=[
    tag==="R" ? ["阻抗模值 · |Z|",q(m?.z,"Ω",5)]:[p?"并联电阻 · Rp":"串联电阻 · Rs",q(p?m?.rp:m?.r,"Ω",5)],
    [p?"并联电抗 · Xp":"串联电抗 · Xs",q(p?m?.xp:m?.x,"Ω")],
    [m && (m.flag&5)?"电压通道 · "+(m.flag&1?"削顶":"低信号"):"端电压 · RMS",m && (m.flag&5)?"—":q(m?.v/1000,"V")],
    [m && (m.flag&10)?"电流通道 · "+(m.flag&2?"削顶":"低信号"):"电流 · RMS",m && (m.flag&10)?"—":q(m?.i/1e6,"A")]
  ];
  metrics.replaceChildren();
  for(const [a,b] of cards) {
    const div=document.createElement("div"),t=document.createElement("span"),v=document.createElement("b");
    t.textContent=a;v.textContent=b;div.append(t,v);metrics.append(div);
  }
  $("exportWave").disabled=!m?.wave||!!run;
  if(m) updateDetail(m,symbol,key,unit[tag]);
  else {
    $("detailGrid").replaceChildren();
    $("detailNote").textContent="暂无测量参数";
  }
  $("firmware").textContent=archive?"SWD  /  8 MHz  /  离线回放":info?
    "R1B · v"+info.version+" · "+info.image+" · "+info.clock/1e6+" MHz · "+(run?"采集中":"IDLE"):"R1B  /  USB  /  PB2";
  draw({mode:chart,m,items:archive?shots:items,sweep:archive?[]:sweep,archive,connected:!!info,max:info?.max??20000});
}
// D >= 0.5 gives Cs / Cp >= 1.25. This is a display hint, not a pass/fail test.
function capacitiveLoss(m,tag) {
  return m?.valid && m.x<0 && m.d>=.5 && (tag==="C" || (tag==="Z" && m.phase<=-15));
}
function updateDetail(m,symbol,key,u) {
  const grid=$("detailGrid");
  grid.replaceChildren();
  $("detailNote").textContent="未补偿夹具与通道相位。小电抗或小电阻下，Q、D 仅供参考。";
  if(m.valid && m.x<0 && (symbol.startsWith("C") || m.phase<=-15)) {
    const values="Cs "+q(m.cs,"F",5)+"　Cp "+q(m.cp,"F",5)+"　";
    $("detailNote").textContent=values+(m.r<0?"负实部可能来自相位误差，勿作 ESR。":
      m.d>=.5?"损耗大，串并联读数差异明显。请核对频率与接触。":"未补偿夹具与通道相位。");
  }
  const reactive=m.valid && Math.abs(m.phase)>1 && m.r>0;
  const ratio=x=>reactive&&Number.isFinite(x)?String(Number(x.toPrecision(4))):"—";
  const data=[
    ["序号","#"+m.seq],["通道状态",m.quality],
    ["模值 |Z|",q(m.z,"Ω",6)],["频率",freq(m.hz)],
    ["品质因数 Q",ratio(m.q)],["损耗因数 D",ratio(m.d)],
    ["电压通道直流",q(m.vdc/1e6,"V",5)],["跨阻通道直流",q(m.idc/1e6,"V",5)],
    ["端电压基波估计",q(m.v/1e3,"V")],["电流基波估计",q(m.i/1e6,"A")],
    ["ADC 采样率",q(m.n*m.hz,"Hz",5)],["每周期采样",m.n+" 对"]
  ];
  for(const [title,value] of data) {
    const e=document.createElement("div"),b=document.createElement("b");
    e.textContent=title;b.textContent=value;e.append(b);grid.append(e);
  }
  if(archive) {
    $("prevFrame").disabled=m.seq===1;
    $("nextFrame").disabled=m.seq===shots.length;
    $("frameNum").textContent=m.seq+" / "+shots.length;
    const xs=shots.map(a=>a[key]).filter(Number.isFinite);
    const complete=xs.length===shots.length;
    const mean=complete?xs.reduce((a,b)=>a+b,0)/xs.length:NaN;
    const sd=complete?Math.sqrt(xs.reduce((s,y)=>s+(y-mean)**2,0)/(xs.length-1)):NaN;
    const stats=$("statistics");
    stats.replaceChildren();
    for (const [title,val] of [[symbol+" 均值",q(mean,u,5)],["标准差",q(sd,u,3)]]) {
      const name=document.createElement("dt"),value=document.createElement("dd");
      name.textContent=title;value.textContent=val;stats.append(name,value);
    }
  }
}
function table() {
  const data=archive?shots:items;
  $("count").textContent=data.length;
  $("recordNote").textContent=archive?"仅末帧含波形":
    data.length>100?"显示最近 100 条 · 导出全部":"";
  $("export").disabled=!data.length || !!run;
  $("clear").disabled=archive||!items.length||!!run;
  $("clear").hidden=archive;
  $("exportWave").classList.toggle("push",archive);
  $("emptyTable").hidden=!!data.length;
  const rows=document.createDocumentFragment();
  for(const m of data.slice(-100).reverse()) {
    const tr=document.createElement("tr");
    tr.tabIndex=0;
    if(m===(archive?past:current)) tr.className="selected";
    const cols=["#"+m.seq,freq(m.hz),m.mv+" mV","G"+m.gain,q(m.z,"Ω",5),m.valid?theta(m)+"°":"—",
                q(m.r,"Ω",5),q(m.x,"Ω",4),state(m)];
    for(const name of cols) tr.insertCell().textContent=name;
    if(!m.valid) tr.lastChild.className="flag";
    tr.title=(m.archive?m.path:m.utc)+" · "+m.quality;
    tr.onclick=()=>{
      if (run) return;
      if (archive) past=m; else current=m;
      for (const r of $("rows").children) r.classList.toggle("selected",r===tr);
      display();
    };
    tr.onkeydown=e=>{if(e.key==="Enter")tr.click();};
    rows.append(tr);
  }
  $("rows").replaceChildren(rows);
}
function sync() {
  const locked=busy||!!run;
  $("fixtures").hidden=archive;
  $("fixtures").disabled=locked;
  $("liveSettings").hidden=$("connection").hidden=archive;
  $("archival").hidden=$("archives").hidden=!archive;
  $("actions").hidden=archive||!!run;
  $("running").hidden=!run;
  $("frameControl").hidden=!archive;
  $("stop").disabled=stopping;
  $("connect").querySelector("span").textContent=info?"断开连接":"连接电桥";
  $("connect").disabled=locked||(!info&&!$("port").value);
  $("connect").classList.toggle("primary",!info);
  $("refreshPorts").disabled=locked||!!info;
  $("port").disabled=locked||!!info;
  $("safety").textContent=archive?"历史数据 · 仅末帧含波形":"无直流偏置 · 仅接已放电的无极性无源器件";
  $("hz").max=String(info?.max??20000);
  $("freqHint").textContent="100 Hz – "+(info?.max??20000)/1000+" kHz";
  $("sweep").querySelector("span").textContent=info?.max===1000?"五点扫频":"九点扫频";
  for (const el of document.querySelectorAll("#liveSettings input,#liveSettings select,#liveSettings button,#mode button"))
    el.disabled=locked||(Number(el.dataset.hz)>(info?.max??20000));
  for(const el of document.querySelectorAll("#actions button")) el.disabled=locked||!info;
  active("mode","mode",archive?"history":"live");
  active("freqPresets","hz",$("hz").value);
  active("charts","chart",chart);
  display(); table();
}
function selectChart(mode) {
  chart=mode;
  active("charts","chart",chart);
  display();
}
function selectArchive() {
  const it=historyItems[Number($("sample").value)];
  shots=PB.replay(it);past=shots.at(-1);
  const index=Number($("sample").value);
  $("sampleIndex").textContent=(index+1)+" / "+historyItems.length;
  $("sampleDetail").textContent=it.bias?"正偏置":"交流";
  $("prevSample").disabled=index===0;
  $("nextSample").disabled=index===historyItems.length-1;
  sync();
}
function recallSample(step) {
  if(!archive) return;
  const next=Number($("sample").value)+step;
  if(next<0||next>=historyItems.length) return;
  $("sample").value=String(next);
  selectArchive();
}
function recallFrame(seq,showWave=false) {
  if(!archive || !shots[seq-1]) return;
  past=shots[seq-1];
  if(showWave) selectChart("wave"); else display();
  table();
}
function changeMode(b) {
  if(busy||run||b===archive) return;
  archive=b;
  if(chart==="sweep") chart="read";
  say("");
  if(b) selectArchive();else sync();
}
async function findPorts() {
  busy=true; say("");sync();
  const menu=$("port"),prev=menu.value;
  menu.replaceChildren();
  try {
    if(bridge) {
      const found=await native("ports");
      if(!found.length) addOption(menu,"","未检测到 CH340");
      if(found.length>1) addOption(menu,"","选择电桥串口");
      for(const path of found) addOption(menu,path,path.replace("/dev/cu.",""));
      if(found.includes(prev)) menu.value=prev;
    } else if(navigator.serial) addOption(menu,"web","选择串口");
    else addOption(menu,"","需使用 Mac 应用");
  } catch(e){say(e.message||String(e));}
  finally {busy=false;sync();}
}
async function closeLink() {
  info=null;status=null;disconnected=true;
  try {
    if(bridge) await native("close");
    if(reader) {try{await reader.cancel();} finally{reader.releaseLock();}}
    writer?.releaseLock();
    if(serialPort) await serialPort.close();
  }catch(e){say("关闭串口时发生异常，请检查 USB 连接。");}
  finally{reader=writer=serialPort=null;}
}
async function query(body) {
  const request=body==="ID?"||body==="S?"?body+"\n":PB.packet(body);
  if (bridge) return PB.decode(await native("exchange",request));
  let timer;
  const line=async()=>{
    await writer.write(new TextEncoder().encode(request));
    let data="";
    while (data.length<=1500) {
      const r=await reader.read();
      if (r.done) throw Error("电桥已断开。");
      data+=new TextDecoder().decode(r.value);
      if(data.includes("\n")) return PB.decode(data);
    }
    throw Error("串口响应过长。");
  };
  try {
    return await Promise.race([line(),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error("等待电桥应答超时。")),2500);})]);
  } finally {clearTimeout(timer);}
}
async function connect() {
  if(busy||run) return;
  busy=true; say("");sync();
  try {
    if(info){await closeLink();return;}
    if(bridge) await native("connect",$("port").value);
    else {
      serialPort=await navigator.serial.requestPort({filters:[{usbVendorId:0x1a86,usbProductId:0x7523}]});
      await serialPort.open({baudRate:115200,dataBits:8,stopBits:1,parity:"none",flowControl:"none"});
      writer=serialPort.writable.getWriter();reader=serialPort.readable.getReader();
      await wait(120);
    }
    const id=PB.identity(await query("ID?"));
    status=PB.status(await query("S?"));seq=status.seq;
    info=id;
    if(Number($("hz").value)>id.max) $("hz").value=1000;
    disconnected=false;
    current=null;chart="read";
  } catch(e) {
    await closeLink();
    if(e.name!=="NotFoundError") say("连接失败。"+(e.message||String(e)));
  } finally {
    busy=false;sync();
  }
}
async function capture(hz,mv,gain) {
  seq=seq%999999+1;
  const command=PB.measure(seq,hz,mv,gain,info.max);
  const row=PB.parse(await query(command),command,info.clock);
  row.image=info.image;
  row.wave=PB.wave(await query("W,"+seq),row);
  const next=PB.status(await query("S?"));
  if(next.seq!==seq || next.captures!==status.captures+1 || next.rejects!==status.rejects)
    throw Error("设备计数与请求不一致，可能发生了复位。");
  status=next;
  return row;
}
async function start(kind) {
  if(!info||run||busy||archive) return;
  const hz=Number($("hz").value);
  const frequencies=kind==="sweep"?presets.filter(f=>f<=info.max):[hz];
  if (kind!=="sweep" && (!Number.isInteger(hz)||hz<100||hz>info.max)) {
    say("频率应为 100 到 "+info.max+" 之间的整数，单位为 Hz。");$("hz").focus();return;
  }
  const mv=kind==="baseline"?0:Number($("level").value),g=kind==="baseline"?"0":$("gain").value;
  if(items.length+frequencies.length>limit){say("本次记录最多 5,000 条。请导出并清空后继续。");return;}
  run=kind;stopping=false;say("");
  if(kind==="sweep") {sweep=[];chart="sweep";}
  else if(chart==="sweep") chart="read";
  $("progress").textContent="正在采样，暂时不要换件。";
  sync();
  try {
    for(let index=0;!stopping;index++) {
      const f=frequencies[index%frequencies.length];
      $("progress").textContent=(kind==="sweep"?(index+1)+" / "+frequencies.length+" · ":"")+freq(f)+" · 正在采样";
      const row=await capture(f,mv,g);
      current=row;
      items.push(row);if(kind==="sweep") sweep.push(row);
      display();table();
      if(row.flag&3) {say("波形削顶，采集已停止。请降低激励或降低跨阻挡位。");break;}
      if(kind!=="continuous" && index+1>=frequencies.length) break;
      if(items.length>=limit) {say("已达 5,000 条上限，采集已停止。请先导出。");break;}
      if(!stopping) await wait(kind==="continuous"?300:70);
    }
  } catch(e) {
    await closeLink();
    say((e.message||String(e))+" 已停止发送指令，未确认本帧的关断状态。请重新连接查询。");
  } finally { run="";stopping=false;sync(); }
}
function stop() {
  if(!run) return;
  stopping=true;$("stop").disabled=true;
  $("progress").textContent="等待当前帧结束，不再发起新采样。";display();
  if(run==="fixture") fixturePanel.render();
}
async function save(wave=false) {
  const data=archive?shots:items;
  if(!data.length || run) return;
  const csv=wave?PB.traceCSV(archive?past:current):PB.csv(data);
  try {await saveCSV(csv,(wave?"wave-":"")+(archive?"archive-":""));}
  catch(e) {say(e.message||String(e));}
}
async function saveCSV(csv,prefix) {
  if(bridge) return native("save",csv);
  const url=URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"}));
  const link=document.createElement("a");link.href=url;
  link.download="PurrBridge-"+prefix+Date.now()+".csv";
  link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
for(const f of presets) {
  const b=document.createElement("button"); b.dataset.hz=f;
  b.textContent=f>=1000?f/1000+"k":f;
  b.title=f+" Hz"; b.setAttribute("aria-label",b.title);
  b.onclick=()=>{$("hz").value=f;active("freqPresets","hz",String(f));display();};
  $("freqPresets").append(b);
}
historyItems.forEach((v,i)=>addOption($("sample"),i,v.title));
for(const b of $("mode").children) b.onclick=()=>changeMode(b.dataset.mode==="history");
Array.from($("charts").children).forEach((b,i)=>{
  b.dataset.fn="F"+(i+1);
  b.setAttribute("aria-keyshortcuts",b.dataset.fn);
  b.title=(b.title||b.textContent)+"  "+b.dataset.fn;
  b.onclick=()=>selectChart(b.dataset.chart);
});
for(const name of ["single","continuous","sweep","baseline"]) $(name).onclick=()=>start(name);
$("hz").oninput=()=>{active("freqPresets","hz",$("hz").value);display();};
$("level").onchange=$("gain").onchange=display;
$("port").onchange=sync;
$("model").onchange=$("quantity").onchange=display;
$("sample").onchange=()=>selectArchive();
$("prevSample").onclick=()=>recallSample(-1);
$("nextSample").onclick=()=>recallSample(1);
$("prevFrame").onclick=()=>recallFrame(past.seq-1);
$("nextFrame").onclick=()=>recallFrame(past.seq+1);
$("lastFrame").onclick=()=>recallFrame(shots.length,true);
$("dismiss").onclick=()=>say("");
$("help").onclick=()=>$("guide").showModal();
$("closeGuide").onclick=()=>$("guide").close();
$("tryArchive").onclick=()=>changeMode(true);
$("connect").onclick=connect;
$("refreshPorts").onclick=findPorts;
$("stop").onclick=stop;
$("export").onclick=()=>save();
$("exportWave").onclick=()=>save(true);
$("clear").onclick=()=>$("confirmClear").showModal();
$("cancelClear").onclick=()=>$("confirmClear").close();
$("doClear").onclick=()=>{
  $("confirmClear").close();
  if(archive||run) return;
  items=[];sweep=[];current=null;sync();
};
document.addEventListener("visibilitychange",()=>{if(document.hidden) stop();});
document.addEventListener("keydown",e=>{
  if(e.key==="Escape") stop();
  if(e.altKey||e.metaKey||e.ctrlKey||e.shiftKey||document.querySelector("dialog[open]")) return;
  if(/^F[1-6]$/.test(e.key)){
    e.preventDefault();
    selectChart($("charts").children[Number(e.key.slice(1))-1].dataset.chart);
  }
});
window.addEventListener("pagehide",()=>{stop();if(info&&!run)closeLink();});
const fixturePanel=createFixturePanel();
findPorts();
