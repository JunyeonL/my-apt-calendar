"""Collect daily aggregate asking prices from Npay's public complex listing view."""
from datetime import datetime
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


def summarize(cards):
    values = []
    for lines in cards:
        sale = next((line for line in lines if line.startswith("매매 ")), None)
        if sale is None:
            if not any(re.match(r"^(전세|월세|단기)\s", line) for line in lines):
                raise ValueError("거래 종류 확인 실패")
            continue
        area = re.search(r"\(전용\s*(\d+(?:\.\d+)?)", " ".join(lines))
        if not area:
            raise ValueError("전용면적 확인 실패")
        if not 84 <= float(area[1]) < 85:
            continue
        floor = next((re.fullmatch(r"(\d+|저|중|고)/(\d+)층", line)
                      for line in lines if re.fullmatch(r"(?:\d+|저|중|고)/\d+층", line)), None)
        if not floor or not floor[1].isdigit() or not 1 < int(floor[1]) < int(floor[2]):
            continue
        match = SALE.match(sale)
        if not match:
            raise ValueError("매매 가격 확인 실패")
        values.append(int(match[1].replace(",", "")) * 10000 + int((match[2] or "0").replace(",", "")))
    return {"prices": sorted(values)[:3], "count": len(values)}


def collect(page, number):
    url = f"https://fin.land.naver.com/complexes/{number}?tab=article"
    response = page.goto(url, wait_until="domcontentloaded", timeout=45000)
    if response is None or not response.ok:
        raise RuntimeError(f"단지 페이지 HTTP {response.status if response else '응답 없음'}")
    heading = page.get_by_role("heading", name=TOTAL)
    cards = page.locator(CARDS)
    empty = page.get_by_text(re.compile(r"^(조건에 맞는 |등록된 |검색된 )?매물이 없습니다\.?$"))
    cards.first.or_(empty.first).first.wait_for(state="visible")
    if not cards.count() and empty.first.is_visible():
        return {"prices": [], "count": 0}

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
                return summarize(rows)
        if loaded > total or loaded == 0:
            raise RuntimeError(f"목록 건수 불일치 ({loaded}/{total})")
        cards.last.scroll_into_view_if_needed()
        cards.nth(loaded).wait_for(state="attached", timeout=15000)
    raise RuntimeError("전체 목록 확인 실패")


def main():
    from playwright.sync_api import sync_playwright
    regions = json.loads((ROOT / "regions.json").read_text())
    target = ROOT / "history.json"
    history = json.loads(target.read_text())
    day = datetime.now(SEOUL).date().isoformat()
    verified = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(locale="ko-KR", viewport={"width": 1440, "height": 900})
        page.set_default_timeout(20000)
        for region, config in regions.items():
            verified[region] = {}
            for name, number in config["complexes"]:
                row = collect(page, number)
                verified[region][name] = row
                print(f"{region} / {name}: {row['count']}건", flush=True)
                time.sleep(2)
        browser.close()
    # Publish only complete daily observations. Failed runs preserve the last day.
    if datetime.now(SEOUL).date().isoformat() != day:
        raise RuntimeError("수집 중 기준일 변경")
    history[day] = verified
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n")
    temp.replace(target)


if __name__ == "__main__":
    main()
