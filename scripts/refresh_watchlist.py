#!/usr/bin/env python3
"""Refresh the selected apartment summary. Preserve previous dates and verified identities."""
import datetime as dt
import json
import os
import re
import argparse
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo
if __package__:
    from .fetch_trades import mcp, group_matches, area_ok, months_for
else:
    from fetch_trades import mcp, group_matches, area_ok, months_for

ROOT=Path(__file__).resolve().parents[1]
PATH=ROOT/"prices/watchlist-summary.json"
TRADES=ROOT/"prices/trade-summary.json"
NEW=[
("힐스테이트 영통",["힐스테이트영통"]),
("영통 아이파크캐슬 1단지",["영통아이파크캐슬1단지","영통아이파크캐슬1"]),
("영통 아이파크캐슬 2단지",["영통아이파크캐슬2단지","영통아이파크캐슬2"]),
("영통 아이파크캐슬 3단지",["영통아이파크캐슬3단지","영통아이파크캐슬3"]),
("영통 SK VIEW",["영통SK뷰","영통SKVIEW","영통에스케이뷰"]),
("영통 롯데캐슬 엘클래스 1단지",["영통롯데캐슬엘클래스1단지","영통롯데캐슬엘클래스1","영통롯데캐슬앨클라스1단지"]),
("영통 롯데캐슬 엘클래스 2단지",["영통롯데캐슬엘클래스2단지","영통롯데캐슬엘클래스2","영통롯데캐슬앨클라스2단지"]),
("래미안 영통 마크원 2단지",["래미안영통마크원2단지","래미안영통마크원2"]),
("영흥숲 푸르지오 파크비엔",["영흥숲푸르지오파크비엔"]),
("영통 에듀파크",["영통에듀파크","영통에듀파크아파트"])]
# Stable Richgo IDs verified against the named complex detail/comparison pages.
YEONGTONG_IDS=dict(zip([n for n,_ in NEW],["a4vKTsZ","a3GWNtg","a2EdQCw","a1YVEqP","a2KgXbf","a2syPmv","a8ewpFg","a4esoxG","a1meiQf","a1dpwcE"]))
BANPO_IDS={"반포자이":"a6jGQXZ","래미안원베일리":"a8ysXJE","래미안퍼스티지":"a1GKgZM","반포래미안트리니원":"a5hPBjx","아크로리버파크":"a3QuPzX","반포리체":"a9qthBs","디에이치반포라클라스":"a5nuhnQ","반포래미안아이파크":"a0RRefj","반포써밋":"a1nLbSd","래미안원펜타스":"a9YMOSF"}
BANPO_ALIASES={"반포자이":["반포자이"],"래미안원베일리":["래미안원베일리"],"래미안퍼스티지":["래미안퍼스티지"],"반포래미안트리니원":["반포래미안트리니원","래미안트리니원","반포주공1단지3주구"],"아크로리버파크":["아크로리버파크"],"반포리체":["반포리체"],"디에이치반포라클라스":["디에이치반포라클라스"],"반포래미안아이파크":["반포래미안아이파크"],"반포써밋":["반포써밋","반포서밋"],"래미안원펜타스":["래미안원펜타스"]}
PANGYO_ALIASES={"봇들마을7단지 엔파트":["봇들7단지엔파트","봇들마을7단지","봇들마을7단지엔파트"],"백현마을2단지":["백현마을2단지"],"백현마을5단지":["백현마을5단지","백현마을5단지주공"],"백현마을6단지":["백현마을6단지","백현마을6단지주공"],"분당파크뷰":["파크뷰","분당파크뷰"],"백현마을7단지":["백현마을7단지","백현마을7단지주공"],"상록마을우성":["상록우성","상록마을우성"],"봇들마을3단지":["판교봇들마을3단지","봇들마을3단지","봇들3단지휴먼시아"],"봇들마을4단지":["봇들마을4단지","봇들마을4단지주공"],"산운마을9단지 대방노블랜드":["산운9단지노블랜드","산운마을9단지대방노블랜드","산운마을9단지"]}
def norm(s):return re.sub(r"[\s·()\-]","",str(s)).lower().removesuffix("아파트")
def resolve(name,aliases):
    for query in [aliases[0],name]:
        results=mcp("search_apartments",{"query":query})["results"]
        print("CANDIDATES "+json.dumps({"name":name,"results":results},ensure_ascii=False),flush=True)
        matches=[r for r in results if norm(r["name"]) in {norm(x) for x in [name,*aliases]} and "수원" in r["address"] and "영통" in r["address"]]
        if len(matches)==1:return matches[0]["danji_id"]
    raise ValueError("영통구 단지 ID 확인 필요")
