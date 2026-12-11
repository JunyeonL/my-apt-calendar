// The public site can always re-read the published bundle. Only an explicit
// owner action may dispatch the fixed collection workflow.
const repo = 'JunyeonL/my-apt-calendar';
const api = 'https://api.github.com/repos/' + repo + '/actions';
const workflow = api + '/workflows/pages.yml/dispatches';
const calendarFile = 'data/listings.json';
const quoteFile = 'prices/watchlist-summary.json';
const tradeFile = 'prices/trade-summary.json';
const dayKST = () => new Date().toLocaleDateString('sv-SE', {timeZone:'Asia/Seoul'});
const hex = bytes => Array.from(bytes, b => b.toString(16).padStart(2,'0')).join('');
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function get(url, options={}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 20000);
  try {
    const res = await fetch(url, {cache:'no-store', credentials:'omit', referrerPolicy:'no-referrer',
      redirect:'error', signal:controller.signal, ...options});
    if (!res.ok) throw Object.assign(new Error('HTTP ' + res.status), {status:res.status});
    return await res.text();
  } finally {
    clearTimeout(timer);
  }
}

export async function readPublished(file, stamp, expected) {
  const body = await get(file + '?v=' + encodeURIComponent(stamp));
  if (expected) {
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(body));
    if (hex(new Uint8Array(digest)) !== expected) throw Error('Deployment has not propagated');
  }
  return JSON.parse(body);
}

export async function dispatch(token, request) {
  const body = await get(workflow, {
    method:'POST',
    headers:{'Content-Type':'application/json', 'Accept':'application/vnd.github+json',
      'X-GitHub-Api-Version':'2026-03-10', 'Authorization':'Bearer ' + token},
    body:JSON.stringify({ref:'main', inputs:{refresh_data:true, request_id:request}})
  });
  // Some versions return an empty 204. The request ID also identifies the build.
  const run = body && JSON.parse(body).workflow_run_id;
  return Number.isSafeInteger(run) && run > 0 ? String(run) : '';
}

export function matches(result, request, run) {
  return Boolean(result?.hashes && result.request === request &&
    (!run || result.run === run) && result.hashes[calendarFile] && result.hashes[quoteFile]);
}

async function waitForDeployment(request, run, progress) {
  const started = Date.now();
  let finished = 0;
  for (let i=0; Date.now()-started < 35*60*1000; i++) {
    await delay(12000);
    const result = await readPublished('refresh-result.json',Date.now()).catch(() => null);
    if (matches(result, request, run)) return result;
    if (run && i%3===0 && !finished) {
      const info = await get(api + '/runs/' + run).then(JSON.parse).catch(() => null);
      if (info?.status === 'completed') finished = Date.now();
    }
    if (finished && Date.now()-finished>90000) break;
    progress(finished ? '배포된 파일 확인 중…' : '청약 공고와 84㎡ 호가 수집 중 · ' +
      Math.round((Date.now()-started)/1000) + '초 경과');
  }
  throw Error('Could not verify publication');
}

export function coverage(data, day) {
  let count=0, total=0;
  for (const [region, config] of Object.entries(data.regions)) {
    for (const [name] of config.complexes) {
      total++;
      const row = data.history[day]?.[region]?.[name];
      if (row?.as_of===day && Number.isInteger(row.count) && row.count>=0 &&
          (row.count===0 || row.prices?.[0]>0)) count++;
    }
  }
  return {count,total};
}

