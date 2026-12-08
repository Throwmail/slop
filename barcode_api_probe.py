"""Small probe of PosoKanei's read-only barcode endpoint.
Uses truthful identification, honors refusal and rate limits. No bulk crawl.
"""
import json,urllib.request,urllib.error,time,pathlib,os
from pipeline import atomic
BASE="https://api.posokanei.gov.gr"
STATE=pathlib.Path(os.environ.get("BULK_STATE","state"))
def run():
    report={"endpoint":BASE+"/products/barcode/{ean}","results":[]}
    for barcode in ("4056489789291","5200132754054","4056489264057"):
        url=BASE+"/products/barcode/"+barcode
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"BudgetBulkGR/1.0 (+https://github.com/Throwmail/slop)","Accept":"application/json"})
            with urllib.request.urlopen(req,timeout=15) as res:
                if res.geturl()!=url:raise ValueError("Unexpected redirect")
                data=json.loads(res.read(2_000_001))
            # Save only the actual public response, not request headers.
            report["results"].append({"barcode":barcode,"status":200,"response":data})
            print("Barcode",barcode,"response keys",list(data) if isinstance(data,dict) else type(data).__name__,flush=True)
        except urllib.error.HTTPError as e:
            report["results"].append({"barcode":barcode,"status":e.code})
            print("Barcode endpoint HTTP",e.code,flush=True)
            if e.code in (401,403,429,503):break
        except (OSError,ValueError) as e:
            report["results"].append({"barcode":barcode,"error":str(e)[:200]});break
        time.sleep(3)
    atomic(STATE/"barcode-api-probe.json",json.dumps(report,ensure_ascii=False,indent=2).encode())
if __name__=="__main__":run()
