"""Offline import of user-captured, normally accessible retailer pages.

No networking. Accepts only minimal public product evidence (title, displayed
product code, price lines, nutrition table cells). All ambiguous records go
to review. Input is a JSON array or single object from site/capture.html.
Use --output to write candidates, inspect before publishing to shopping_checks.
"""
import argparse,datetime as dt,json,re,pathlib
from urllib.parse import urlparse
from sklavenitis_pilot import norm,package,nutrition,parse_number

def parse_capture(c):
    u=urlparse(c["url"])
    if u.scheme!="https" or u.hostname not in ("www.sklavenitis.gr","sklavenitis.gr") or u.username or u.password or u.query or u.fragment:
        raise ValueError("Invalid retailer URL")
    names=list(dict.fromkeys(x.strip() for x in c["titles"] if x.strip()))
    ids=list(dict.fromkeys(c["codes"]))
    if len(names)!=1 or len(ids)!=1 or not re.fullmatch(r"\d{5,9}",ids[0]):raise ValueError("Ambiguous product identity")
    name=names[0];w,unit=package(name);n=nutrition(c["tables"])
    if not w or not n or n["basis"]!="100"+unit:raise ValueError("Unresolved pack or nutrition basis")
    if c.get("unavailable"):raise ValueError("Unavailable")
    if re.search(r"κονσερβ|τονοσ|σαρδελ|με κοκ|με οστ|με κελυφ|με φλουδ|ολοκληρ.*κοτοπου|αξεφλουδ|δωρο|bonus|\+\s*\d",norm(name)) or c.get("weight_warning"):
        raise ValueError("Edible quantity or bonus pack requires review")
    def numbers(lines,pat):
        return {parse_number(m) for line in lines for m in re.findall(pat,norm(line))}
    p=numbers(c["prices"],r"(?<![\d.,])(\d+(?:[.,]\d{1,2})?)\s*€\s*/\s*τεμ\.?")
    units=numbers(c["prices"],r"(?<![\d.,])(\d+(?:[.,]\d{1,2})?)\s*€\s*/\s*(?:κιλο|kg|λιτρο|lt|l)\b")
    # Require independent unit-price agreement rather than picking among
    # multiple prices. Rounding up/down by 0.01 €/pack is allowed.
    if len(p)!=1 or not units:raise ValueError("Ambiguous or uncorroborated price")
    price=next(iter(p))
    if price<=0 or not any(abs(price-x*w/1000)<=.015 for x in units):raise ValueError("Package/price mismatch")
    date=dt.date.fromisoformat(c["date"])
    if date>dt.date.today():raise ValueError("Future observation date")
    return dict(id=ids[0],name=name,shop="Sklavenitis",weight=w,unit=unit,price=price,protein=n["protein"],kcal=n["kcal"],price_date=str(date),checked_at=str(date),price_source=c["url"],label_source=c["url"],discount=False,evidence_kind="browser_snapshot",price_age_note="Price displayed on user-captured retailer page; location may affect availability",type="Needs category review",category="Unclassified")
def process(records):
    if isinstance(records,dict) and records.get("format")=="budget-bulk-browser-captures-v2":records=records["captures"]
    if isinstance(records,dict):records=[records]
    if not isinstance(records,list):raise ValueError("Expected array of captures")
    accepted={};review=[]
    for c in records:
        try:
            row=parse_capture(c)
            old=accepted.get(row["id"])
            if old and old["price_date"]==row["price_date"] and (old["protein"],old["kcal"],old["weight"],old["price"])!=(row["protein"],row["kcal"],row["weight"],row["price"]):
                accepted.pop(row["id"])
                review.append({"id":row["id"],"reason":"Conflicting same-day captures"});continue
            if not old or old["price_date"]<=row["price_date"]:accepted[row["id"]]=row
        except (ValueError,KeyError,TypeError) as e:
            review.append({"url":c.get("url") if isinstance(c,dict) else None,"reason":str(e)})
    conflicted={x["id"] for x in review if "id" in x}
    return {"accepted":[v for k,v in accepted.items() if k not in conflicted],"review":review}
def self_test():
    c={"url":"https://www.sklavenitis.gr/eidi-artozacharoplasteioy/example/old-code-241044/","titles":["TEST Bread 720g"],"codes":["1222792"],"date":"2026-01-01","prices":["1,47 €/τεμ.","2,04 €/κιλό"],"tables":[[["","Ανά 100g","Ανά φέτα 30g"],["Ενέργεια","1164kJ/276kcal","83kcal"],["Πρωτεΐνες","10,0g","3,0g"]]]}
    r=parse_capture(c);assert r["id"]=="1222792" and r["protein"]==10 and r["kcal"]==276 and r["price"]==1.47
    for change in ({"prices":["1,47 €/τεμ.","9 €/κιλό"]},{"codes":["1222792","1222793"]},{"unavailable":True},{"tables":[]},{"weight_warning":True}):
        assert process([{**c,**change}])["review"]
    assert len(process({"format":"budget-bulk-browser-captures-v2","captures":[c]})["accepted"])==1
    print("Offline capture tests passed")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("input",nargs="?");p.add_argument("--output",default="snapshot-candidates.json");p.add_argument("--test",action="store_true");a=p.parse_args()
    if a.test:self_test()
    elif a.input:
        result=process(json.loads(pathlib.Path(a.input).read_text(encoding="utf-8")))
        pathlib.Path(a.output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        print("Accepted",len(result["accepted"]),"Review",len(result["review"]))
    else:p.error("Supply capture JSON or --test")
