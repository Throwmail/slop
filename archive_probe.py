"""One-time feasibility test of independent historical public web archives.
No requests are sent to retailer servers. Keep only factual observations and
archive pointers, not raw HTML. A capture date is a historical price date.
"""
import datetime as dt,json,collections,os,pathlib,re,time,urllib.request,urllib.error,urllib.parse,gzip
from pipeline import atomic
from sklavenitis_collect import parse
from sklavenitis_pilot import package
STATE=pathlib.Path(os.environ.get("BULK_STATE","state"))
UA="BudgetBulkGR/1.0 (+https://github.com/Throwmail/slop)"
def get(url,limit=10_000_000,headers=None):
    req=urllib.request.Request(url,headers={"User-Agent":UA,**(headers or {})})
    with urllib.request.urlopen(req,timeout=25) as r:
        if urllib.parse.urlparse(r.geturl()).hostname not in ("index.commoncrawl.org","data.commoncrawl.org"):raise ValueError("Unexpected redirect")
        b=r.read(limit+1)
        if len(b)>limit:raise ValueError("Response too large")
        return b,r.status
def query(crawl,prefix):
    q=urllib.parse.urlencode({"url":prefix,"output":"json","filter":["status:200","mime:text/html"],"collapse":"urlkey"},doseq=True)
    b,_=get("https://index.commoncrawl.org/"+crawl+"-index?"+q,18_000_000)
    return [json.loads(l) for l in b.splitlines() if l.strip()]
def is_product(u):
    p=urllib.parse.urlparse(u)
    return p.hostname in ("www.sklavenitis.gr","sklavenitis.gr") and not p.query and bool(re.search(r"-\d{5,9}/?$",p.path))
def capture(r):
    fname=r["filename"];offset=int(r["offset"]);size=int(r["length"])
    if not re.fullmatch(r"crawl-data/CC-MAIN-\d{4}-\d{2}/segments/[\d.]+/warc/[\w.-]+\.warc\.gz",fname) or not 0<size<3_000_000 or offset<0:raise ValueError("Invalid WARC range")
    b,status=get("https://data.commoncrawl.org/"+fname,size,{"Range":f"bytes={offset}-{offset+size-1}"})
    if status!=206 or len(b)!=size:raise ValueError("Invalid archive range response")
    from warcio.archiveiterator import ArchiveIterator
    import io
    for rec in ArchiveIterator(io.BytesIO(b)):
        if rec.rec_type=="response":
            u=rec.rec_headers.get_header("WARC-Target-URI")
            if u!=r["url"]:raise ValueError("Capture URL mismatch")
            raw=rec.content_stream().read(5_000_001)
            if len(raw)>5_000_000:raise ValueError("Oversized page")
            html=raw.decode("utf-8-sig",errors="strict")
            row=parse(html,u)
            row["checked_at"]=dt.datetime.strptime(r["timestamp"],"%Y%m%d%H%M%S").date().isoformat()
            row["archive"]={k:r[k] for k in ("url","timestamp","filename","offset","length","digest") if k in r}
            return row
    raise ValueError("No HTTP response record")
def main():
    report={"queries":[],"captures":[],"candidate_count":0}
    candidates={}
    for crawl in ("CC-MAIN-2026-47","CC-MAIN-2026-43","CC-MAIN-2026-39"):
        for prefix in ("www.sklavenitis.gr/katigories/*","www.sklavenitis.gr/en/katigories/*"):
            try:
                rows=query(crawl,prefix)
                product=[r for r in rows if is_product(r["url"])]
                report["queries"].append({"crawl":crawl,"prefix":prefix,"count":len(rows),"product_count":len(product)})
                for r in product:
                    old=candidates.get(r["url"])
                    if not old or old["timestamp"]<r["timestamp"]:candidates[r["url"]]=r
                print(crawl,prefix,"rows",len(rows),"product",len(product),flush=True)
            except urllib.error.HTTPError as e:
                report["queries"].append({"crawl":crawl,"prefix":prefix,"http":e.code})
                print("Index HTTP",e.code,flush=True)
                if e.code in (401,403,429,503):
                    atomic(STATE/"archive-probe.json",json.dumps(report,ensure_ascii=False,indent=2).encode());return
            except (OSError,ValueError) as e:
                report["queries"].append({"crawl":crawl,"prefix":prefix,"error":str(e)[:200]})
            time.sleep(3)
        if len(candidates)>=200:break
    report["candidate_count"]=len(candidates)
    report["candidate_records"]=list(candidates.values())
    atomic(STATE/"archive-probe.json",json.dumps(report,ensure_ascii=False,indent=2).encode())
    prioritized=sorted(candidates.values(),key=lambda r:(not any(k in r["url"] for k in ("xiroi-karpoi","ospria","giaoyrtia","nuts-snacks")),r["url"]))
    for r in prioritized[:12]:
        try:
            row=capture(r)
            report["captures"].append(row)
            print(row["id"],row["status"],row["name"],row["price"],row["nutrition"],row["reasons"],flush=True)
        except (OSError,ValueError,KeyError) as e:
            report["captures"].append({"url":r["url"],"error":str(e)[:200]})
            print("Capture error",str(e)[:200],flush=True)
            if isinstance(e,urllib.error.HTTPError) and e.code in (401,403,429,503):break
        time.sleep(2)
    atomic(STATE/"archive-probe.json",json.dumps(report,ensure_ascii=False,indent=2).encode())
    print("Archive feasibility",len(candidates),"unique URLs",sum(r.get("status")=="accepted" for r in report["captures"]),"accepted",flush=True)
if __name__=="__main__":main()
