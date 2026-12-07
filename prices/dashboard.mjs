const panels = ['calendar-view', 'trend', 'quotes'];
function navigate() {
  const id = panels.includes(location.hash.slice(1)) ? location.hash.slice(1) : panels[0];
  for (const panel of panels) {
    document.getElementById(panel).hidden = panel !== id;
    const link = document.querySelector(`.price-nav a[href="#${panel}"]`);
    if (panel === id) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
}
window.addEventListener('hashchange', navigate);
navigate();

function element(parent, tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  parent.append(node);
  return node;
}
function average(row) {
  return row?.prices.length === 3 ? row.prices.reduce((a,b) => a+b, 0)/3 : null;
}
function money(value) {
  return value == null ? '—' : (value/10000).toLocaleString('ko-KR', {minimumFractionDigits:1,maximumFractionDigits:1})+'억';
}
function chart(parent, points) {
  const canvas = element(parent,'canvas');
  canvas.width=900; canvas.height=220;
  const ctx=canvas.getContext('2d');
  const values=points.map(p=>p.value).filter(v=>v!==null);
  const low=Math.min(100,...values)-0.5, high=Math.max(100,...values)+0.5;
  const start=Date.parse(points[0].date), end=Date.parse(points.at(-1).date);
  const y=v=>190-(v-low)/(high-low)*155;
  ctx.font='18px sans-serif'; ctx.fillStyle='#475569';
  ctx.fillText(points[0].date,45,216);ctx.textAlign='right';ctx.fillText(points.at(-1).date,884,216);
  ctx.fillText('100.0',39,y(100)+5);ctx.strokeStyle='#ccd6dc';ctx.beginPath();ctx.moveTo(45,y(100));ctx.lineTo(884,y(100));ctx.stroke();
  ctx.strokeStyle='#007767';ctx.fillStyle='#007767';ctx.lineWidth=3;
  let prev;
  for(const p of points){
    if(p.value===null){prev=null;continue;}
    const x=48+(Date.parse(p.date)-start)/Math.max(end-start,1)*830;
    if(prev && Date.parse(p.date)-Date.parse(prev.date)===86400000){
      ctx.beginPath();ctx.moveTo(prev.x,y(prev.value));ctx.lineTo(x,y(p.value));ctx.stroke();
    }
    ctx.beginPath();ctx.arc(x,y(p.value),4,0,2*Math.PI);ctx.fill();
    prev={...p,x};
  }
  canvas.setAttribute('role','img');canvas.setAttribute('aria-label',points.filter(p=>p.value!==null).map(p=>p.date+' '+p.value.toFixed(1)).join(', '));
}
async function load(name) {
  const response=await fetch(new URL(name,import.meta.url),{cache:'no-cache'});
  if(!response.ok) throw Error(response.status);
  return response.json();
}
async function openPrivateIndex(){
  let envelope;
  try { envelope=await load('private-index.enc.json'); }
  catch { return null; }
  if(envelope.version!==1 || envelope.kdf!=='PBKDF2-SHA256' || envelope.iterations!==600000) throw Error('unsupported envelope');
  const shell=document.getElementById('site-shell'), gate=document.getElementById('site-lock');
  const form=document.getElementById('site-lock-form'), input=document.getElementById('site-access-key');
  const error=document.getElementById('site-lock-error');
  const bytes=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
  shell.hidden=true;gate.hidden=false;
  input.focus();
  return new Promise(resolve=>{
    form.addEventListener('submit',async event=>{
      event.preventDefault();
      const button=form.querySelector('button');button.disabled=true;error.textContent='';
      try{
        const material=await crypto.subtle.importKey('raw',new TextEncoder().encode(input.value),'PBKDF2',false,['deriveKey']);
        const key=await crypto.subtle.deriveKey({name:'PBKDF2',salt:bytes(envelope.salt),iterations:envelope.iterations,hash:'SHA-256'},material,{name:'AES-GCM',length:256},false,['decrypt']);
        const decoded=await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes(envelope.iv),tagLength:128},key,bytes(envelope.ciphertext));
        const data=JSON.parse(new TextDecoder().decode(decoded));
        if(!data.regions || !data.history) throw Error('bad payload');
        input.value='';gate.hidden=true;shell.hidden=false;resolve(data);
      }catch{error.textContent='접속 키가 일치하지 않거나 데이터가 손상되었습니다.';}
      finally{button.disabled=false;}
    });
  });
}
const personalReportUrl='https://github.com/JunyeonL/my-apt-index/blob/main/reports/personal-2026-12-07.json';
function validatePersonalReport(data){
  if(!data || typeof data.regions!=='object' || !data.regions || typeof data.history!=='object' || !data.history)throw Error('보고서 형식 오류');
  const dates=Object.keys(data.history);
  if(!dates.length || dates.some(d=>!/^\d{4}-\d{2}-\d{2}$/.test(d)))throw Error('기준일 오류');
  for(const [region,config] of Object.entries(data.regions)){
    if(!Array.isArray(config.complexes) || config.complexes.some(c=>!Array.isArray(c)||typeof c[0]!=='string'))throw Error('단지 목록 오류');
    for(const date of dates) for(const row of Object.values(data.history[date]?.[region]??{})){
      if(!Array.isArray(row.prices)||row.prices.some(p=>typeof p!=='number'||!Number.isFinite(p)||p<=0))throw Error('가격 형식 오류');
    }
  }
  return data;
}
function addImportControls(){
  for(const id of ['price-charts','quote-tables']){
    const target=document.getElementById(id);
    const bar=document.createElement('div');bar.className='price-import-controls';
    bar.style.cssText='display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:12px 0';
    const link=element(bar,'a','비공개 조회 결과 열기');link.href=personalReportUrl;link.target='_blank';link.rel='noopener noreferrer';link.className='button button-small';
    const button=element(bar,'button','조회 결과 JSON 불러오기');button.className='button button-small';button.type='button';
    const file=element(bar,'input');file.type='file';file.accept='.json,application/json';file.hidden=true;
    const notice=element(bar,'span','GitHub에 로그인해 Raw 파일을 다운로드한 뒤 불러오세요. 브라우저 안에서만 처리됩니다.');notice.setAttribute('role','status');notice.style.fontSize='13px';
    button.onclick=()=>file.click();
    file.onchange=async()=>{
      try{
        if(!file.files?.[0])return;
        const data=validatePersonalReport(JSON.parse(await file.files[0].text()));
        displayIndex(data);
        for(const n of document.querySelectorAll('.price-import-controls [role=status]'))n.textContent='개인 조회 결과 표시 중 · 외부 전송 없음';
      }catch(e){notice.textContent='불러오기 실패: '+e.message;}
      finally{file.value='';}
    };
    target.before(bar);
  }
}
function displayIndex(data){
  validatePersonalReport(data);
  const dateSelect=document.getElementById('quote-date');dateSelect.replaceChildren();dateSelect.disabled=false;
  document.getElementById('quote-tables').replaceChildren();
  document.getElementById('price-charts').replaceChildren();
  const {regions,history,status}=data;
  const dates=Object.keys(history).sort(), select=document.querySelector('#quote-date');
  const tables=document.querySelector('#quote-tables'), charts=document.querySelector('#price-charts');
  for(const date of [...dates].reverse()) element(select,'option',date);
  if(!dates.length){element(select,'option','수집 대기');select.disabled=true;}
  function render(){
    tables.replaceChildren();
    element(tables,'p','출처: 리치고(m.richgo.ai) · 단지 링크 및 자료 기준일을 확인하세요.');
    if(status && status.success<status.total) element(tables,'p',`${status.date} 수집 ${status.success}/${status.total}개 성공 · 실패 단지의 과거 가격은 별도 표시합니다.`);
    for(const [region,{complexes,address}] of Object.entries(regions)){
      element(tables,'h2',region+' TOP 10');
      const table=element(tables,'table'), header=table.createTHead().insertRow();
      for(const title of ['단지','전용면적(㎡)','최저 호가','최고 호가','대상 매물','자료 기준일']) element(header,'th',title);
      const body=table.createTBody();
      const rows = history[select.value]?.[region] ?? {};
      const ordered = [...complexes].sort(([a],[b]) => {
        const ap = rows[a]?.prices?.[0] ?? -Infinity;
        const bp = rows[b]?.prices?.[0] ?? -Infinity;
        return ap === bp ? a.localeCompare(b,'ko') : bp-ap;
      });
      for(const [name,number,listingUrl] of ordered){
        const row=rows[name], tr=body.insertRow();
        const link=element(tr.insertCell(),'a',name);
        link.href=(row?.url?.startsWith('https://m.richgo.ai/realty/danji/') ? row.url : listingUrl) || 'https://fin.land.naver.com/complexes/'+encodeURIComponent(number)+'?tab=article&tradeTypes=A1';
        link.title='부동산 단지 매물 보기';
        link.target='_blank';link.rel='noopener noreferrer';
        const floor=row?.floors?.[0];
        const price=money(row?.prices[0]);
        const low=row?.prices?.length ? price+' ('+(floor ?? '층수 미제공')+')' : price;
        const failed=status?.date===select.value && status.failures?.[region]?.[name];
        const count=failed ? (row ? row.count+'건 (이전 수집)' : '수집 실패') : (row ? row.count+'건' : '미수집');
        for(const cell of [row?.area_groups?.join(', ') ?? '—',low,money(row?.max_price),count,row?.as_of ?? '—']) tr.insertCell().textContent=cell;
        if(failed) tr.title=failed;
      }
    }
  }
  render();select.onchange=render;
  element(charts,'p','출처: 리치고(m.richgo.ai) · 자료 기준일 기준 지수');
  if(status && status.success<status.total) element(charts,'p',`${status.date} 수집 ${status.success}/${status.total}개 성공 · 지수에 미수집 단지의 가격을 임의로 반영하지 않습니다.`);
  for(const [region,{complexes}] of Object.entries(regions)){
    element(charts,'h2',region+' TOP 10');
    const allFloorDates=dates.filter(date=>complexes.some(([name])=>history[date]?.[region]?.[name]?.policy==='richgo-min-v1'));
    const useDates=allFloorDates.length ? allFloorDates : dates;
    const legacy=!allFloorDates.length;
    let base=null, baseDate=null;const points=[];
    for(const date of useDates){
      const prices=complexes.map(([name])=>{
        const row=history[date]?.[region]?.[name];
        return !legacy && row?.policy!=='richgo-min-v1' ? null : (row?.prices?.[0] ?? null);
      });
      if(!base && prices.some(p=>p>0)){base=prices;baseDate=date;}
      if(!base) continue;
      const ratios=prices.flatMap((p,i)=>p>0 && base[i]>0 ? [p/base[i]] : []);
      const value=ratios.length ? 100*ratios.reduce((s,p)=>s+p,0)/ratios.length : null;
      points.push({date,value,coverage:ratios.length});
    }
    if(!base){element(charts,'p','최저 호가가 확보된 단지 없음 · 지수 수집 대기');continue;}
    const current=points.at(-1);
    const basis=base.filter(p=>p>0).length;
    element(charts,'p',current.date+' 기준 '+(current.value===null?'—':current.value.toFixed(1))+' · 기준일 '+baseDate+' · 비교 '+current.coverage+'/'+complexes.length+'개 단지 (기준 '+basis+'개)');
    if(legacy) element(charts,'p','리치고 호가 기준일 데이터가 아직 없습니다.');
    else if(current.coverage<complexes.length) element(charts,'p','잠정 지수: 기준일과 비교일에 최저 호가가 모두 확보된 단지만 동일가중 비교합니다.');
    chart(charts,points);
  }
}
try {
  if(window.calendarGate) await window.calendarGate;
  addImportControls();
  const data=await openPrivateIndex();
  if(data) displayIndex(data);
  else {
    document.getElementById('quote-date').disabled=true;
    for(const id of ['quote-tables','price-charts']) document.getElementById(id).textContent='비공개 저장소의 개인 조회 결과를 불러오면 가격과 지수가 표시됩니다.';
  }
} catch {
  for(const id of ['quote-tables','price-charts']) document.getElementById(id).textContent='지수 데이터를 불러오지 못했습니다.';
}
