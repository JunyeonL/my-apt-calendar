"""Bridge the official API's publication delay using a second public republication.

Only ApplyHome-linked cards are accepted. Official API records always win.
No eligibility, price estimates, or inferred special-supply quotas are imported.
"""
import concurrent.futures
import datetime as dt
import html
import json
import re
import time
import urllib.parse
import urllib.request

HOST = 'https://cheongyakgak.com'


def get(path):
    for attempt in range(3):
        try:
            req = urllib.request.Request(HOST + path, headers={'User-Agent': 'my-apt-calendar/1.0'})
            with urllib.request.urlopen(req, timeout=30) as response:
                return response.read().decode('utf-8')
        except (OSError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(1 + attempt)


def text(value):
    return re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', ' ', value))).strip()


def parse_notice(page, notice_id):
    links = [html.unescape(v) for v in re.findall(r'href="([^"]+)"', page)]
    official = next((u for u in links if urllib.parse.urlparse(u).hostname in
                     ('www.applyhome.co.kr', 'applyhome.co.kr') and
                     urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get('houseManageNo') == [notice_id]), None)
    if not official:
        raise ValueError('Missing matching official notice link')
    params = urllib.parse.parse_qs(urllib.parse.urlparse(official).query)
    pblanc = params.get('pblancNo', [None])[0]
    if not pblanc or not pblanc.isdigit():
        raise ValueError('Missing official announcement identifier')
    structured = re.search(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S)
    article = next(a for a in json.loads(structured[1]) if a.get('@type') == 'Article')
    about = article['about']; address = about['address']
    dates = {}; notice = None
    timeline = re.search(r'<ol class="timeline">(.*?)</ol>', page, re.S)
    if not timeline:
        raise ValueError('Missing dated schedule')
    for label, raw in re.findall(r'<b>(.*?)</b><time>(.*?)</time>', timeline[1], re.S):
        values = [dt.date(int(y), int(m), int(d)).isoformat()
                  for y, m, d in re.findall(r'(\d{4})년\s*(\d+)월\s*(\d+)일', text(raw))]
        if not values:
            continue
        if label == '입주자모집공고':
            notice = values[0]
        elif label == '특별공급 접수':
            dates['SPSPLY_RCEPT_BGNDE'] = values[0]; dates['SPSPLY_RCEPT_ENDDE'] = values[-1]
        elif label in ('일반공급 1순위', '일반공급 2순위'):
            rank = 1 if '1순위' in label else 2
            # Distinct dates are only assigned when the publisher labels each area.
            if len(values) > 1 and not ('해당지역' in text(raw) and '기타지역' in text(raw)):
                raise ValueError('Ambiguous area schedule')
            for area, value in [('CRSPAREA', values[0]), ('ETC_GG', values[-1]), ('ETC_AREA', values[-1])]:
                dates[f'GNRL_RNK{rank}_{area}_RCPTDE'] = value
                dates[f'GNRL_RNK{rank}_{area}_ENDDE'] = value
        elif label == '당첨자 발표':
            dates['PRZWNER_PRESNATN_DE'] = values[0]
        elif '접수' in label and '서류' not in label:
            dates['SUBSCRPT_RCEPT_BGNDE'] = values[0]; dates['SUBSCRPT_RCEPT_ENDDE'] = values[-1]
    if not notice or not any('BGNDE' in k or 'RCPTDE' in k for k in dates):
        raise ValueError('Incomplete receipt schedule')
    models = []
    for table in re.findall(r'<table\b.*?</table>', page, re.S):
        if not all(f'data-label="{k}"' in table for k in ('전용면적', '세대수', '최고 분양가')):
            continue
        for row in re.findall(r'<tr>(.*?)</tr>', table, re.S):
            cells = {k: text(v) for k, v in re.findall(r'<td[^>]*data-label="([^"]+)"[^>]*>(.*?)</td>', row, re.S)}
            if not cells:
                continue
            kind = re.search(r'<th[^>]*scope="row"[^>]*>.*?<small>(.*?)</small>', row, re.S)
            area = re.match(r'([\d.]+)㎡', cells['전용면적'])
            counts = re.search(r'일반 ([\d,]+) · 특별 ([\d,]+)', cells['세대수'])
            price = cells['최고 분양가']; large = re.search(r'([\d,.]+)억', price); small = re.search(r'([\d,]+)만원', price)
            amount = (float(large[1].replace(',', '')) * 10000 if large else 0) + (int(small[1].replace(',', '')) if small else 0)
            if not kind or not area:
                raise ValueError('Incomplete model facts')
            general, special = (map(lambda v: int(v.replace(',', '')), counts.groups()) if counts else (None, None))
            models.append({'type': text(kind[1]), 'area': float(area[1]), 'priceManwon': amount or None,
                           'supply': general, 'specialSupply': special,
                           'totalSupply': general + special if counts else int(re.match(r'[\d,]+', cells['세대수'])[0].replace(',', '')), 'specialBreakdown': {}})
    category = 'remaining' if 'Remndr' in official else 'apt' if 'APTLttot' in official else None
    if category is None:
        raise ValueError('Unsupported official notice type')
    return {'id': f'{category}-{notice_id}-{pblanc}', 'name': about['name'], 'category': category,
            'region': address['addressRegion'], 'address': address['streetAddress'],
            'housingType': '민영' if category == 'apt' else '', 'regulated': bool(re.search(r'규제지역</span><span[^>]*>\s*<strong>(?:조정대상지역|투기과열지구)', page)), 'supplyType': '무순위' if category == 'remaining' else 'APT',
            'households': sum(m['totalSupply'] for m in models) if models and all(m['totalSupply'] is not None for m in models) else None,
            'announcementDate': notice, 'dates': dates, 'models': models, 'url': official,
            'sourceInfo': {'mirror': HOST + '/notice/' + notice_id + '/', 'method': 'public-republication'}}


def add_early_notices(feed):
    known = {i['id'].split('-')[1] for i in feed['items']}
    home = get('/')
    ids = sorted({n for n in re.findall(r'<a class="card" href="/notice/(\d{10})/">', home)
                  if n.startswith('20') and n not in known})
    def load(n):
        # LH/SH entries and other formats are not silently converted to ApplyHome.
        if not re.fullmatch(r'20\d{2}(?:00|91)\d{4}', n):
            return None
        return parse_notice(get('/notice/' + n + '/'), n)
    from fetch_applyhome import in_window
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        additions = [i for i in pool.map(load, ids) if i and
                     in_window(i['dates'], i['announcementDate'], feed['window']['first'], feed['window']['last'])]
    feed['items'].extend(additions)
    feed['items'].sort(key=lambda i: (i.get('announcementDate') or '', i['name']))
    if additions:
        feed.setdefault('sourceInfo', {})['earlyAdded'] = len(additions)
    print(f'Early public supplement: {len(additions)} notices', flush=True)