export async function installRefresh({showCalendar, validatePersonalReport, displayIndex, onRefresh}) {
  const el = id => document.getElementById('refresh-'+id);
  const button = el('all'), connect = el('connect'), info = el('info'), dialog = el('dialog');
  const key = document.createElement('input');
  key.type='password'; key.id='refresh-key'; key.required=true; key.autocomplete='off';
  key.placeholder='github_pat_…'; key.spellcheck=false;
  el('field').append(key);
  // Keep credentials in this module instance only. Never send them to the
  // site's public data endpoints, analytics, the reviews service or the URL.
  let credential='', busy=false, lastTrades=null;
  const notice = (message, warn=false) => {
    info.hidden=false;
    info.dataset.warn=String(warn);
    el('message').textContent=message;
  };
  function setBusy(value) {
    busy=value;
    button.disabled=value;
    button.setAttribute('aria-busy',String(value));
    button.querySelector('span').textContent=value?'갱신 중':'전체 갱신';
    connect.hidden=value;
    el('dismiss').hidden=value;
    connect.textContent=credential?'연결 해제':'원본 수집 연결';
    button.title=credential?'청약·호가 원본 수집 및 지수 갱신':'청약 달력·지역별 가격·지수의 최신 배포본 불러오기';
  }
  async function apply(initial=false, manifest=null) {
    const stamp=Date.now();
    const read = file => readPublished(file,stamp,manifest?.hashes?.[file]);
    const [calendar,prices,trades] = await Promise.allSettled([
      read(calendarFile).then(data => {
        if (!Array.isArray(data?.items) || !data.updatedAt || !Number.isFinite(Date.parse(data.updatedAt)))
          throw Error('Invalid calendar');
        return data;
      }),
      read(quoteFile).then(validatePersonalReport),
      read(tradeFile).then(data => {
        if (!data?.regions || !Array.isArray(data.months)) throw Error('Invalid trades');
        return data;
      })
    ]);
    if (initial || calendar.status==='fulfilled') showCalendar(calendar.value);
    if (trades.status==='fulfilled') lastTrades=trades.value;
    if (prices.status==='fulfilled') {
      displayIndex(prices.value, lastTrades);
    } else if (initial) {
      for (const id of ['quote-tables','price-charts'])
        document.getElementById(id).textContent='가격 자료를 불러오지 못했습니다. 전체 갱신을 눌러 다시 시도해 주세요.';
    }
    if (initial) return;
    const details=[], errors=[];
    if (calendar.value) details.push('청약 '+calendar.value.items.length+'건');
    else errors.push('청약 달력');
    if (prices.value) {
      const {count,total}=coverage(prices.value, dayKST());
      details.push('오늘 호가 '+count+'/'+total+'곳', count===total?'지수 반영':'이전 호가 포함');
      if (manifest && manifest.quotes==='success' && (count!==total || !total)) errors.push('당일 호가 확인');
    } else errors.push('호가·지수');
    if (!trades.value) errors.push('실거래가');
    if (manifest) {
      if (manifest.calendar!=='success') errors.push('청약 원본 수집');
      if (manifest.quotes!=='success') errors.push('호가 원본 수집');
      if (manifest.trades!=='success') errors.push('실거래가 확인');
    }
    const title=errors.length?'갱신 미완료':manifest?'수집 및 배포 완료':'최신 배포본 확인';
    notice([title,...details, ...(errors.length?[errors.join(', ')+' 미완료 · 기존 자료 유지']:[])].join(' · '), errors.length>0);
  }
  async function refresh() {
    if (busy) return;
    setBusy(true);
    el('run').hidden=true;
    notice('청약 달력과 지역별 가격·지수를 불러오는 중…');
    try {
      void onRefresh();
      if (!credential) {
        await apply();
        return;
      }
      const request=hex(crypto.getRandomValues(new Uint8Array(16)));
      let run;
      try {
        run=await dispatch(credential,request);
      } catch (error) {
        credential='';
        await apply();
        notice([401,403,404].includes(error.status)?
          '수집 권한을 확인해 주세요. GitHub 연결이 해제됐습니다.':
          '수집 요청을 확인하지 못했습니다. 다시 실행하기 전에 GitHub 실행 내역을 확인해 주세요.',true);
        el('run').href='https://github.com/'+repo+'/actions/workflows/pages.yml';
        el('run').hidden=false;
        return;
      }
      el('run').href='https://github.com/'+repo+'/actions/'+(run?'runs/'+run:'workflows/pages.yml');
      el('run').hidden=false;
      notice('수집을 요청했습니다. 배포되면 세 화면에 자동으로 반영됩니다.');
      const result=await waitForDeployment(request,run,notice);
      await apply(false,result);
    } catch {
      notice('새 데이터 반영을 확인하지 못했습니다. 잠시 후 다시 확인해 주세요.',true);
    } finally {
      setBusy(false);
    }
  }
  button.addEventListener('click', refresh);
  el('dismiss').onclick=()=>{info.hidden=true;};
  connect.onclick=()=>{
    if (busy) return;
    if (credential) {
      credential='';
      setBusy(false);
      notice('원본 수집 연결을 해제했습니다.');
      return;
    }
    el('error').hidden=true;
    dialog.showModal();
    key.focus();
  };
  el('cancel').onclick=()=>dialog.close();
  dialog.addEventListener('close',()=>{key.value='';});
  el('form').addEventListener('submit',event=>{
    event.preventDefault();
    if (busy || !dialog.open) return;
    if (!/^github_pat_[a-zA-Z0-9_]+$/.test(key.value.trim())) {
      el('error').hidden=false;
      el('error').textContent='github_pat_로 시작하는 세분화 토큰을 확인해 주세요.';
      return;
    }
    credential=key.value.trim();
    key.value='';
    dialog.close();
    void refresh();
  });
  window.addEventListener('pagehide',()=>{credential=''; key.value='';});
  try { await apply(true); } finally { setBusy(false); }
}
