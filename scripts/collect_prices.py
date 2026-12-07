"""Fetch Naver Land grouped sale offers and save daily prices in 만원."""
from datetime import datetime
import json
from pathlib import Path
import re
import time

import requests
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1] / "prices"
API = "https://new.land.naver.com/api"


def request(session, url, **options):
    try:
        return session.get(url, timeout=(10, 30), **options)
    except requests.exceptions.Timeout:
        time.sleep(5)
        return session.get(url, timeout=(10, 60), **options)


def open_session(session):
    entry = "https://new.land.naver.com/complexes"
    session.headers.update({"Accept-Language": "ko-KR,ko;q=0.9"})
    response = request(session, entry)
    response.raise_for_status()
    if response.url.split("?")[0].rstrip("/") != entry:
        raise RuntimeError("네이버가 단지 진입 페이지 대신 다른 페이지를 반환했습니다.")
    public_token = re.search(r"eyJ[\w-]+\.[\w-]+\.[\w-]+", response.text)
    if not public_token:
        raise RuntimeError("네이버 단지 페이지에서 API 세션을 시작할 수 없습니다.")
    session.headers.update({
        "Authorization": "Bearer " + public_token[0],
        "Accept": "application/json",
        "Referer": entry,
    })


def get(session, path, **params):
    time.sleep(2)
    response = request(session, API + path, params=params, allow_redirects=False)
    response.raise_for_status()
    if response.status_code != 200 or "application/json" not in response.headers.get("Content-Type", ""):
        raise RuntimeError("네이버 매물 API가 JSON을 반환하지 않았습니다.")
    data = response.json()
    if not isinstance(data, dict) or data.get("error") or data.get("success") is False:
        raise RuntimeError("네이버 매물 API 응답 오류")
    return data


def manwon(raw):
    value = str(raw).replace(",", "").strip()
    match = re.fullmatch(r"(\d+)억(?:\s*(\d+))?", value)
    if match:
        return int(match[1]) * 10000 + int(match[2] or 0)
    if value.isdigit() and int(value) > 0:
        return int(value)
    raise ValueError("알 수 없는 호가 표기")


def summarize(articles, *, verified_types=False):
    prices = {}
    for row in articles:
        if row["tradeTypeCode"] != "A1" or (not verified_types and not 84 <= float(row["area2"]) < 85):
            continue
        floor = re.fullmatch(r"(\d+)/(\d+)", str(row["floorInfo"]).replace(" ", ""))
        if not floor or not 1 < int(floor[1]) < int(floor[2]):
            continue
        # sameAddressGroup=true requests one representative per home.
        key = str(row["articleNo"])
        lowest = row.get("sameAddrMinPrc") or row["dealOrWarrantPrc"]
        prices[key] = min(manwon(lowest), prices.get(key, float("inf")))
    return {"prices": sorted(prices.values())[:3], "count": len(prices)}


def collect(number, fetch, selected=None):
    filters = {}
    names = None
    if selected is not None:
        filters["areaNos"] = ":".join(str(p["pyeongNo"]) for p in selected)
        names = {p["pyeongName"] for p in selected}
    rows = []
    seen = set()
    page = 1
    while True:
        data = fetch(f"/articles/complex/{number}", tradeType="A1", realEstateType="APT",
                     sameAddressGroup="true", order="prc", page=page, **filters)
        batch = data["articleList"]
        more = data["isMoreData"]
        if not isinstance(batch, list) or not isinstance(more, bool):
            raise ValueError("알 수 없는 페이지 형식")
        ids = {str(row["articleNo"]) for row in batch}
        if more and not ids.difference(seen):
            raise ValueError("페이지 진행 중단")
        seen.update(ids)
        rows.extend(row for row in batch if names is None or row["areaName"] in names)
        if not more:
            return summarize(rows, verified_types=names is not None)
        page += 1


def main():
    today = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
    regions = json.loads((ROOT / "regions.json").read_text())
    target = ROOT / "history.json"
    history = json.loads(target.read_text())
    errors = []
    try:
        with requests.Session() as session:
            open_session(session)

            def fetch(path, **params):
                return get(session, path, **params)

            for region, config in regions.items():
                for display, number in config["complexes"]:
                    details = fetch(f"/complexes/{number}")["complexPyeongDetailList"]
                    if not details:
                        raise ValueError(f"{display}: 평형 정보 없음")
                    selected = [p for p in details if 84 <= float(p["exclusiveArea"]) < 85]
                    if selected:
                        row = collect(number, fetch, selected)
                    else:
                        row = {"prices": [], "count": 0}
                    history.setdefault(today, {}).setdefault(region, {})[display] = row
                    print(f"{display}: {row['count']}건", flush=True)
    except requests.HTTPError as error:
        response = error.response
        wait = response.headers.get("Retry-After")
        errors.append(f"네이버 HTTP {response.status_code}" + (f" · Retry-After {wait}" if wait else ""))
    except (OSError, RuntimeError, KeyError, ValueError, TypeError) as error:
        errors.append(str(error))
    if today in history:
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n")
        tmp.replace(target)
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    main()
