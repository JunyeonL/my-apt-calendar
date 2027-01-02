import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {buildIndexSeries,chartGeometry,priceDelta,countDelta,previousDay,lastCollectionLabel,latestQuote,quoteWithChanges,sortComplexesByHighestTrade} from '../prices/dashboard.mjs';
const report=JSON.parse(readFileSync(new URL('../prices/watchlist-summary.json',import.meta.url),'utf8'));
test('published data produces five regional series, preserving legacy baselines and marking new-region placeholders',()=>{
  const series=buildIndexSeries(report.regions,report.history);
  assert.equal(series.length,5);
  for(const region of series){
    assert.equal(region.points[0].value,100);
    if(report.regions[region.name].backfillIndex100){
      for(const point of region.points) assert.equal(point.included,point.placeholder?0:10);
    }else{
      assert.equal(region.points[0].included,10);
      assert.equal(region.points.at(-1).included,10);
    }
    assert.equal(region.total,10);
  }
  const g=chartGeometry(series);
  if(g.dates.length===1)assert.equal(g.xRatio(series[0].points[0].date),.5);
  assert.ok(Number.isFinite(g.yRatio(100)));
  assert.ok(g.low<=100&&g.high>=100);
});
test('combined chart uses shared chronological axis and preserves independent indices',()=>{
  const row=p=>({prices:[p],policy:'richgo-min-v1'});
  const regions={A:{complexes:[['a'],['b']]},B:{complexes:[['c']]}};
  const history={'2026-12-07':{A:{a:row(100),b:row(200)},B:{c:row(100)}},'2026-12-08':{A:{a:row(110),b:row(220)},B:{c:row(95)}},'2026-12-09':{A:{a:row(110)}}};
  const s=buildIndexSeries(regions,history),g=chartGeometry(s);
  assert.ok(Math.abs(s[0].points[1].value-110)<1e-9);
  assert.equal(s[1].points[1].value,95);
  assert.equal(s[0].points[2].coverage,1);
  assert.equal(s[1].points[2].value,95);
  assert.ok(Math.abs(s[0].points[2].value-110)<1e-9);
  assert.equal(s[0].points[2].included,2);
  assert.equal(s[0].points[2].carried,1);
  assert.equal(g.xRatio('2026-12-07'),0);
  assert.equal(g.xRatio('2026-12-08'),.5);
  assert.equal(g.xRatio('2026-12-09'),1);
  assert.ok(g.low<=95&&g.high>=110);
});
test('quote table has complex name and the three requested metrics',()=>{
  const src=readFileSync(new URL('../prices/dashboard.mjs',import.meta.url),'utf8');
  assert.match(src,/\['단지','최고 실거래가','최저 호가','매물수'\]/);
  assert.match(src,/전주 대비/);
  assert.doesNotMatch(src,/층수 미제공|대상 매물|전용면적\(㎡\)|전일 대비/);
  assert.match(src,/document.createElementNS\(ns,tag\)/);
});

test('price changes use exact amounts and suppress missing or unchanged comparisons',()=>{
  assert.deepEqual(priceDelta(150500,150000),{direction:'up',text:'▲ 500만'});
  assert.deepEqual(priceDelta(140000,155000),{direction:'down',text:'▼ 1.5억'});
  assert.equal(priceDelta(100000,100000),null);
  assert.equal(priceDelta(100000,undefined),null);
  assert.equal(previousDay('2027-01-01'),'2026-12-31');
});

test('asking prices and listing counts compare with the same weekday last week',()=>{
  const day=(price,count)=>({A:{a:{prices:[price],count}}});
  const history={
    '2026-12-24':day(160000,9),
    '2026-12-25':day(145000,16),
    '2026-12-31':day(155000,12),
    '2027-01-01':day(150000,10)
  };
  const current=quoteWithChanges(history,'2027-01-01','A','a');
  assert.deepEqual(current.askingChange,{direction:'up',text:'▲ 5,000만'});
  assert.deepEqual(current.listingsChange,{direction:'down',text:'▼ 6건'});
  const past=quoteWithChanges(history,'2026-12-31','A','a');
  assert.deepEqual(past.askingChange,{direction:'down',text:'▼ 5,000만'});
  assert.deepEqual(past.listingsChange,{direction:'up',text:'▲ 3건'});
});

