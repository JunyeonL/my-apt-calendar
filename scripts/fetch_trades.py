#!/usr/bin/env python3
"""Monthly six completed months of MOLIT apartment sales, no individual records published."""
import datetime as dt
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
            if area_ok(name,area) and price>0:values.append(price)
        result[name]={"min":min(values) if values else None,"max":max(values) if values else None,"count":len(values)}
    return result
def main():
    today=dt.datetime.now(ZoneInfo("Asia/Seoul")).date()
    months=months_for(today)
    if DEST.exists() and json.loads(DEST.read_text()).get("months")==months:
        print("Current monthly window already collected");return
    key=os.environ.get("DATA_GO_KR_API_KEY","")
    if not key:raise SystemExit("DATA_GO_KR_API_KEY not configured")
    report={"months":months,"as_of":today.isoformat(),"source":"국토교통부 아파트 매매 실거래가 공개자료","regions":{}}
    for region,(code,config) in CONFIG.items():
        rows=[]
        for month in months:rows.extend(request(code,month,key))
        report["regions"][region]=aggregate(rows,config)
        print("RESULT "+json.dumps({region:report["regions"][region]},ensure_ascii=False),flush=True)
        print("OBSERVED NAMES "+json.dumps(sorted({(r.get("umdNm",""),r.get("aptNm","")) for r in rows if r.get("umdNm") in {d for d,a in config.values()}}),ensure_ascii=False),flush=True)
    DEST.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
if __name__=="__main__":main()
