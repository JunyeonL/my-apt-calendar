"""Collect daily aggregate asking prices from Naver complex listing data."""
import argparse
from datetime import date, datetime
import json
from pathlib import Path
import re
import random
import time
from urllib.request import Request, build_opener
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1] / "prices"
CARDS = 'ul[class*="_article"] > li[class*="_is-in-panel"]'
TOTAL = re.compile(r"^매물\s*([\d,]+)\s*개")
SALE = re.compile(r"^매매\s*(\d[\d,]*)억(?:\s*(\d[\d,]*))?")
SEOUL = ZoneInfo("Asia/Seoul")


AREA = re.compile(r"\(\s*전용\s*(\d+(?:\.\d+)?)")
FLOOR = re.compile(r"(?:^|\s)(\d+|저|중|고)\s*(?:층)?\s*/\s*(\d+)\s*층(?:$|\s)")


def raw_fields(cards):
    """Keep displayed listing fields before any transaction/area/floor filtering.
    Do not retain agent names, phone numbers, or unrelated listing descriptions."""
    result = []
    for lines in cards:
        fields = []
        for line in lines:
            line = line.strip()
            if re.match(r"^(매매|전세|월세|단기)\s", line):
                fields.append(line)
            elif AREA.search(line):
                fields.append(line)
            elif FLOOR.search(line):
                fields.append(line)
        result.append(fields)
    return result


def summarize(cards, details=False):
    values = []
    area84_count = 0
    unknown_floor_count = 0
    for lines in cards:
        sale = next((line for line in lines if line.startswith("매매 ")), None)
        if sale is None:
            if not any(re.match(r"^(전세|월세|단기)\s", line) for line in lines):
                raise ValueError("거래 종류 확인 실패")
            continue
        area = AREA.search(" ".join(lines))
        if not area:
            raise ValueError("전용면적 확인 실패")
        if not 84 <= float(area[1]) < 85:
            continue
        area84_count += 1
        floor = next((m for line in lines if (m := FLOOR.search(line))), None)
        if not floor:
            unknown_floor_count += 1
            floor_label = "층수 미기재"
        else:
            floor_label = floor[1] + "층"
        match = SALE.match(sale)
        if not match:
            raise ValueError("매매 가격 확인 실패")
        price = int(match[1].replace(",", "")) * 10000 + int((match[2] or "0").replace(",", ""))
        values.append((price, floor_label))
    values.sort(key=lambda x: x[0])
    result = {"prices": [x[0] for x in values[:3]], "count": len(values)}
    if details:
        result.update(policy="all-floors-v1", floors=[x[1] for x in values[:3]],
                      area84_count=area84_count,
                      unknown_floor_count=unknown_floor_count)
    return result


# Endpoint and pagination schema documented in Seonh0/naver-land-mcp.
# This is an unofficial interface: do not retry access-denied responses or bypass restrictions.
API = "https://new.land.naver.com/api"
RAW_KEYS = ("articleNo", "tradeTypeCode", "area1", "area2", "areaName",
            "dealOrWarrantPrc", "floorInfo", "buildingName")


def get_json(path, params):
    url = API + path + "?" + urlencode(params)
    # Serialize requests and spread load, with a minimum three-second idle gap.
    delay = random.uniform(3.0, 5.0)
    time.sleep(delay)
    start = time.monotonic()
    request = Request(url, headers={"Accept": "application/json",
                                    "User-Agent": "my-apt-calendar/1.0 (daily personal price index)",
                                    "Connection": "close"})
    # Independent request opener; no cookie processor or shared connection pool.
    opener = build_opener()
    try:
        with opener.open(request, timeout=20) as response:
            elapsed = time.monotonic() - start
            content_type = response.headers.get("Content-Type", "")
            print(f"HTTP {response.status} {path} {elapsed:.1f}s {content_type}", flush=True)
            if "json" not in content_type.lower():
                raise RuntimeError("JSON 응답 아님 (HTML/리다이렉트/서비스 변경 가능)")
            data = json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} {path}") from exc
    except URLError as exc:
        raise RuntimeError(f"네트워크 오류 {path}: {exc.reason} ({time.monotonic() - start:.1f}s)") from exc
    except TimeoutError as exc:
        raise RuntimeError(f"응답 시간 초과 {path} ({time.monotonic() - start:.1f}s): {exc}") from exc
    if not isinstance(data, dict) or data.get("error"):
        raise RuntimeError("API 오류 응답 또는 스키마 변경")
    return data


def collect(number):
    articles = []
    seen = set()
    for page in range(1, 51):
        data = get_json(f"/articles/complex/{number}",
                        {"tradeType": "A1", "order": "rank", "page": page})
        batch = data.get("articleList")
        more = data.get("isMoreData")
        if not isinstance(batch, list) or not isinstance(more, bool):
            raise RuntimeError("매물 목록 또는 페이지네이션 필드 누락")
        added = 0
        for item in batch:
            if not isinstance(item, dict) or not item.get("articleNo"):
                raise RuntimeError("매물 식별자 누락")
            key = str(item["articleNo"])
            if key in seen:
                continue
            seen.add(key)
            added += 1
            articles.append({k: item[k] for k in RAW_KEYS if k in item})
        if not more:
            return articles
        if not batch or not added:
            raise RuntimeError("페이지네이션 반복 또는 불완전")
    raise RuntimeError("페이지네이션 한도 초과; 불완전 데이터 미반영")