test('weekly changes carry the latest observation on or before each reference date',()=>{
  const history={
    '2026-12-07':{A:{a:{prices:[130000],count:6},b:{prices:[120000],count:4}}},
    '2026-12-09':{A:{a:{prices:[140000],count:7}}},
    '2026-12-14':{A:{a:{prices:[155000],count:8}}},
    '2026-12-15':{A:{a:{prices:[150000],count:10},b:{prices:[125000],count:5}}}
  };
  const gap=quoteWithChanges(history,'2026-12-15','A','a');
  assert.equal(gap.comparisonDate,'2026-12-07');
  assert.equal(gap.comparisonStale,true);
  assert.deepEqual(gap.askingChange,{direction:'up',text:'▲ 2억'});
  assert.deepEqual(gap.listingsChange,{direction:'up',text:'▲ 4건'});
  const stale=quoteWithChanges(history,'2026-12-16','A','a');
  assert.equal(stale.stale,true);
  assert.equal(stale.date,'2026-12-15');
  assert.equal(stale.comparisonDate,'2026-12-09');
  assert.equal(stale.comparisonStale,false);
  assert.deepEqual(stale.askingChange,{direction:'up',text:'▲ 1억'});
  assert.deepEqual(stale.listingsChange,{direction:'up',text:'▲ 3건'});
  const perComplex=quoteWithChanges(history,'2026-12-16','A','b');
  assert.equal(perComplex.comparisonDate,'2026-12-07');
  assert.deepEqual(perComplex.askingChange,{direction:'up',text:'▲ 5,000만'});
  assert.deepEqual(perComplex.listingsChange,{direction:'up',text:'▲ 1건'});
  const noBaseline=quoteWithChanges(history,'2026-12-09','A','a');
  assert.equal(noBaseline.comparisonDate,null);
  assert.equal(noBaseline.askingChange,null);
  assert.equal(noBaseline.listingsChange,null);
});

test('weekly comparison preserves zero listings and never invents a missing asking price',()=>{
  const history={
    '2026-12-07':{A:{a:{prices:[],count:0}}},
    '2026-12-15':{A:{a:{prices:[130000],count:2}}}
  };
  const quote=quoteWithChanges(history,'2026-12-15','A','a');
  assert.equal(quote.comparisonDate,'2026-12-07');
  assert.equal(quote.askingChange,null);
  assert.deepEqual(quote.listingsChange,{direction:'up',text:'▲ 2건'});
});

test('listing count deltas compare real observed counts',()=>{
  assert.deepEqual(countDelta(36,32),{direction:'up',text:'▲ 4건'});
  assert.deepEqual(countDelta(0,3),{direction:'down',text:'▼ 3건'});
  assert.equal(countDelta(12,12),null);
  assert.equal(countDelta(12,undefined),null);
});

test('last successful collection time is displayed in Korea time and not replaced by failures',()=>{
  assert.equal(lastCollectionLabel({last_success_at:'2026-12-07T09:19:57.832Z',status:{date:'2026-12-08',success:0}}),'마지막 수집 2026-12-07 18:19');
  assert.equal(lastCollectionLabel({history:{'2026-12-07':{}}}),'마지막 수집 2026-12-07');
  assert.equal(lastCollectionLabel({last_success_at:'2026-12-24T22:41:12+09:00',status:{date:'2026-12-24'},last_backfill:{date:'2026-12-28',checked_at:'2026-12-29T01:10:00+09:00',success:50,total:50}}),'보완 수집 2026-12-29 01:10 · 2026-12-28 자료 50/50개 단지');
  assert.equal(lastCollectionLabel({last_success_at:'2026-12-29T13:05:00+09:00',status:{date:'2026-12-29'},last_backfill:{date:'2026-12-28',checked_at:'2026-12-29T01:10:00+09:00',success:50,total:50}}),'마지막 수집 2026-12-29 13:05');
  const src=readFileSync(new URL('../prices/dashboard.mjs',import.meta.url),'utf8');
  assert.doesNotMatch(src,/거래일 미확인|\$\{status\.success\}/);
});

test('missing daily quote uses latest earlier observation without inventing changes',()=>{
  const old={prices:[160000],count:1}, current={prices:[165000],count:3}, empty={prices:[],count:0};
  const h={'2026-12-07':{A:{a:old,b:old}},'2026-12-08':{A:{b:current,c:empty}},'2026-12-09':{A:{a:current}}};
  assert.deepEqual(latestQuote(h,'2026-12-08','A','a'),{row:old,date:'2026-12-07',stale:true});
  assert.deepEqual(latestQuote(h,'2026-12-08','A','b'),{row:current,date:'2026-12-08',stale:false});
  assert.deepEqual(latestQuote(h,'2026-12-08','A','c'),{row:empty,date:'2026-12-08',stale:false});
  assert.equal(latestQuote(h,'2026-12-06','A','a').row,null);
});
test('latest published watchlist resolves every known complex to its last actual observation',()=>{
  const date=Object.keys(report.history).sort().at(-1);
  const results=Object.entries(report.regions).flatMap(([region,config])=>config.complexes.map(([name])=>latestQuote(report.history,date,region,name)));
  assert.equal(results.length,50);
  const legacy=Object.entries(report.regions).filter(([,config])=>!config.backfillIndex100).flatMap(([region,config])=>config.complexes.map(([name])=>latestQuote(report.history,date,region,name)));
  assert.equal(legacy.filter(x=>x.row).length,30);
  for(const region of ['반포동','정자&판교']) for(const [name] of report.regions[region].complexes){
    const q=latestQuote(report.history,date,region,name);
    if(q.row)assert.equal(q.row.policy,'richgo-min-v1');
    assert.equal(latestQuote(report.history,'2026-12-07',region,name).row,null);
    assert.ok(report.richgo_ids[region+'/'+name]);
  }
});