def households(data):
    for obj in [data,data.get("basic_info"),data.get("basic"),data.get("summary"),data.get("apartment")]:
        if not isinstance(obj,dict):continue
        for key in ("household_count","total_households","households","total_household_count","household_num","total_units","세대수"):
            v=obj.get(key)
            if type(v) is int and v>0:return v
            if isinstance(v,str) and re.fullmatch(r"[\d,]+",v):return int(v.replace(",",""))
    return None
def summarize(data,danji,name):
    groups=[g for g in data["pyeongs"] if group_matches(name,g["private_area_m2"])]
    if not groups:raise ValueError("전용 84㎡ 평형 없음")
    values=[];dates=set();count=0
    for g in groups:
        row=g["sale_listings"];n=row["count"]
        if type(n) is not int or n < 0:
            raise ValueError("Invalid listing count")
        if not row.get("as_of"):
            raise ValueError("Missing source date")
        dt.date.fromisoformat(row["as_of"])
        dates.add(row["as_of"])
        count+=n
        if n:
            lo,hi=row["asking_min_manwon"],row["asking_max_manwon"]
            if type(lo) is not int or type(hi) is not int or not 0<lo<=hi or not row.get("as_of"):raise ValueError("Invalid asking range")
            values.append((lo,hi,g["pyeong"]))
    if len(dates)!=1:raise ValueError("Source date mismatch")
    low=min(values) if values else None
    url="https://m.richgo.ai/realty/danji/"+danji
    if low:url+="?priceType=meme&pyeongType="+str(low[2])
    return {"prices":[low[0]] if low else [],"max_price":max(x[1] for x in values) if values else None,"count":count,"as_of":dates.pop(),"area_groups":[str(g["private_area_m2"]) for g in groups],"url":url,"policy":"richgo-min-v1","source":"리치고(m.richgo.ai)"},groups