def summarize_articles(articles):
    values = []
    unknown = 0
    for item in articles:
        if item.get("tradeTypeCode") != "A1":
            if item.get("tradeTypeCode") not in ("B1", "B2", "B3"):
                raise ValueError("거래 종류 확인 실패")
            continue
        area = float(item["area2"])
        if not 84 <= area < 85:
            continue
        raw_price = str(item.get("dealOrWarrantPrc", "")).strip()
        match = SALE.match("매매 " + raw_price)
        if match:
            price = int(match[1].replace(",", "")) * 10000 + int((match[2] or "0").replace(",", ""))
        elif re.fullmatch(r"[\d,]+", raw_price):
            price = int(raw_price.replace(",", ""))
        else:
            raise ValueError("매매 가격 확인 실패")
        if price <= 0:
            raise ValueError("유효하지 않은 매매 가격")
        floor = str(item.get("floorInfo") or "").split("/")[0].strip()
        if not floor:
            unknown += 1
            floor = "층수 미기재"
        elif not floor.endswith("층"):
            floor += "층"
        values.append((price, floor))
    values.sort(key=lambda x: x[0])
    return {"prices": [p for p, _ in values[:3]], "count": len(values),
            "floors": [floor for _, floor in values[:3]], "policy": "all-floors-v1",
            "area84_count": len(values), "unknown_floor_count": unknown}

def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def main():
    parser = argparse.ArgumentParser(description="Collect or replay daily asking prices")
    parser.add_argument("--date", type=date.fromisoformat, default=None)
    parser.add_argument("--cache-only", action="store_true")
    args = parser.parse_args()
    today = datetime.now(SEOUL).date()
    day = (args.date or today).isoformat()
    regions = json.loads((ROOT / "regions.json").read_text(encoding="utf-8"))
    target = ROOT / "history.json"
    history = json.loads(target.read_text(encoding="utf-8"))
    verified = {}
    failures = {}
    if args.cache_only:
        missing = [name for config in regions.values() for name, number, *_ in config["complexes"]
                   if not (ROOT / "raw" / day / f"{number}.json").exists()]
        if missing:
            parser.exit(2, f"저장된 원본 부족: {len(missing)}개 단지\n")
    consecutive_failures = 0
    network_stopped = False
    for region, config in regions.items():
        verified[region] = {}
        for name, number, *_ in config["complexes"]:
            raw_path = ROOT / "raw" / day / f"{number}.json"
            try:
                if raw_path.exists():
                    snapshot = json.loads(raw_path.read_text(encoding="utf-8"))
                    if snapshot.get("complex_id") != str(number) or snapshot.get("date") != day:
                        raise ValueError(f"캐시 메타데이터 불일치: {raw_path}")
                    print(f"{region} / {name}: 저장본 재사용", flush=True)
                else:
                    if args.cache_only or day != today.isoformat():
                        raise RuntimeError("저장된 원본 없음")
                    if network_stopped:
                        raise RuntimeError("연속 접속 실패 또는 접근 제한으로 신규 요청 중단")
                    articles = collect(number)
                    consecutive_failures = 0
                    if datetime.now(SEOUL).date() != today:
                        raise RuntimeError("수집 중 기준일 변경")
                    snapshot = {"date": day, "complex_id": str(number), "name": name,
                                "collected_at": datetime.now(SEOUL).isoformat(),
                                "source": "naver-json", "articles": articles}
                    save_json(raw_path, snapshot)
                row = (summarize_articles(snapshot["articles"]) if "articles" in snapshot
                       else summarize(snapshot["cards"], details=True))
                verified[region][name] = row
                print(f"{region} / {name}: 84㎡ 매매 {row['count']}건", flush=True)
            except Exception as exc:
                failures.setdefault(region, {})[name] = str(exc).splitlines()[0][:300]
                print(f"{region} / {name}: 수집 실패 ({failures[region][name]})", flush=True)
                if not raw_path.exists():
                    consecutive_failures += 1
                    if consecutive_failures >= 3 or any(x in str(exc) for x in
                       ("HTTP 401", "HTTP 403", "HTTP 429")):
                        network_stopped = True
    # Merge verified observations only; never replace a failed observation with zero.
    successful = sum(len(rows) for rows in verified.values())
    if successful:
        day_rows = history.setdefault(day, {})
        for region, rows in verified.items():
            day_rows.setdefault(region, {}).update(rows)
        save_json(target, history)
    save_json(ROOT / "status.json", {"date": day, "attempted_at": datetime.now(SEOUL).isoformat(),
              "success": successful, "total": sum(len(c["complexes"]) for c in regions.values()),
              "failures": failures})
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
