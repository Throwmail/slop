"""Recover historical public retailer evidence from Common Crawl's official HF mirror."""
import json,io,re,datetime as dt,time,sys
from pathlib import Path
from urllib.parse import urlparse
import requests
from warcio.archiveiterator import ArchiveIterator
from sklavenitis_pilot import ProductHTML,clean,norm
from snapshot_import import parse_capture

ROOTS={"allantika","trofima-pantopoleioy","eidi-proinoy-rofimata","katepsygmena","freska-froyta-lachanika","anapsyktika-nera-chymoi","giaoyrtia-kremes-galaktos-epidorpia-psygeioy","mpiskota-sokolates-zacharodi","turokomika-futika-anapliromata","galata-rofimata-chymoi-psygeioy","ayga-voytyro-nopes-zymes-zomoi","orektika-delicatessen","eidi-artozacharoplasteioy","xiroi-karpoi-snak"}
def root(u):
    p=urlparse(u).path.strip("/").split("/")
    return p[1] if p[0]=="katigories" and len(p)>1 else p[0]

def download(r):
    path=r["filename"]; n=int(r["length"]); off=int(r["offset"])
    if not re.fullmatch(r"crawl-data/CC-MAIN-\d{4}-\d{2}/segments/[\d.]+/warc/CC-MAIN-[\d-]+\.warc\.gz",path) or not 0<n<3000000 or off<0:raise ValueError("invalid WARC locator")
    url="https://huggingface.co/buckets/commoncrawl/commoncrawl/resolve/"+path
    with requests.get(url,headers={"Range":f"bytes={off}-{off+n-1}","Accept-Encoding":"identity","User-Agent":"BudgetBulkGR/1.0"},stream=True,timeout=(15,30)) as res:
        if res.status_code!=206:raise RuntimeError(f"archive HTTP {res.status_code}; host {urlparse(res.url).hostname}")
        if not re.fullmatch(fr"bytes {off}-{off+n-1}/\d+",res.headers.get("Content-Range","")):raise RuntimeError("incorrect archive range")
        data=res.raw.read(n+1)
        if len(data)!=n:raise RuntimeError("archive length mismatch")
    for rec in ArchiveIterator(io.BytesIO(data)):
        if rec.rec_type=="response" and rec.rec_headers.get_header("WARC-Target-URI")==r["url"] and rec.http_headers.get_statuscode()=="200":
            return rec.content_stream().read(5000000).decode("utf-8",errors="replace")
    raise ValueError("no matching WARC response")

def parse(r,html):
    p=ProductHTML();p.feed(html);t=clean(" ".join(p.text))
    date=dt.datetime.strptime(r["timestamp"],"%Y%m%d%H%M%S").date().isoformat()
    c={"url":r["url"],"titles":p.titles,"codes":re.findall(r"Κωδικός\s*:\s*(\d{5,9})\b",t,re.I),"tables":p.tables,"prices":[t],"date":date,"unavailable":bool(re.search(r"προσωρινα μη διαθεσιμο|εξαντληθηκε|μη διαθεσιμο",norm(t)))}
    row=parse_capture(c)
    row["evidence_kind"]="archive_snapshot"
    row["price_age_note"]="Historical retailer capture; not a current offer"
    row["archive_evidence"]={k:r[k] for k in ("timestamp","filename","offset","length","digest")}
    return row

def main():
    folder=Path(sys.argv[1]);out=folder/"archive-observations.json"
    records=json.loads((folder/"archive-probe.json").read_text())["candidate_records"]
    records=[r for r in records if root(r["url"]) in ROOTS and r["url"].startswith("https://www.sklavenitis.gr/")]
    # Prefer diverse product departments and longer descriptive names.
    records.sort(key=lambda r:(-len(r["url"]),r["url"]))
    result=json.loads(out.read_text()) if out.exists() else {"accepted":[],"review":[],"network_errors":[],"eligible_urls":len(records)}
    seen={r["url"] for r in result["review"]}|{r["label_source"] for r in result["accepted"]}
    errors=0
    def save():
        out.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    for i,r in enumerate([r for r in records if r["url"] not in seen][:int(sys.argv[2])]):
        try:
            html=download(r);errors=0
            try:
                row=parse(r,html);result["accepted"].append(row)
                print("ACCEPT",row["name"],row["price"],row["protein"],row["kcal"],flush=True)
            except (ValueError,KeyError,TypeError) as e:
                result["review"].append({"url":r["url"],"reason":str(e)})
                print("REVIEW",str(e),r["url"],flush=True)
        except Exception as e:
            errors+=1;result["network_errors"].append({"url":r["url"],"error":str(e)[:300]})
            print("NETWORK",str(e)[:300],flush=True)
        save()
        if errors>=3:break
        time.sleep(1)
    print("TOTAL",len(result["accepted"]),len(result["review"]),len(result["network_errors"]),flush=True)
if __name__=="__main__":main()
