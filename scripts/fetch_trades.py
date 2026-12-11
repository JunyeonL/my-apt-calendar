#!/usr/bin/env python3
"""Monthly six completed months of MOLIT apartment sales, no individual records published."""
import datetime as dt
import argparse
import time
import json
import os
import re
import urllib.parse
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
DEST=ROOT/"prices/trade-summary.json"
BASE="https://apis.data.go.kr/1613000/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade"
# Exact normalized aliases, scoped to legal dong and district.
CONFIG={
"수지구청역":("41465",{
"수지파크푸르지오":("풍덕천동",["수지파크푸르지오"]),
"래미안수지이스트파크":("풍덕천동",["래미안수지이스트파크"]),
"진산마을삼성래미안5차":("풍덕천동",["진산마을삼성래미안5차","진산마을삼성5차","진산마을삼성래미안5","진산마을삼성래미안"]),
"신정마을7단지 상록":("풍덕천동",["신정마을7단지상록","신정7단지상록","신정마을상록7단지","신정마을상록(7단지)"]),
"e편한세상수지":("풍덕천동",["e편한세상수지"]),
"수지현대":("풍덕천동",["수지현대","현대"]),
"신정마을우성":("풍덕천동",["신정마을우성","신정6단지우성","신정마을6단지우성","신정마을우성(6단지)","우성"]),
"신정마을6단지 상록":("풍덕천동",["신정마을6단지상록","신정6단지상록","신정마을상록6단지","신정마을상록(6단지)"]),
"수지진산마을푸르지오":("풍덕천동",["수지진산마을푸르지오","진산마을푸르지오"]),
"수지한국":("풍덕천동",["수지한국","한국"])}),
"가락동":("11710",{
"헬리오시티":("가락동",["헬리오시티"]),
"가락래미안파크팰리스":("가락동",["가락래미안파크팰리스","래미안파크팰리스"]),
"가락쌍용1차":("가락동",["가락쌍용1차","쌍용1차","쌍용(1차)"]),
"삼환가락":("가락동",["삼환가락","삼환"]),
"가락극동":("가락동",["가락극동","극동"]),
"가락금호":("가락동",["가락금호","금호"]),
"가락쌍용2차":("가락동",["가락쌍용2차","쌍용2차","쌍용(2차)"]),
"가락미륭":("가락동",["가락미륭","미륭"]),
"송파동부센트레빌":("가락동",["송파동부센트레빌","동부센트레빌"]),
"가락대림":("가락동",["가락대림","대림"])})}
CONFIG["영통구"]=("41117",{
"힐스테이트 영통":("망포동",["힐스테이트영통"]),
"영통 아이파크캐슬 1단지":("망포동",["영통아이파크캐슬1단지"]),
"영통 아이파크캐슬 2단지":("망포동",["영통아이파크캐슬2단지"]),
"영통 아이파크캐슬 3단지":("망포동",["영통아이파크캐슬3단지"]),
"영통 SK VIEW":("망포동",["영통SK뷰","영통SKVIEW"]),
"영통 롯데캐슬 엘클래스 1단지":("망포동",["영통롯데캐슬엘클래스1단지"]),
"영통 롯데캐슬 엘클래스 2단지":("망포동",["영통롯데캐슬엘클래스2단지"]),
"래미안 영통 마크원 2단지":("신동",["래미안영통마크원2단지"]),
"영흥숲 푸르지오 파크비엔":("원천동",["영흥숲푸르지오파크비엔"]),
"영통 에듀파크":("영통동",["영통에듀파크","황골마을주공1단지"])})
CONFIG["반포동"]=("11650",{"반포자이":["반포동",["반포자이"]],"래미안원베일리":["반포동",["래미안원베일리"]],"래미안퍼스티지":["반포동",["래미안퍼스티지"]],"반포래미안트리니원":["반포동",["반포래미안트리니원","래미안트리니원","반포주공1단지3주구"]],"아크로리버파크":["반포동",["아크로리버파크"]],"반포리체":["반포동",["반포리체"]],"디에이치반포라클라스":["반포동",["디에이치반포라클라스"]],"반포래미안아이파크":["반포동",["반포래미안아이파크"]],"반포써밋":["반포동",["반포써밋","반포서밋"]],"래미안원펜타스":["반포동",["래미안원펜타스"]]})
def norm(s):
    return re.sub(r"[\s·()\-]","",s).lower().removesuffix("아파트")
def months_for(today):
    y,m=today.year,today.month
    return [f"{(y*12+m-1-i)//12:04d}{(y*12+m-1-i)%12+1:02d}" for i in range(6,0,-1)]
def area_ok(name,area):
    if name=="진산마을삼성래미안5차":return 83.88<=area<=84.21
    if name=="가락미륭":return 83.57<=area<=83.59
    if name=="가락금호":return 84<=area<=85
    return 84<=area<85