def log_result(day, success, total, recovery=False):
    scope="전날 보완" if recovery else "당일"
    message = f"{day} KST · {scope} 호가 확인 {success}/{total}개 단지"
    print(message, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(message + "\n")
    if success != total:
        raise SystemExit(message)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--bootstrap", action="store_true")
    mode.add_argument("--slot", choices=("09", "13", "17"), help="KST refresh round, retry only missing rows")
    mode.add_argument("--manual", action="store_true", help="Recheck every complex, even within a completed round")
    mode.add_argument("--recover-previous", action="store_true",
                      help="After midnight, recover missing prior-day observations without assigning a slot")
    args = parser.parse_args()
    now = dt.datetime.now(ZoneInfo("Asia/Seoul"))
    today = now.date()
    if args.manual:
        args.slot = "17" if now.hour >= 17 else "13" if now.hour >= 13 else "09"
    data=json.loads(PATH.read_text());trades=json.loads(TRADES.read_text()) if TRADES.exists() else {}
    data["regions"].setdefault("영통구",{"complexes":[[n,""] for n,_ in NEW]})
    # The persisted watchlist is the source of truth; never inject unrelated regions.
    data["regions"]={k:data["regions"][k] for k in ["수지구청역","영통구","가락동","반포동","정자&판교"] if k in data["regions"]}
    ids=data.setdefault("richgo_ids",{});units=data.setdefault("households",{})
    total=sum(len(r["complexes"]) for r in data["regions"].values())
    new_alias=dict(NEW)
    today_key=today.isoformat()
    yesterday=(today-dt.timedelta(days=1)).isoformat()
    target_key=yesterday if args.recover_previous else today_key

    def verified(region, name, day):
        row=data["history"].get(day, {}).get(region, {}).get(name, {})
        prices=row.get("prices")
        count=row.get("count")
        return (row.get("as_of")==day and type(count) is int and count>=0
                and isinstance(prices,list)
                and (len(prices)>0 if count else not prices)
                and all(type(p) is int and p>0 for p in prices))

    def current(region, name):
        row = data["history"].get(target_key, {}).get(region, {}).get(name, {})
        if not verified(region, name, target_key):
            return False
        # KST slot labels are zero-padded. Older retries must not overwrite later quotes.
        slot = row.get("refresh_slot")
        return not args.slot or (slot in ("09", "13", "17") and slot >= args.slot)

    pending = [(region, name) for region, config in data["regions"].items()
               for name, *_ in config["complexes"] if args.manual or args.bootstrap or not current(region, name)]
    if not pending:
        log_result(target_key, total, total, args.recover_previous)
        return
    updated = 0
    recovered = 0
    source_dates=Counter()
    for region, name in pending:
        try:
            old=next((data["history"][d][region][name] for d in sorted(data["history"],reverse=True) if name in data["history"][d].get(region,{})),None)
            key=region+"/"+name
            danji=ids.get(key) or (old["url"].split("/danji/")[1].split("?")[0] if old else YEONGTONG_IDS.get(name) or BANPO_IDS.get(name) or resolve(name,new_alias[name]))
            ids[key]=danji
            overview=mcp("get_apartment_overview",{"danji_id":danji})
            if overview.get("danji_id")!=danji:raise ValueError("ID mismatch")
            if region=="영통구" and norm(overview.get("name","")) not in {norm(x) for x in [name,*new_alias[name]]}:raise ValueError("Complex name mismatch")
            if region=="반포동" and norm(overview.get("name","")) not in {norm(x) for x in BANPO_ALIASES[name]}:raise ValueError("Complex name mismatch")
            if region=="정자&판교" and norm(overview.get("name","")) not in {norm(x) for x in PANGYO_ALIASES[name]}:raise ValueError("Complex name mismatch")
            count=households(overview)
            if count:units[key]=count
            else:print("UNIT_SCHEMA "+json.dumps({"name":name,"overview":{k:v for k,v in overview.items() if k!="pyeongs"}},ensure_ascii=False),flush=True)
            row,groups=summarize(overview,danji,name)
            source_dates[row["as_of"]]+=1
            if not args.recover_previous and row["as_of"] == yesterday:
                prior = data["history"].setdefault(yesterday, {}).setdefault(region, {})
                if name not in prior:
                    row["checked_at"] = dt.datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
                    prior[name] = row
                    recovered += 1
                    print("BACKFILL", yesterday, region, name, flush=True)
            if row["as_of"] != target_key:
                raise ValueError("Source date not current: " + row["as_of"]
                                 + " (expected " + target_key + ")")
            row["checked_at"] = dt.datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
            if args.slot:
                row["refresh_slot"] = args.slot
            data["history"].setdefault(row["as_of"],{}).setdefault(region,{})[name]=row
            updated += 1
            print("QUOTE "+json.dumps({"name":name,"region":region,"id":danji,"households":count,**row},ensure_ascii=False),flush=True)
            if args.bootstrap and region=="영통구" and trades.get("months")==months_for(today):
                vals=[];complete=True
                start=trades["months"][0][:4]+"-"+trades["months"][0][4:]+"-01";end=today.replace(day=1).isoformat()
                for p in sorted({g["pyeong"] for g in groups}):
                    t=mcp("get_recent_trades",{"danji_id":danji,"pyeong":p,"limit":30})
                    if t.get("danji_id")!=danji or t.get("pyeong")!=p:raise ValueError("trade identity mismatch")
                    rows=t["trades"]
                    if len(rows)>=30 and min(x["contract_date"] for x in rows)>=start:complete=False
                    vals.extend(int(x["price_manwon"]) for x in rows if start<=x["contract_date"]<end and area_ok(name,float(x["private_area_m2"])))
                trades.setdefault("regions",{}).setdefault(region,{})[name]={"min":min(vals) if vals and complete else None,"max":max(vals) if vals and complete else None,"count":len(vals),"complete":complete}
        except Exception as e:
            print("FAILED "+json.dumps({"region":region,"name":name,"reason":str(e)[:180]},ensure_ascii=False),flush=True)
            if isinstance(e, (OSError, RuntimeError)):
                # Stop after a service failure and keep any verified rows.
                break
    success = sum(current(region, name) for region, config in data["regions"].items()
                  for name, *_ in config["complexes"])
    # An earlier successful observation cannot mask a failed manual lookup.
    if args.manual:
        success = updated
    if updated and not args.recover_previous:
        data["status"] = {"date": today_key, "success": success, "total": total}
        if args.slot:
            data["status"]["refresh_slot"] = args.slot
        if success == total:
            data["last_success_at"] = dt.datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
    if recovered or (args.recover_previous and updated):
        # This is a historical observation, not a successful current-day round.
        # checked_at records when it was actually retrieved; never invent a slot.
        prior_success=sum(verified(region,name,yesterday) for region,config in data["regions"].items()
                          for name,*_ in config["complexes"])
        data["last_backfill"]={"date":yesterday,"success":prior_success,"total":total,
                               "checked_at":dt.datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")}
    diagnostic={"target_date":target_key,"slot":args.slot,"recovery":args.recover_previous,
                "source_dates":dict(sorted(source_dates.items())),"confirmed":success,"total":total,
                "backfilled":recovered+(updated if args.recover_previous else 0)}
    print("SOURCE_DIAGNOSTICS "+json.dumps(diagnostic,ensure_ascii=False),flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as summary:
            summary.write("Source dates: "+json.dumps(diagnostic,ensure_ascii=False)+"\n")
    if updated or recovered:
        PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        if trades and args.bootstrap:
            TRADES.write_text(json.dumps(trades, ensure_ascii=False, indent=2) + "\n")
    log_result(target_key, success, total, args.recover_previous)
if __name__=="__main__":main()
