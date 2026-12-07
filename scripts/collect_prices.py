"""Collect daily aggregate asking prices from Npay's public complex listing view."""
import argparse
from datetime import date, datetime
import json
from pathlib import Path
import re
import time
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


def collect(page, number):
    url = f"https://fin.land.naver.com/complexes/{number}?tab=article"
    response = page.goto(url, wait_until="commit", timeout=60000)
    if response is None or not response.ok:
        raise RuntimeError(f"단지 페이지 HTTP {response.status if response else '응답 없음'}")
    heading = page.get_by_role("heading", name=TOTAL)
    cards = page.locator(CARDS)
    empty = page.get_by_text(re.compile(r"^(조건에 맞는 |등록된 |검색된 )?매물이 없습니다\.?$"))
    cards.first.or_(empty.first).first.wait_for(state="visible")
    if not cards.count() and empty.first.is_visible():
        return []

    count = int(TOTAL.match(heading.inner_text())[1].replace(",", ""))
    if count < 1:
        raise ValueError("목록 로딩 미완료")
    # On large complexes narrow the public list before paging through it.
    if count > 150:
        sale = page.get_by_role("button", name=re.compile(r"^매매\s*[1-9][\d,]*$"))
        if sale.count() == 1 and int(re.sub(r"\D", "", sale.inner_text())) < count:
            old_heading = page.get_by_role("heading", name=heading.get_attribute("aria-label") or heading.inner_text().replace("\n", " ").strip(), exact=True)
            sale.click()
            old_heading.wait_for(state="hidden", timeout=15000)
            cards.first.wait_for()
    for _ in range(250):
        total = int(TOTAL.match(heading.inner_text())[1].replace(",", ""))
        loaded = cards.count()
        if loaded == total and total > 0:
            # Read only displayed data; each top-level card groups duplicate ads.
            rows = cards.evaluate_all("""cards => cards.map(card => [
                ...card.innerText.split('\\n').map(s => s.trim()),
                ...Array.from(card.querySelectorAll('li'), li => li.innerText.trim())
            ])""")
            if len(rows) == total:
                return raw_fields(rows)
        if loaded > total or loaded == 0:
            raise RuntimeError(f"목록 건수 불일치 ({loaded}/{total})")
        cards.last.scroll_into_view_if_needed()
        cards.nth(loaded).wait_for(state="attached", timeout=15000)
    raise RuntimeError("전체 목록 확인 실패")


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
        missing = [name for config in regions.values() for name, number in config["complexes"]
                   if not (ROOT / "raw" / day / f"{number}.json").exists()]
        if missing:
            parser.exit(2, f"저장된 원본 부족: {len(missing)}개 단지\n")
    from contextlib import ExitStack
    with ExitStack() as stack:
        page = None
        consecutive_failures = 0
        network_stopped = False
        for region, config in regions.items():
            verified[region] = {}
            for name, number in config["complexes"]:
                try:
                    raw_path = ROOT / "raw" / day / f"{number}.json"
                    if raw_path.exists():
                        snapshot = json.loads(raw_path.read_text(encoding="utf-8"))
                        if snapshot.get("complex_id") != str(number) or snapshot.get("date") != day:
                            raise ValueError(f"캐시 메타데이터 불일치: {raw_path}")
                        cards = snapshot["cards"]
                        print(f"{region} / {name}: 저장본 재사용", flush=True)
                    else:
                        if args.cache_only or day != today.isoformat():
                            raise RuntimeError(f"저장된 원본 없음: {day} / {name}")
                        if page is None:
                            from playwright.sync_api import sync_playwright
                            pw = stack.enter_context(sync_playwright())
                            browser = pw.chromium.launch()
                            stack.callback(browser.close)
                            page = browser.new_page(locale="ko-KR", viewport={"width": 1440, "height": 900})
                            page.set_default_timeout(20000)
                        if network_stopped:
                            raise RuntimeError("연속 접속 실패 또는 접근 제한으로 신규 요청 중단")
                        cards = collect(page, number)
                        consecutive_failures = 0
                        if datetime.now(SEOUL).date() != today:
                            raise RuntimeError("수집 중 기준일 변경")
                        # Save before parsing: parser changes can be replayed without networking.
                        save_json(raw_path, {"date": day, "complex_id": str(number),
                                             "name": name, "collected_at": datetime.now(SEOUL).isoformat(),
                                             "cards": cards})
                        time.sleep(2)
                    row = summarize(cards, details=True)
                    verified[region][name] = row
                    print(f"{region} / {name}: 84㎡ 매매 {row['area84_count']}건, "
                          f"대상 {row['count']}건, 층수 미확정 {row['unknown_floor_count']}건", flush=True)
                except Exception as exc:
                    failures.setdefault(region, {})[name] = str(exc).splitlines()[0][:300]
                    print(f"{region} / {name}: 수집 실패 ({failures[region][name]})", flush=True)
                    if not raw_path.exists():
                        consecutive_failures += 1
                        if consecutive_failures >= 3 or "HTTP 403" in str(exc) or "HTTP 429" in str(exc):
                            network_stopped = True
                    continue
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