def request(code,month,key):
    rows=[]
    for page in range(1,51):
        params=urllib.parse.urlencode(dict(serviceKey=urllib.parse.unquote(key),LAWD_CD=code,DEAL_YMD=month,pageNo=page,numOfRows=1000))
        try:
            with urllib.request.urlopen(BASE+"?"+params,timeout=40) as res:
                root=ET.fromstring(res.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"MOLIT API HTTP {e.code}; check service authorization") from None
        except Exception as e:
            raise RuntimeError("MOLIT API "+type(e).__name__) from None
        result=root.findtext(".//resultCode") or root.findtext(".//returnReasonCode")
        if result not in ("00","000","0"):
            raise RuntimeError(f"MOLIT API response code {result}; check service authorization")
        batch=[{c.tag:(c.text or "").strip() for c in item} for item in root.findall(".//items/item")]
        rows.extend(batch)
        total=int(root.findtext(".//totalCount") or 0)
        if len(rows)>=total:
            print(f"{code} {month}: {len(rows)} records",flush=True)
            return rows
        if not batch:raise RuntimeError("Incomplete API pagination")
    raise RuntimeError("Pagination exceeded safety limit")
def trade_stats(values,complete=True):
    # For tied highest prices, show the most recent contract date.
    prices=[p for p,d in values]
    high=max(prices) if prices else None
    dates=[d for p,d in values if p==high and d]
    return {"min":min(prices) if prices else None,"max":high,
            "max_date":max(dates) if dates else None,"count":len(prices),"complete":complete}
def contract_date(row):
    try:return dt.date(int(row["dealYear"]),int(row["dealMonth"]),int(row["dealDay"])).isoformat()
    except (ValueError,KeyError,TypeError):return None
def aggregate(rows,config):
    result={}
    for name,(dong,aliases) in config.items():
        aliases={norm(x) for x in aliases}
        values=[]
        for row in rows:
            if row.get("umdNm")!=dong or norm(row.get("aptNm","")) not in aliases:continue
            if row.get("cdealDay","").strip() not in ("","-"):continue
            try:area=float(row["excluUseAr"]);price=int(row["dealAmount"].replace(",",""))
            except (ValueError,KeyError):continue
            if area_ok(name,area) and price>0:values.append((price,contract_date(row)))
        result[name]=trade_stats(values)
    return result
def mcp(name,args):
    time.sleep(2)
    body={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}}
    req=urllib.request.Request("https://m.richgo.ai/api/mcp",data=json.dumps(body).encode(),headers={"Content-Type":"application/json","Accept":"application/json, text/event-stream","User-Agent":"personal-apartment-watchlist/1.0"})
    with urllib.request.urlopen(req,timeout=20) as res:
        raw=res.read().decode()
        if "text/event-stream" in res.headers.get("Content-Type",""):
            raw=[x[5:].strip() for x in raw.splitlines() if x.startswith("data:")][0]
    response=json.loads(raw)
    if "error" in response or response.get("result",{}).get("isError"):raise RuntimeError("Richgo MCP error")
    result=response["result"]
    return result.get("structuredContent") or json.loads(result["content"][0]["text"])
def group_matches(name,area):
    parts=str(area).split("~")
    try:lo=float(parts[0]);hi=float(parts[-1])
    except ValueError:return False
    if name=="진산마을삼성래미안5차":return 83.88<=lo<=hi<=84.21
    if name=="가락미륭":return 83.57<=lo<=hi<=83.59
    if name=="가락금호":return 84<=lo<=hi<=85
    return 84<=lo<=hi<85
def annotate_trade(result, prior, today):
    """Mark a verified increase, not initial observations or unchanged records."""
    result=dict(result)
    if result.get("complete") is not True:
        return result
    result["checked_on"]=today.isoformat()
    old,new=prior.get("max"),result.get("max")
    if prior.get("complete") is True and old is not None and new is not None and new>old:
        result["new_high_on"]=today.isoformat()
    elif old==new and new is not None and prior.get("new_high_on"):
        result["new_high_on"]=prior["new_high_on"]
    return result