test('index retains all basket weights when only some current prices arrive',()=>{
  const row=p=>({prices:[p],policy:'richgo-min-v1'});
  const regions={A:{complexes:[['a'],['b']]}};
  const history={'2026-12-07':{A:{a:row(100),b:row(200)}},'2026-12-08':{A:{a:row(120)}},'2026-12-09':{A:{b:row(180)}}};
  const [s]=buildIndexSeries(regions,history);
  assert.ok(Math.abs(s.points[1].value-110)<1e-9);
  assert.equal(s.points[1].included,2);
  assert.equal(s.points[1].carried,1);
  assert.ok(Math.abs(s.points[2].value-105)<1e-9);
});

test('home link, renamed primary navigation and table-first price layout',()=>{
  const html=readFileSync(new URL('../index.html',import.meta.url),'utf8');
  const src=readFileSync(new URL('../prices/dashboard.mjs',import.meta.url),'utf8');
  const css=readFileSync(new URL('../styles.css',import.meta.url),'utf8');
  assert.match(html,/<a class="brand" href="\.\/"/);
  assert.match(html,/<a href="#quotes">지역별 가격추이<\/a>/);
  assert.match(html,/<div class="quote-toolbar">/);
  assert.ok(src.indexOf("const notes=element(tables,'div')")>src.indexOf('const countCell=tr.insertCell()'));
  assert.match(css,/\.price-nav\{display:grid;grid-template-columns:repeat\(3,minmax\(0,1fr\)\);gap:10px;margin:20px auto 18px\}/);
});

test('requested main menu and regional order, 84㎡ title, and calendar-only settings',()=>{
  const html=readFileSync(new URL('../index.html',import.meta.url),'utf8');
  const src=readFileSync(new URL('../prices/dashboard.mjs',import.meta.url),'utf8');
  assert.match(html,/<a href="#calendar-view">청약 달력<\/a><a href="#quotes">지역별 가격추이<\/a><a href="#trend">지수 추이<\/a>/);
  assert.match(html,/<h1>지역별 가격추이 \(84㎡\)<\/h1>/);
  assert.match(src,/const regionOrder=\['가락동','수지구청역','영통구','반포동','정자&판교'\]/);
  const header=html.slice(0,html.indexOf('</header>'));
  const calendar=html.slice(html.indexOf('<main class="main" id="calendar-view">'),html.indexOf('</main>'));
  assert.doesNotMatch(header,/id="settings-button"/);
  assert.match(calendar,/<button id="settings-button"[^>]*>내 청약 조건 입력하기<\/button>/);
  assert.equal((html.match(/id="settings-button"/g)||[]).length,1);
});

test('home link clears the hash and obsolete sync indicator is absent',()=>{
  const html=readFileSync(new URL('../index.html',import.meta.url),'utf8');
  const app=readFileSync(new URL('../app.js',import.meta.url),'utf8');
  const src=readFileSync(new URL('../prices/dashboard.mjs',import.meta.url),'utf8');
  assert.match(html,/<a class="brand" href="\.\/"/);
  assert.doesNotMatch(html,/id="sync-indicator"/);
  assert.doesNotMatch(app,/sync-indicator/);
  assert.doesNotMatch(src,/document\.querySelector\('\.brand/);
});

test('Banpo historical index 100 is a placeholder until the full real basket exists',()=>{
  const row=p=>({prices:[p],policy:'richgo-min-v1'});
  const regions={Banpo:{complexes:[['a'],['b']],backfillIndex100:true}};
  const h={'2026-12-07':{},'2026-12-08':{Banpo:{a:row(100)}},'2026-12-09':{Banpo:{a:row(100),b:row(200)}},'2026-12-10':{Banpo:{a:row(110),b:row(220)}}};
  const [series]=buildIndexSeries(regions,h);
  assert.equal(series.baseDate,'2026-12-09');
  assert.deepEqual(series.points.map(p=>!!p.placeholder),[true,true,false,false]);
  assert.deepEqual(series.points.slice(0,3).map(p=>p.value),[100,100,100]);
  assert.ok(Math.abs(series.points[3].value-110)<1e-9);
});

test('price table sorts by highest observed transaction descending, missing prices last',()=>{
  const rows=[['C'],['D'],['B'],['A'],['E']];
  const deals={A:{max:500},B:{max:600,complete:false},C:{max:null},D:{max:500}};
  assert.deepEqual(sortComplexesByHighestTrade(rows,deals).map(([name])=>name),['B','A','D','C','E']);
  assert.deepEqual(rows.map(([name])=>name),['C','D','B','A','E']);
  const src=readFileSync(new URL('../prices/dashboard.mjs',import.meta.url),'utf8');
  assert.match(src,/const ordered = sortComplexesByHighestTrade\(complexes,trades\?\.regions\?\.\[region\]\)/);
});
