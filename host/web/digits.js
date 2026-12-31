"use strict";
// The numbers remain selectable text. A second, purely visual layer draws
// the seven bars without a platform font, network resources, or raster scaling.
const drawDigits = (() => {
  const ns = "http://www.w3.org/2000/svg";
  const bars = [
    "M4 3 7 0H49L52 3 47 8H9Z",
    "M53 5 56 8V43L52 47 48 43V10Z",
    "M52 49 56 53V88L53 91 48 86V53Z",
    "M4 93 9 88H47L52 93 49 96H7Z",
    "M0 53 4 49 8 53V86L3 91 0 88Z",
    "M0 8 3 5 8 10V43L4 47 0 43Z",
    "M5.5 48 9.5 44H46.5L50.5 48 46.5 52H9.5Z"
  ];
  const codes = [63,6,91,79,102,109,125,7,127,111];
  return (text, svg, value) => {
    if (svg.dataset.value === value) return;
    svg.dataset.value = value;
    text.textContent = value;
    const str = value === "—" ? (svg.id === "angle" ? "−−−−" : "−−−−−") : value;
    const supported = /^[0-9.−]+$/.test(str);
    svg.parentElement.classList.toggle("as-text", !supported);
    if (!supported) return;
    svg.classList.toggle("unavailable",value === "—");
    let x=0;
    const fragment=document.createDocumentFragment();
    for (const c of str) {
      const el=document.createElementNS(ns,"path");
      if (c === ".") {
        el.setAttribute("d","M0 87H9V96H0Z");
        el.setAttribute("transform","translate("+(x-4)+" 0)");
        x+=13;
      } else {
        const mask=c === "−" ? 64 : codes[Number(c)];
        // Retain the positions of narrow digits, especially 1, in a fixed cell.
        if(c!=="−" && mask!==127) {
          const off=document.createElementNS(ns,"path");
          off.setAttribute("class","unlit");
          off.setAttribute("d",bars.filter((_,i)=>!(mask&(1<<i))).join(""));
          off.setAttribute("transform","translate("+x+" 0)");
          fragment.append(off);
        }
        el.setAttribute("d",bars.filter((_,i)=>mask&(1<<i)).join(""));
        el.setAttribute("transform","translate("+x+" 0)");
        x+=68;
      }
      fragment.append(el);
    }
    svg.setAttribute("viewBox","0 0 "+(x-12)+" 96");
    svg.replaceChildren(fragment);
  };
})();