def richgo_report(months,today,existing=None):
    source=json.loads((ROOT/"prices/watchlist-summary.json").read_text())
    report={"months":months,"as_of":today.isoformat(),"source":"국토교통부 실거래가 (리치고 제공)","regions":{},"schema_version":2}
    existing=existing if existing and existing.get("months")==months else {}
    start=months[0][:4]+"-"+months[0][4:]+"-01"
    end=today.replace(day=1).isoformat()
    # All relevant supply-size groups, not just the cheapest asking size.
    for region,config in source["regions"].items():
        report["regions"][region]={}
        for name,*_ in config["complexes"]:
            prior=existing.get("regions",{}).get(region,{}).get(name,{})
            if prior.get("complete") is True and prior.get("checked_on")==today.isoformat() and (prior.get("max_date") or prior.get("count")==0):
                report["regions"][region][name]=prior
                continue
            try:
                row=next(source["history"][date][region][name] for date in sorted(source["history"],reverse=True) if name in source["history"][date].get(region,{}))
                danji=row["url"].split("/danji/")[1].split("?")[0]
                overview=mcp("get_apartment_overview",{"danji_id":danji})
                if overview.get("danji_id")!=danji:raise ValueError("ID mismatch")
                groups=sorted({g["pyeong"] for g in overview["pyeongs"] if group_matches(name,g["private_area_m2"])})
                if not groups:raise ValueError("No verified area group")
                values=[];complete=True;issues=[]
                for pyeong in groups:
                    try:
                        data=mcp("get_recent_trades",{"danji_id":danji,"pyeong":pyeong,"limit":30})
                        if data.get("danji_id")!=danji or str(data.get("pyeong")).strip()!=str(pyeong).strip():
                            raise ValueError("Trade identity mismatch: requested "+str(pyeong)+", received "+str(data.get("pyeong")))
                        trades=data["trades"]
                        if len(trades)>=30 and min(t["contract_date"] for t in trades)>=start:
                            complete=False
                            issues.append("최근 30건 제한")
                        for t in trades:
                            if start<=t["contract_date"]<end and area_ok(name,float(t["private_area_m2"])):
                                price=int(t["price_manwon"])
                                if price>0:values.append((price,t["contract_date"]))
                    except Exception as exc:
                        complete=False
                        issues.append(str(exc)[:120])
                        print("GROUP FAILED "+json.dumps({"region":region,"name":name,"pyeong":pyeong,"reason":str(exc)[:120]},ensure_ascii=False),flush=True)
                result=trade_stats(values,complete)
                if not complete:
                    result["reason"]="; ".join(dict.fromkeys(issues))
                    # A partial response cannot erase a previously verified higher observation.
                    if prior.get("max") is not None and (result["max"] is None or prior["max"]>result["max"]):
                        result["max"]=prior["max"]
                        result["max_date"]=prior.get("max_date")
                    if prior.get("min") is not None:
                        result["min"]=min(prior["min"],result["min"]) if result["min"] is not None else prior["min"]
                result=annotate_trade(result,prior,today)
                report["regions"][region][name]=result
                print("TRADE "+json.dumps({"region":region,"name":name,**result},ensure_ascii=False),flush=True)
            except Exception as exc:
                report["regions"][region][name]={**(prior or {"min":None,"max":None,"max_date":None,"count":None}),"complete":False,"reason":str(exc)[:120]}
                print("FAILED "+json.dumps({"region":region,"name":name,"reason":str(exc)[:120]},ensure_ascii=False),flush=True)
                # Preserve confirmed rows even if another complex is unavailable.
                # Unconfirmed or unchecked complexes will be retried.
    return report
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--richgo",action="store_true");args=parser.parse_args()
    today=dt.datetime.now(ZoneInfo("Asia/Seoul")).date()
    months=months_for(today)
    existing={}
    if DEST.exists():
        existing=json.loads(DEST.read_text())
        watch=json.loads((ROOT/"prices/watchlist-summary.json").read_text())
        expected={(r,c[0]) for r,v in watch["regions"].items() for c in v["complexes"]}
        covered={(r,n) for r,v in existing.get("regions",{}).items() for n in v}
        if (existing.get("months")==months and expected<=covered and existing.get("schema_version")==2
                and all(existing["regions"][r][n].get("complete") is True and existing["regions"][r][n].get("checked_on")==today.isoformat() for r,n in expected)):
            print("Current monthly window already collected");return
    if args.richgo:
        report=richgo_report(months,today,existing)
        DEST.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        return
    key=os.environ.get("DATA_GO_KR_API_KEY","")
    if not key:raise SystemExit("DATA_GO_KR_API_KEY not configured")
    report={"months":months,"as_of":today.isoformat(),"source":"국토교통부 아파트 매매 실거래가 공개자료","regions":{},"schema_version":2}
    for region,(code,config) in CONFIG.items():
        rows=[]
        for month in months:rows.extend(request(code,month,key))
        previous=existing.get("regions",{}).get(region,{}) if existing.get("months")==months else {}
        report["regions"][region]={name:annotate_trade(row,previous.get(name,{}),today) for name,row in aggregate(rows,config).items()}
        print("RESULT "+json.dumps({region:report["regions"][region]},ensure_ascii=False),flush=True)
        print("OBSERVED NAMES "+json.dumps(sorted({(r.get("umdNm",""),r.get("aptNm","")) for r in rows if r.get("umdNm") in {d for d,a in config.values()}}),ensure_ascii=False),flush=True)
    DEST.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
if __name__=="__main__":main()
