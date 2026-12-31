"use strict";
// Uses the same transaction lock and stop path as normal acquisitions. The
// two most recent fixture batches live separately from the DUT history.
function createFixturePanel() {
  const dialog=$("fixtureDialog"), batches={};
  const name={open:"开路",short:"短路"};
  let mode="open";
  const testing=()=>run==="fixture";
  const ready=()=>!!info && !archive && !run && !busy && dialog.open &&
    $("fxReady").checked && $("hz").checkValidity();
  const format=(x,d=4)=>Number.isFinite(x)?String(Number(x.toPrecision(d))).replace("-","−"):"—";
  function render() {
    const open=mode==="open", batch=batches[mode], running=testing();
    const row=batch?.rows.at(-1), result=batch?.result;
    const complete=batch?.status==="complete";
    const hz=Number($("hz").value), mv=Number($("level").value);
    const configured=$("hz").checkValidity();
    const status=!batch?"尚未测试":running?(stopping?"等待关断":"采样中"):
      complete?"已完成":batch.status==="cancelled"?"已停止":batch.status==="rejected"?"接线或信号异常":"通信异常";
    $("fxStatus").textContent=status+(batch?" · "+batch.rows.length+" / "+Fixture.count:"");
    $("fxCondition").textContent=row?freq(row.hz)+"   "+row.mv+" mV   G"+row.gain:
      (open?"自动 → G3":"固定 G0");
    $("fxPreset").textContent=configured?hz+" Hz · "+mv+" mV · "+Fixture.count+" 帧":"频率超出范围";
    $("fxValue").textContent=result?format(result.main)+(open?" pF":" mΩ"):"—";
    $("fxOther").textContent=result?(open?format(result.re*1e9)+" nS":format(result.im*1e3)+" mΩ"):"—";
    $("fxSD").textContent=result?format(result.sd,3)+(open?" pF":" mΩ"):"—";
    const v=result?.v??row?.v, i=result?.i??row?.i;
    const stamp=row?new Date(row.utc).toTimeString().slice(0,8)+"  ":"";
    const quality=result?(open?"I_LOW":"V_LOW")+" × "+batch.rows.filter(m=>m.flag&(open?8:4)).length:row?.quality;
    $("fxSignal").textContent=row?stamp+(result?"均值  ":"")+"V "+q(v/1000,"V")+"   I "+q(i/1e6,"A")+
      (result&&!open?"   |Z̄| "+format(result.abs*1e3)+" mΩ":"")+"   "+quality:
      "低信号标志会保留。测试结果不用于自动补偿。";
    let note="按右侧设定的频率、电平测试。两项需分别启动，重测会替换本项结果。";
    if(!info) note="请先关闭此窗口，连接电桥并确认激励已关。";
    else if(!configured) note="请先关闭此窗口，设定有效的整数频率。";
    else if(running) note=stopping?"等待当前帧结束。请勿移动夹具。":"正在施加交流激励，请勿移动夹具。按 Esc 可停止。";
    else if(complete) {
      note="上次测试结束时激励已关。"+(result.weak?"主值接近噪声，正负号仅供参考。":"结果只反映这次夹持。")+"未套用补偿。";
    } else if(batch?.status==="cancelled") note="测试已停止，激励已关。本组不计算均值。";
    if(batch?.error) note=batch.status==="failed" && info?
      "上次通信中断，数据不完整。电桥已重新连接，请检查接线后再试。":batch.error;
    $("fxNote").textContent=note;
    $("fxNote").classList.toggle("problem",!!batch?.error);
    $("fxStart").disabled=!ready();
    $("fxStart").hidden=running;
    $("fxStop").hidden=!running;
    $("fxStop").disabled=stopping;
    $("fxClose").disabled=running;
    $("fxSave").disabled=running||!row;
    $("fxReady").disabled=running||!info||!configured;
    for(const b of $("fxModes").children) b.disabled=running;
  }
  function choose(which) {
    if(run || busy) return;
    mode=which;
    const open=mode==="open";
    active("fxModes","fixture",mode);
    $("fxReady").checked=false;
    $("fxBar").toggleAttribute("hidden",open);
    $("fxWiring").textContent=open?"红黑分开，同色导通":"四片夹爪接同一段裸铜线";
    $("fxInstructions").textContent=open?
      "每只夹子的两片夹爪接触同一段金属。红黑两夹互相绝缘，间距与测量时相同。四个空座不能代替开路。":
      "红黑夹紧挨着夹住短而粗的干净铜线，四片夹爪都要导通。铜线悬空，不碰板卡。切勿短接电容。";
    $("fxPrimary").textContent=open?"并联电容 Cp":"串联电阻 Rs";
    $("fxSecondary").textContent=open?"并联电导 Gp":"串联电抗 Xs";
    $("fxSpread").textContent=(open?"Cp":"Rs")+" 标准差";
    $("fxStart").textContent="开始"+name[mode]+"测试";
    render();
  }
  async function measureFixture() {
    if(!ready() || document.hidden) return;
    const hz=Number($("hz").value), mv=Number($("level").value);
    // Auto starts at G0 on every open request. A misplaced short therefore
    // never gets a blind G3 command. For a short always use the lowest gain.
    const gain=mode==="open"?"A":"0";
    const batch=batches[mode]={rows:[],status:"running"};
    run="fixture";stopping=false;
    $("fxReady").checked=false;
    $("progress").textContent=name[mode]+"测试中，请勿换件。";
    say("");sync();render();
    try {
      while(!stopping && batch.rows.length<Fixture.count) {
        const row=await capture(hz,mv,gain);
        batch.rows.push(row);
        const summary=Fixture.analyze(mode,batch.rows);
        if(summary.error) {
          batch.status="rejected";
          batch.error="激励已关。"+summary.error;
          break;
        }
        if(stopping || batch.rows.length===Fixture.count) {
          if(!stopping) batch.result=summary;
          break;
        }
        render();
        await wait(40);
      }
      if(batch.status==="running") batch.status=stopping?"cancelled":"complete";
    } catch(e) {
      await closeLink();
      batch.status="failed";
      batch.error=(e.message||String(e))+" 未确认关断，已停止发送。请重新连接确认关断后再动夹具。";
      say(batch.error);
    } finally {
      run="";stopping=false;sync();render();
    }
  }
  $("fixtures").onclick=()=>{
    if(archive||busy||run||dialog.open) return;
    dialog.showModal();choose(mode);
  };
  for(const b of $("fxModes").children) b.onclick=()=>choose(b.dataset.fixture);
  $("fxReady").onchange=render;
  $("fxStart").onclick=measureFixture;
  $("fxClose").onclick=()=>{if(!testing()) dialog.close();};
  $("fxStop").onclick=stop;
  dialog.addEventListener("cancel",e=>{if(testing()) {e.preventDefault();stop();}});
  dialog.addEventListener("close",()=>{if(testing()) stop();$("fxReady").checked=false;});
  $("fxSave").onclick=async()=>{
    const batch=batches[mode];
    if(run||!batch?.rows.length) return;
    try {await saveCSV(Fixture.csv(mode,batch.rows,batch.status),mode+"-");}
    catch(e) {$("fxNote").textContent=e.message||String(e);}
  };
  return {render};
}
