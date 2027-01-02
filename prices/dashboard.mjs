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
if(typeof window!=='undefined'){
  window.addEventListener('hashchange', navigate);
  navigate();
}

function element(parent, tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  parent.append(node);
  return node;
}
function money(value) {
  return value == null ? '—' : (value/10000).toLocaleString('ko-KR', {minimumFractionDigits:1,maximumFractionDigits:1})+'억';
}
// SVG scales without bitmap distortion and does not depend on panel visibility at render time.
export function buildIndexSeries(regions, history){
  const dates=Object.keys(history).sort();
  return Object.entries(regions).flatMap(([region,{complexes,backfillIndex100=false}])=>{
    let base=null,baseDate=null;const points=[];
    const last=complexes.map(()=>null);
    for(const date of dates){
      let fresh=0;
      complexes.forEach(([name],i)=>{
        const row=history[date]?.[region]?.[name];
        if(row?.policy==='richgo-min-v1' && Number.isFinite(row.prices?.[0]) && row.prices[0]>0){
          last[i]=row.prices[0];fresh++;
        }
      });
      // Fixed, complete baseline basket; never change the denominator over time.
      if(!base && last.length && last.every(p=>p>0)){base=[...last];baseDate=date;}
      if(!base){if(backfillIndex100)points.push({date,value:100,coverage:0,included:0,carried:0,placeholder:true});continue;}
      const value=100*last.reduce((sum,p,i)=>sum+p/base[i],0)/base.length;
      points.push({date,value,coverage:fresh,included:base.length,carried:base.length-fresh});
    }
    return base||backfillIndex100?[{name:region,baseDate,basis:base?.length??0,total:complexes.length,points}]:[];
  });
}
export function chartGeometry(series){
  const points=series.flatMap(s=>s.points).filter(p=>Number.isFinite(p.value));
  if(!points.length)return null;
  const dates=[...new Set(series.flatMap(s=>s.points.map(p=>p.date)))].sort();
  const start=Date.parse(dates[0]),end=Date.parse(dates.at(-1));
  const lo=Math.min(100,...points.map(p=>p.value)),hi=Math.max(100,...points.map(p=>p.value));
  const target=Math.max((hi-lo)/4,0.5);
  const magnitude=10**Math.floor(Math.log10(target));
  const step=[1,2,2.5,5,10].map(n=>n*magnitude).find(n=>n>=target);
  let low=Math.floor(lo/step)*step,high=Math.ceil(hi/step)*step;
  if(low===high){low-=step;high+=step;}
  const ticks=Array.from({length:Math.round((high-low)/step)+1},(_,i)=>low+i*step);
  return {dates,low,high,ticks,xRatio:date=>start===end?0.5:(Date.parse(date)-start)/(end-start),yRatio:value=>(high-value)/(high-low)};
}
const regionColors=['#007767','#2563eb','#b45309','#9333ea','#db2777'];
let chartObserver;
function chart(parent,series){
  chartObserver?.disconnect();
  const geometry=chartGeometry(series);
  if(!geometry){element(parent,'p','최저 호가가 확보된 단지 없음 · 지수 수집 대기');return;}
  const legend=element(parent,'div');legend.className='index-legend';
  series.forEach((s,i)=>{
    const item=element(legend,'div');item.className='index-legend-item';
    const dot=element(item,'span');dot.className='index-swatch';dot.style.background=regionColors[i%regionColors.length];
    const label=element(item,'span',s.name);
    const current=s.points.at(-1);
    element(item,'strong',current.value===null?'—':current.value.toFixed(1));
    element(item,'small',current.placeholder?'기준값 · 수집 대기':current.carried?'잠정 · '+current.carried+'개 이전 호가 반영':'');
  });
  const wrap=element(parent,'div');wrap.className='index-chart';
  const ns='http://www.w3.org/2000/svg';
  const svg=(tag,attrs,owner=wrap)=>{
    const node=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))node.setAttribute(k,String(v));owner.append(node);return node;
  };
  const root=svg('svg',{role:'img','aria-label':series.map(s=>s.name+' '+s.points.filter(p=>p.value!==null).map(p=>p.date+' '+p.value.toFixed(1)).join(', ')).join('; ')});
  root.setAttribute('preserveAspectRatio','xMidYMid meet');
  function draw(){
    const width=Math.max(300,Math.round(wrap.clientWidth||760)),height=width<480?250:320;
    const left=49,right=16,top=18,bottom=40,pw=width-left-right,ph=height-top-bottom;
    const x=d=>left+geometry.xRatio(d)*pw,y=v=>top+geometry.yRatio(v)*ph;
    root.setAttribute('viewBox','0 0 '+width+' '+height);root.replaceChildren();
    const line=(x1,y1,x2,y2,stroke,extra={})=>svg('line',{x1,y1,x2,y2,stroke,...extra},root);
    const text=(value,attrs)=>{const n=svg('text',{'font-size':11,fill:'#475569',...attrs},root);n.textContent=value;return n;};
    for(const v of geometry.ticks){
      line(left,y(v),width-right,y(v),'#e2e8f0');
      text(v.toFixed(1),{x:left-8,y:y(v)+4,'text-anchor':'end'});
    }
    line(left,y(100),width-right,y(100),'#94a3b8',{'stroke-dasharray':'4 4'});
    const dates=geometry.dates,n=Math.min(dates.length,Math.max(2,Math.floor(pw/100)));
    const ticks=n===1?[dates[0]]:Array.from({length:n},(_,i)=>dates[Math.round(i*(dates.length-1)/(n-1))]);
    for(const date of ticks){
      const px=x(date);line(px,top+ph,px,top+ph+4,'#94a3b8');
      const anchor=ticks.length===1?'middle':date===ticks[0]?'start':date===ticks.at(-1)?'end':'middle';
      text(date,{x:px,y:height-13,'text-anchor':anchor});
    }
    series.forEach((s,i)=>{
      const color=regionColors[i%regionColors.length];let prev=null;
      for(const p of s.points){
        if(!Number.isFinite(p.value)){prev=null;continue;}
        if(prev && Date.parse(p.date)-Date.parse(prev.date)===86400000)
          line(x(prev.date),y(prev.value),x(p.date),y(p.value),color,{'stroke-width':2.5,'stroke-linecap':'round',...(prev.placeholder||p.placeholder?{'stroke-dasharray':'2 4'}:i%2?{'stroke-dasharray':'6 3'}:{})});
        // An outlined second marker keeps both visible when their initial 100.0 values overlap.
        const marker=svg('circle',{cx:x(p.date),cy:y(p.value),r:Math.max(2,7-i*2.5),fill:i===0?color:'white',stroke:color,'stroke-width':2},root);
        const title=svg('title',{},marker);title.textContent=s.name+' · '+p.date+' · '+p.value.toFixed(1)+(p.placeholder?' · 기준값 (실제 호가 없음)':'')+(p.carried?' · 잠정 (이전 호가 '+p.carried+'개)':'');
        prev=p;
      }
    });
  }
  draw();
  if(typeof ResizeObserver!=='undefined'){
    chartObserver=new ResizeObserver(()=>{if(wrap.clientWidth>0)draw();});
    chartObserver.observe(wrap);
  }
  if(series.some(s=>s.points.some(p=>p.placeholder)))element(parent,'p','신규 지역: 최초 전체 단지 호가 확보 전 지수 100은 실제 호가가 아닌 기준값입니다.').className='index-chart-note';
  if(geometry.dates.length===1)element(parent,'p','현재 기준일 데이터만 있어 모든 지역의 지수가 100.0입니다. 다음 날짜의 호가가 추가되면 추이 선이 표시됩니다.').className='index-chart-note';
  else if(series.some(s=>s.points.some(p=>p.carried>0)))element(parent,'p','미갱신 단지는 마지막 확인 호가를 유지해 전체 단지를 동일가중으로 반영합니다. 미갱신 단지가 있는 날의 지수는 잠정값입니다.').className='index-chart-note';
}
export function validatePersonalReport(data){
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
export function isNewHigh(deal,today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())){
  if(deal?.complete!==true || !deal.new_high_on || !Number.isFinite(deal.max))return false;
  const days=(Date.parse(today)-Date.parse(deal.new_high_on))/86400000;
  return days>=0 && days<7;
}
export function priceDelta(current,previous){
  if(!Number.isFinite(current)||!Number.isFinite(previous)||current===previous)return null;
  const diff=current-previous,abs=Math.abs(diff);
  const amount=abs>=10000?Number((abs/10000).toFixed(4)).toLocaleString('ko-KR',{maximumFractionDigits:4})+'억':abs.toLocaleString('ko-KR')+'만';
  return {direction:diff>0?'up':'down',text:(diff>0?'▲ ':'▼ ')+amount};
}
export function countDelta(current,previous){
  if(!Number.isInteger(current)||!Number.isInteger(previous)||current===previous)return null;
  const diff=current-previous;
  return {direction:diff>0?'up':'down',text:(diff>0?'▲ ':'▼ ')+Math.abs(diff).toLocaleString('ko-KR')+'건'};
}
function daysBefore(date,days){
  const d=new Date(date+'T00:00:00Z');
  d.setUTCDate(d.getUTCDate()-days);
  return d.toISOString().slice(0,10);
}
export function previousDay(date){
  return daysBefore(date,1);
}
export function lastCollectionLabel(data){
  const ts=data.last_success_at;
  const recovery=data.last_backfill;
  if(recovery?.date && recovery.checked_at && Number.isFinite(Date.parse(recovery.checked_at))
     && (!data.status?.date || data.status.date<=recovery.date)
     && (!ts || Date.parse(recovery.checked_at)>Date.parse(ts))){
    const checked=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(recovery.checked_at));
    return '보완 수집 '+checked+' · '+recovery.date+' 자료 '+recovery.success+'/'+recovery.total+'개 단지';
  }
  if(ts && Number.isFinite(Date.parse(ts))){
    const value=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(ts));
    return '마지막 수집 '+value;
  }
  const date=Object.keys(data.history??{}).sort().at(-1);
  return date?'마지막 수집 '+date:'마지막 수집 미확인';
}
export function latestQuote(history,date,region,name){
  for(const day of Object.keys(history).filter(d=>d<=date).sort().reverse()){
    const row=history[day]?.[region]?.[name];
    if(row && Number.isInteger(row.count) && Array.isArray(row.prices))
      return {row,date:day,stale:day!==date};
  }
  return {row:null,date:null,stale:false};
}
export function quoteWithChanges(history,date,region,name){
  const quote=latestQuote(history,date,region,name);
  const {row}=quote;
  const target=daysBefore(date,7);
  const comparison=latestQuote(history,target,region,name);
  const lastWeek=comparison.row;
  return {
    ...quote,
    comparisonDate:comparison.date,
    comparisonStale:comparison.stale,
    askingChange:priceDelta(row?.prices?.[0],lastWeek?.prices?.[0]),
    listingsChange:countDelta(row?.count,lastWeek?.count)
  };
}
export function sortComplexesByHighestTrade(complexes, deals={}){
  const highest=name=>Number.isFinite(deals?.[name]?.max)?deals[name].max:-Infinity;
  return [...complexes].sort(([a],[b])=>{
    const ap=highest(a),bp=highest(b);
    return ap===bp?a.localeCompare(b,'ko'):bp-ap;
  });
}
let activeRegion = '가락동';
export function displayIndex(data,trades){
  validatePersonalReport(data);
  const dateSelect=document.getElementById('quote-date');
  const selectedPast = dateSelect.selectedIndex > 0 ? dateSelect.value : null;
  dateSelect.replaceChildren();dateSelect.disabled=false;
  document.getElementById('quote-tables').replaceChildren();
  document.getElementById('price-charts').replaceChildren();
  const {regions,history,status}=data;
  const dates=Object.keys(history).sort(), select=document.querySelector('#quote-date');
  const tables=document.querySelector('#quote-tables'), charts=document.querySelector('#price-charts');
  for(const date of [...dates].reverse()) element(select,'option',date);
  if(!dates.length){element(select,'option','수집 대기');select.disabled=true;}
  const regionOrder=['가락동','수지구청역','영통구','반포동','정자&판교'].filter(r=>regions[r]);
  if(!regionOrder.includes(activeRegion))activeRegion=regionOrder[0];
  if(selectedPast && dates.includes(selectedPast))select.value=selectedPast;
  function render(){
    tables.replaceChildren();
    const tabs=element(tables,'div');tabs.className='region-tabs';tabs.setAttribute('role','group');tabs.setAttribute('aria-label','지역 선택');
    for(const region of regionOrder){
      const button=element(tabs,'button',region==='수지구청역'?'수지구청':region);
      button.type='button';button.setAttribute('aria-pressed',String(region===activeRegion));
      button.onclick=()=>{activeRegion=region;render();};
    }
    for(const [region,{complexes,address}] of Object.entries(regions)){
      if(region!==activeRegion)continue;
      const table=element(tables,'table'), header=table.createTHead().insertRow();
      for(const [i,title] of ['단지','최고 실거래가','최저 호가','매물수'].entries()){
        const th=element(header,'th',title);
        if(i>=2)element(th,'small','전주 대비').className='trade-header';
      }
      const body=table.createTBody();
      const ordered = sortComplexesByHighestTrade(complexes,trades?.regions?.[region]);
      for(const [name,number,listingUrl] of ordered){
        const {row,date:sourceDate,stale,comparisonDate,comparisonStale,askingChange,listingsChange}=quoteWithChanges(history,select.value,region,name);
        const tr=body.insertRow();
        const link=element(tr.insertCell(),'a',name);
        link.href=(row?.url?.startsWith('https://m.richgo.ai/realty/danji/') ? row.url : listingUrl) || (data.richgo_ids?.[region+'/'+name]?'https://m.richgo.ai/realty/danji/'+encodeURIComponent(data.richgo_ids[region+'/'+name]):number?'https://fin.land.naver.com/complexes/'+encodeURIComponent(number)+'?tab=article&tradeTypes=A1':'#quotes');
        const units=data.households?.[region+'/'+name];
        if(Number.isInteger(units)&&units>0)element(link.parentNode,'small',' ('+units.toLocaleString('ko-KR')+'세대)').className='complex-units';
        link.title='부동산 단지 매물 보기';
        link.target='_blank';link.rel='noopener noreferrer';
        const deal=trades?.regions?.[region]?.[name];
        const tradeCell=tr.insertCell();
        element(tradeCell,'span',money(deal?.max));
        if(isNewHigh(deal))element(tradeCell,'small','NEW').className='trade-new';
        if(deal?.max!=null && deal?.complete===false){const hint=element(tradeCell,'small','(확인분)');hint.className='trade-price';hint.title=deal.reason||'일부 평형 응답 미확인';}
        if(deal?.max==null)element(tradeCell,'small',deal?.complete===false?'(미확인)':deal?.count===0?'(거래 없음)':'').className='trade-price';
        const askCell=tr.insertCell();
        element(askCell,'span',money(row?.prices?.[0]));
        if(stale)element(askCell,'small','('+sourceDate.slice(5).replace('-','/')+' 기준)').className='trade-price';
        const comparisonTitle=comparisonDate&&sourceDate?'비교: '+comparisonDate+' → '+sourceDate+(stale?' (미갱신·잠정)':''):'';
        if(askingChange){const change=element(askCell,'small',askingChange.text);change.className='quote-change '+askingChange.direction;change.title=comparisonTitle;}
        if(comparisonStale&&comparisonDate)element(askCell,'small','(비교 '+comparisonDate.slice(5).replace('-','/')+')').className='trade-price';
        const countCell=tr.insertCell();
        element(countCell,'span',Number.isInteger(row?.count)?row.count.toLocaleString('ko-KR')+'건':'—');
        if(stale)element(countCell,'small','('+sourceDate.slice(5).replace('-','/')+' 기준)').className='trade-price';
        if(listingsChange){const change=element(countCell,'small',listingsChange.text);change.className='quote-change '+listingsChange.direction;change.title=comparisonTitle;}
        if(comparisonStale&&comparisonDate)element(countCell,'small','(비교 '+comparisonDate.slice(5).replace('-','/')+')').className='trade-price';
      }
    }
    const notes=element(tables,'div');notes.className='quote-notes';
    element(notes,'p',lastCollectionLabel(data));
    element(notes,'p','전용 84㎡급 매매 · 타입 통합 · 최고 실거래가 높은 순');
    const period=trades?.months;
    const scopeLabel=trades?.scope==='recent_returned'?'수집된 최근 실거래 중 최고가 (타입별 최대 30건, 날짜 제한 없음)':period?.length===6?'직전 6개 완료 월':'수집 대기';
    element(notes,'p','최고 실거래가: '+scopeLabel+' · '+(trades?.source??'실거래 데이터 수집 대기')+' · NEW: 최고가 상승 확인 후 7일');
    element(notes,'p','호가: 리치고(m.richgo.ai) · 미갱신 단지는 마지막 확인 호가·매물수 표시');
    element(notes,'p','전주 대비: 선택일 7일 전 기준. 비교일 미수집 시 단지별 그 이전 최근 확인값을 사용하며, 미갱신 단지의 변동은 잠정값입니다.');
  }
  render();select.onchange=render;
  element(charts,'p','출처: 리치고(m.richgo.ai) · 자료 기준일 기준 지수');
  element(charts,'p',lastCollectionLabel(data)).className='trade-period';
  chart(charts,buildIndexSeries(Object.fromEntries(['수지구청역','영통구','가락동','반포동','정자&판교'].filter(r=>regions[r]).map(r=>[r,regions[r]])),history));
}
