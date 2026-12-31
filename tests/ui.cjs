// Offline UI exercise for Chromium. The emulated transport handles all requests.
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");
const {pathToFileURL} = require("node:url");
const path = require("node:path");
(async () => {
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    const p=await browser.newPage({viewport:{width:1220,height:810}});
    p.setDefaultTimeout(4000);
    const errors=[];
    p.on("pageerror",e=>errors.push(e.message));
    p.on("console",m=>{if(m.type()==="error")errors.push(m.text());});
    await p.addInitScript(()=>{
      let captures=0, last=0,n=64;
      window.testState={packets:[],csv:[],broken:false};
      const t=window.testState;
      window.webkit={messageHandlers:{bridge:{postMessage:async({op,arg})=>{
        if(op==="ports")return ["/dev/cu.usbserial-FAKE"];
        if(op==="close"||op==="connect")return true;
        if(op==="save"){t.csv.push(arg);return true;}
        if(op!=="exchange")throw Error("Unexpected action");
        t.packets.push(arg);
        if(arg==="ID?\n")return PB.packet("PB2,R1B,2.0.0,64000000,20000,300,READY,FLASH");
        if(arg==="S?\n")return PB.packet(["S","IDLE",captures,0,last].join(","));
        const a=PB.decode(arg);
        if(a[0]==="W") {
          const wave=Array.from({length:n},(_,i)=>[2048+Math.round(120*Math.cos(i*2*Math.PI/n)),
            2048-Math.round(60*Math.cos(i*2*Math.PI/n))]);
          return PB.packet(["W",last,n,...wave.flat()].join(","));
        }
        if(a[0]!=="M")throw Error("Unexpected capture");
        await new Promise(r=>setTimeout(r,25));
        captures++;last=+a[1];
        const hz=+a[2],mv=+a[3],gain=a[4]==="A"?(["open","phase"].includes(t.signal)?3:1):+a[4];
        n=hz<1000?128:hz===1000?64:hz<=5000?128:hz<=10000?64:32;
        const ticks=Math.round(64e6/hz/n);
        if(t.broken)return "Z,bad*0000\n";
        const x=mv?100000:0;
        const data=({open:[8,269000,0,0,-810],short:[4,36,0,-94400,0],
          empty:[12,1700,0,25,0],clip:[2,14000,0,1550000,0],
          lossy:[0,70000,-50000,-635000,0],phase:[0,-269000,0,1080,85000]})[t.signal];
        return PB.packet(["Z",last,"M",hz,ticks,n,mv,gain,...(data??[mv?0:12,x,0,-x/2,0]),
          1646000,1646000,1350000,1950000,1200000,2200000,n,ticks,"IDLE"].join(","));
      }}}};
    });
    await p.goto(pathToFileURL(path.resolve(__dirname,"../host/web/index.html")).href);
    await p.waitForFunction(()=>document.getElementById("connect").disabled===false);
    assert.equal(await p.evaluate(()=>new Set([...document.querySelectorAll("[id]")].map(e=>e.id)).size===document.querySelectorAll("[id]").length),true);
    const pages=["read","wave","trend","sweep","detail","log"];
    const page=()=>p.getAttribute("#meter","data-page");
    async function checkKeys(){
      for(const [i,name] of pages.entries()) {
        await p.keyboard.press("F"+(i+1));
        assert.equal(await page(),name);
        assert.equal(await p.getAttribute("#charts [aria-pressed=true]","data-chart"),name);
      }
      await p.keyboard.press("F1");
    }
    assert.equal(await page(),"read");
    await p.click("#fixtures");
    assert.ok(await p.isDisabled("#fxStart"));
    assert.ok(await p.isDisabled("#fxReady"));
    await p.click("#fxClose");
    await p.click("[data-mode=history]");
    assert.ok(await p.isHidden("#fixtures"));
    await checkKeys();
    assert.equal(await p.getAttribute("#number","data-value"),"210.41");
    assert.equal(await p.getAttribute("#angle","data-value"),"−89.38");
    assert.equal(await p.textContent("#unit"),"nF");
    assert.equal(await p.locator("#number path:not(.unlit)").count(),6);
    await p.click("#nextSample");
    assert.equal(await p.inputValue("#sample"),"1");
    await p.click("#prevSample");
    assert.equal(await p.inputValue("#sample"),"0");
    const digitBox=await p.getAttribute("#number","viewBox");
    await p.click("#prevFrame");
    assert.equal(await p.textContent("#frameNum"),"11 / 12");
    assert.equal(await p.textContent("#reading"),"210.40");
    assert.equal(await p.getAttribute("#number","viewBox"),digitBox);
    await p.click("#nextFrame");
    assert.equal(await p.textContent("#frameNum"),"12 / 12");
    await p.click("[data-chart=wave]");
    for(const appearance of ["lcd","vfd"]) {
      const before=await p.evaluate(()=>document.getElementById("chart").toDataURL());
      await p.evaluate(a=>document.documentElement.dataset.screen=a,appearance);
      await p.waitForFunction(old=>document.getElementById("chart").toDataURL()!==old,before);
      assert.equal(await p.textContent("#reading"),"210.41");
      assert.equal(await p.textContent("#phase"),"−89.38");
    }
    for(let i=0;i<8;i++) {
      await p.selectOption("#sample",String(i));
      assert.equal(await p.locator("#rows tr").count(),12);
      assert.equal(await p.locator("#blank").isHidden(),true);
      assert.ok(await p.evaluate(()=>document.querySelector("canvas").toDataURL().length>5000));
      await p.click("[data-chart=log]");
      await p.click("#exportWave");
      await p.click("#export");
      await p.locator("#rows tr").nth(1).click();
      assert.ok(await p.locator("#exportWave").isDisabled());
      await p.click("[data-chart=wave]");
      assert.ok(await p.locator("#blank").isVisible());
      await p.click("#lastFrame");
      assert.equal(await page(),"wave");
      assert.ok(await p.locator("#blank").isHidden());
    }
    assert.equal(await p.evaluate(()=>testState.packets.length),0);
    assert.deepEqual(await p.evaluate(()=>testState.csv.map(s=>s.trim().split("\n").length)),
      Array.from({length:8},(_,i)=>[i===7?129:65,13]).flat());
    await p.click('[data-chart="trend"]');
    assert.ok(await p.locator("#blank").isHidden());
    await p.click('[data-mode="live"]');
    await p.click("#connect");
    await checkKeys();
    await p.click("#help");
    await p.keyboard.press("F4");
    assert.equal(await page(),"read");
    await p.click("#closeGuide");
    assert.deepEqual(await p.evaluate(()=>testState.packets),["ID?\n","S?\n"]);
    const signal=name=>p.evaluate(v=>{testState.signal=v;},name);
    const packets=()=>p.evaluate(()=>testState.packets);
    const done=()=>p.waitForFunction(()=>document.querySelector("#fxStop").hidden,null,{timeout:8000});
    async function fixture(which) {
      await p.click("[data-fixture="+which+"]");
      assert.ok(await p.isDisabled("#fxStart"));
      await p.check("#fxReady");await p.click("#fxStart");
    }
    await p.click("#fixtures");
    await p.click("[data-fixture=short]");
    await p.check("#fxReady");
    await p.click("[data-fixture=open]");
    assert.ok(await p.isDisabled("#fxStart"));
    assert.deepEqual(await packets(),["ID?\n","S?\n"]);
    for(const kind of ["open","short"]) {
      const start=(await packets()).length;
      await signal(kind);
      await fixture(kind);
      assert.ok(await p.isDisabled("#fxClose"));
      assert.ok(await p.isDisabled("[data-fixture=open]"));
      await done();
      assert.match(await p.textContent("#fxStatus"),/已完成.*24 \/ 24/);
      assert.match(await p.textContent("#fxValue"),kind==="open"?/pF/:/mΩ/);
      assert.match(await p.textContent("#fxSignal"),kind==="open"?/I_LOW × 24/:/V_LOW × 24/);
      await p.setViewportSize({width:860,height:610});
      assert.ok(await p.evaluate(()=>{
        const dc=document.getElementById("fixtureDialog");
        return dc.scrollWidth<=dc.clientWidth && dc.scrollHeight<=dc.clientHeight;
      }));
      assert.ok(await p.isDisabled("#fxStart"));
      const sent=(await packets()).slice(start);
      assert.equal(sent.length,24*3);
      for(let i=0;i<sent.length;i+=3) {
        assert.match(sent[i],kind==="open"?/^M,\d+,1000,100,A\*/:/^M,\d+,1000,100,0\*/);
        assert.equal(sent[i].split(",")[1],sent[i+1].slice(2).split("*")[0]);
        assert.match(sent[i+1],/^W,/);
        assert.equal(sent[i+2],"S?\n");
      }
      await p.click("#fxSave");
      const csv=await p.evaluate(()=>testState.csv.at(-1));
      assert.equal(csv.trim().split("\n").length,25);
      assert.ok(csv.includes(","+kind+",complete,"));
      assert.ok(csv.includes(kind==="open"?"I_LOW":"V_LOW"));
    }
    await p.click("[data-fixture=open]");
    assert.match(await p.textContent("#fxValue"),/pF/);
    for(const test of ["empty","clip","short"]) {
      const start=(await packets()).length;
      await signal(test);
      await fixture("open");await done();
      assert.match(await p.textContent("#fxStatus"),/异常.*1 \/ 24/);
      assert.equal(await p.textContent("#fxValue"),"—");
      assert.equal((await packets()).length-start,3);
    }
    await signal("short");
    for(const cancel of ["button","escape"]) {
      await fixture("short");
      await p.waitForFunction(()=>/采样中.*[1-9] \/ 24/.test(document.querySelector("#fxStatus").textContent));
      if(cancel==="button") await p.click("#fxStop");else await p.keyboard.press("Escape");
      await done();
      assert.ok(await p.isVisible("#fixtureDialog"));
      assert.match(await p.textContent("#fxStatus"),/已停止/);
      const stop=(await packets()).length;
      await p.waitForTimeout(120);
      assert.equal((await packets()).length,stop);
    }
    await p.click("#fxClose");
    assert.equal(await p.textContent("#count"),"0");
    await p.setViewportSize({width:1220,height:810});
    const nPackets=(await packets()).length;
    await signal(null);
    await p.fill("#hz","20001");await p.click("#single");
    assert.ok(await p.isVisible("#notice"));
    assert.equal((await packets()).length,nPackets);
    await p.click("#dismiss");
    await p.click('[data-hz="1000"]');
    async function shot(selector,count) {
      await p.click(selector);
      await p.waitForFunction(s=>document.querySelector("#count").innerText===s && document.querySelector("#running").hidden,String(count));
    }
    await shot("#baseline",1);
    assert.equal(await p.locator("#reading").innerText(),"—");
    await shot("#single",2);
    assert.notEqual(await p.locator("#reading").innerText(),"—");
    const previous=await p.textContent("#reading");
    await p.click("#fixtures");
    await signal("empty");await fixture("short");await done();await p.click("#fxClose");
    assert.equal(await p.textContent("#reading"),previous);
    assert.match(await p.textContent("#stateText"),/保留 #/);
    assert.equal(await p.textContent("#count"),"2");
    await signal(null);
    await p.selectOption("#model","p");await p.selectOption("#quantity","R");
    await shot("#sweep",11);
    assert.equal(await page(),"sweep");
    assert.ok(await p.locator("#blank").isHidden());
    await p.click("#continuous");
    await p.waitForFunction(()=>Number(document.querySelector("#count").innerText)>=13);
    await p.click("#stop");await p.waitForSelector("#running",{state:"hidden"});
    const num=await p.locator("#count").innerText();
    await p.waitForTimeout(480);
    assert.equal(await p.locator("#count").innerText(),num);
    await p.click("[data-chart=log]");
    await p.click("#clear");await p.click("#cancelClear");
    assert.equal(await p.locator("#count").innerText(),num);
    await p.click("#clear");await p.click("#doClear");
    assert.equal(await p.locator("#count").innerText(),"0");
    await p.click("[data-chart=detail]");await p.selectOption("#quantity","C");
    await signal("lossy");await shot("#single",1);
    assert.match(await p.textContent("#detailNote"),/Cs .*Cp .*损耗大/);
    assert.match(await p.textContent("#stateText"),/高损耗/);
    await signal("phase");await shot("#single",2);
    assert.match(await p.textContent("#detailNote"),/负实部/);
    await p.click("[data-chart=log]");await p.click("#clear");await p.click("#doClear");
    await signal(null);
    await p.evaluate(()=>{testState.broken=true;});
    await p.click("#fixtures");await fixture("open");await done();
    assert.match(await p.textContent("#fxNote"),/未确认关断/);
    assert.ok(await p.isDisabled("#fxStart"));
    await p.click("#fxClose");
    assert.ok(await p.isDisabled("#single"));
    await p.click("#connect");
    await p.click("#single");
    await p.waitForSelector("#notice");
    assert.ok(await p.locator("#single").isDisabled());
    assert.equal(await p.locator("#count").innerText(),"0");
    await p.click('[data-mode="history"]');
    for(const width of [1250,1000,860,705,390]){
      await p.setViewportSize({width,height:610});
      for(const name of pages) {
        await p.click("[data-chart="+name+"]");
        assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth), name+" overflow at "+width);
        if(width>=860)
          assert.ok(await p.evaluate(()=>document.documentElement.scrollHeight<=window.innerHeight), name+" too tall at "+width);
      }
    }
    assert.deepEqual(errors,[]);
    console.log("Offline UI: F1–F6, both screens, replay, OPEN/SHORT safety checks, CSV, range, stop, reset, bad CRC, 5 widths OK");
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
