"""Authorized Sklavenitis catalogue acquisition; sequential, bounded, resumable.
User reports retailer permission for collection and use. No access-control
circumvention, logins, proxies, or requests outside allowed public paths.
"""
import collections, datetime as dt, gzip, json, os, pathlib, re, sys, time
import urllib.request, urllib.error, urllib.robotparser
from urllib.parse import urlparse
import xml.etree.ElementTree as ET
from sklavenitis_pilot import ProductHTML, clean, norm, package, nutrition, parse_number
from pipeline import atomic

BASE="https://www.sklavenitis.gr"
UA="BudgetBulkGR/1.0 (+https://github.com/Throwmail/slop)"
STATE=pathlib.Path(os.environ.get("BULK_STATE","state"))
FILE=STATE/"sklavenitis-cache.json"
HOSTS={"www.sklavenitis.gr","sklavenitis.gr"}
ROOTS={"trofima-pantopoleioy","eidi-proinoy-rofimata","xiroi-karpoi-snak","giaoyrtia-kremes-galaktos-epidorpia-psygeioy","galata-rofimata-chymoi-psygeioy","turokomika-futika-anapliromata","allantika","katepsygmena","katepsygmena-trofima","kreas-poylerika","kreatika-poylerika","kreata-poylerika","psaria-thalassina","froyta-lachanika","artopoieio","psomia-artoskevasmata","zymes-psomakia-pites","ayga-voytyra-margarines","voytyra-margarines-ayga","ayga","pagota","elaiolada-ladia","rofimata","anapsyktika-nera","etoima-geymata","fytika-proionta"}
class Stop(Exception):pass
def today():return dt.datetime.now(dt.timezone.utc).date().isoformat()
def allowed(url):
    u=urlparse(url)
    return u.scheme=="https" and u.hostname in HOSTS and not u.username and not u.password and not u.query and not u.fragment
def product_url(url):
    if not allowed(url):return False
    path=urlparse(url).path.strip("/").split("/")
    if path and path[0]=="katigories":path=path[1:]
    return len(path)>=3 and path[0] in ROOTS and bool(re.search(r"-\d{5,9}$",path[-1]))
def product_id(url):return re.search(r"-(\d{5,9})/?$",urlparse(url).path)[1]
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed(newurl):raise Stop("Unexpected redirect; stopped")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
class Client:
    def __init__(self):
        self.last=0;self.robots=None;self.delay=2.5
        self.opener=urllib.request.build_opener(Redirect())
    def get(self,url,limit=6_000_000,robots=True):
        if not allowed(url):raise Stop("Unexpected host/path")
        if robots and (not self.robots or not self.robots.can_fetch(UA,url)):
            raise Stop("robots.txt disallows URL")
        time.sleep(max(0,self.delay-(time.monotonic()-self.last)))
        self.last=time.monotonic()
        try:
            with self.opener.open(urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"text/html,application/xml,text/xml,*/*;q=0.1"}),timeout=15) as r:
                if not allowed(r.geturl()):raise Stop("Unexpected final URL")
                d=r.read(limit+1)
                if len(d)>limit:raise ValueError("Response too large")
                return d,r.geturl(),r.headers.get("Content-Type","")
        except urllib.error.HTTPError as e:
            if e.code in (401,403,429,503):raise Stop("HTTP "+str(e.code)+"; stopping requests")
            raise
    def load_robots(self):
        b,_,_=self.get(BASE+"/robots.txt",100_000,False)
        if b.lstrip().startswith(b"<"):raise Stop("Invalid robots response")
        p=urllib.robotparser.RobotFileParser();p.parse(b.decode("utf-8").splitlines())
        self.robots=p
        d=p.crawl_delay(UA)
        if d:self.delay=max(self.delay,d)

def discover(client,cache):
    # Retain exact sitemap URLs and resume across batches.
    q=cache.setdefault("sitemap_queue",[BASE+"/sitemap/Products/sitemap_index.xml"])
    done=set(cache.setdefault("sitemap_done",[]))
    urls=cache.setdefault("urls",{})
    roots=collections.Counter()
    for _ in range(min(4,len(q))):
        url=q[0]
        if url in done:q.pop(0);continue
        if not allowed(url) or not urlparse(url).path.startswith("/sitemap/Products/"):
            q.pop(0);continue
        b,_,_=client.get(url,25_000_000)
        if b.startswith(b"\x1f\x8b"):b=gzip.decompress(b)
        if len(b)>40_000_000:raise ValueError("Uncompressed sitemap exceeds bound")
        if b"<!DOCTYPE" in b.upper():raise ValueError("Unexpected XML doctype")
        doc=ET.fromstring(b)
        locs=[x.text.strip() for x in doc.iter() if x.tag.rsplit("}",1)[-1]=="loc" and x.text]
        if doc.tag.rsplit("}",1)[-1]=="sitemapindex":
            q.extend(v for v in locs if allowed(v) and v not in q and v not in done)
        else:
            for v in locs:
                parts=urlparse(v).path.strip("/").split("/")
                if parts and parts[0]=="katigories":parts=parts[1:]
                if parts:roots[parts[0]]+=1
                if product_url(v):urls[product_id(v)]=v
        done.add(url);q.pop(0)
        cache["sitemap_done"]=sorted(done)
    print("Sitemap product URLs",len(urls),"remaining sitemap files",len(q),"roots",dict(roots),flush=True)

def parse(html,url):
    parser=ProductHTML();parser.feed(html)
    titles=list(dict.fromkeys(t for t in parser.titles if t))
    if len(titles)!=1:raise ValueError("Ambiguous title")
    name=titles[0];text=clean(" ".join(parser.text));nt=norm(text)
    pid=product_id(url)
    if pid not in set(re.findall(r"κωδικοσ\s*:\s*(\d+)\b",nt)):raise ValueError("Missing exact product code")
    if len(set(re.findall(r"κωδικοσ\s*:\s*(\d+)\b",nt)))!=1:raise ValueError("Multiple product codes")
    w,u=package(name)
    n=nutrition(parser.tables)
    reasons=[]
    if not w or w<=0 or w>25000:reasons.append("Unknown or implausible package")
    if re.search(r"\+\s*\d|δωρο|bonus|free pack",norm(name)):reasons.append("Ambiguous bonus pack")
    if not n:reasons.append("No unambiguous nutrition declaration")
    if n and u and n["basis"]!="100"+u:reasons.append("Basis/quantity mismatch")
    if re.search(r"κονσερβ|τονοσ|σαρδελ|με κοκ|με οστ|με κελυφ|με φλουδ|αξεφλουδ|στραγγισμεν.*βαροσ|στραγγιστο βαροσ|drained weight|in shell|bone.in",nt): 
        # Only match product title for ingredients/other item mentions;
        # drained-weight statements anywhere require explicit resolution.
        if re.search(r"κονσερβ|τονοσ|σαρδελ|με κοκ|με οστ|με κελυφ|με φλουδ|αξεφλουδ|in shell|bone.in",norm(name)) or re.search(r"στραγγισμεν.*βαροσ|στραγγιστο βαροσ|drained weight",nt):
            reasons.append("Edible/drained weight unresolved")
    # Price candidates must agree with the corresponding €/kg or €/L
    # statement when present; never pick a low price from another product.
    prices={parse_number(x) for x in re.findall(r"(?<![\d.,])(\d+(?:[.,]\d{1,2})?)\s*€\s*/\s*τεμ\.?",nt)}
    units={parse_number(x) for x in re.findall(r"(?<![\d.,])(\d+(?:[.,]\d{1,2})?)\s*€\s*/\s*(?:κιλο|kg|λιτρο|lt|l)\b",nt)}
    if w and units:
        prices={p for p in prices if any(abs(p/(w/1000)-z)<=max(.025,z*.006) for z in units)}
    price=next(iter(prices)) if len(prices)==1 else None
    if not price or price<=0:reasons.append("No unambiguous package price")
    if re.search(r"το προιον (?:δεν ειναι (?:προσωρινα )?διαθεσιμο|ειναι προσωρινα μη διαθεσιμο)|προσωρινα μη διαθεσιμο|εξαντληθηκε",nt):
        reasons.append("Unavailable")
    # No automatic claim of in-stock: availability can depend on postcode.
    if re.search(r"ανα 100\s*(?:g|gr|γρ|ml)\s*(?:ετοιμου|παρασκευασμεν|prepared)",nt):reasons.append("Prepared nutrition basis")
    if re.search(r"με οστ|με κοκ|ολοκληρ.*κοτοπου|whole chicken",norm(name)):reasons.append("Bone/edible mass")
    storage=None
    if re.search(r"διατηρειται στο ψυγειο|διατηρουνται στο ψυγειο|διατηρηση στο ψυγειο|keep refrigerated",nt):storage="Keep chilled"
    return dict(id=pid,name=name,weight=w,unit=u,price=price,nutrition=n,source_url=url,checked_at=today(),storage=storage,discount=bool(re.search(r"(?:προσφορα|εκπτωση)\s*[-:]?\s*\d+\s*%",nt)),status="accepted" if not reasons else "review",reasons=reasons)

def save(cache):atomic(FILE,json.dumps(cache,ensure_ascii=False,separators=(",",":")).encode())
def run():
    cache=json.loads(FILE.read_text()) if FILE.exists() else {"urls":{},"products":{}}
    if cache.get("blocked") and os.environ.get("RETRY_BLOCKED")!="1":
        print("Collection paused after access/rate-limit response. Manual review required.",flush=True);return
    cache.pop("blocked",None)
    client=Client()
    seeds=json.loads(pathlib.Path("shopping_checks.json").read_text())
    for e in seeds:
        url=e.get("label_source","")
        if e["shop"]=="Sklavenitis" and product_url(url):cache["urls"][product_id(url)]=url
    limit=min(100,max(1,int(os.environ.get("SKL_BATCH","12"))))
    start=time.monotonic();attempted=0;errors=collections.Counter()
    try:
        client.load_robots()
        if cache.get("sitemap_queue")!=[]:
            try:discover(client,cache)
            except (ValueError,ET.ParseError,urllib.error.URLError) as ex:print("Sitemap discovery failed:",str(ex)[:200],flush=True)
        save(cache)
        records=cache["products"]
        def priority(item):
            pid,url=item
            old=records.get(pid,{})
            rank=0 if re.search(r"xiroi-karpoi|mpares-proteinis|sogia|ospria|giaoyrtia|proteinoucha|tyria-cottage|nifades-vromis",url) else 1
            return (old.get("checked_at",""),rank,pid)
        for pid,url in sorted(cache["urls"].items(),key=priority):
            if attempted>=limit or time.monotonic()-start>390:break
            old=records.get(pid,{})
            if old.get("checked_at")==today():continue
            attempted+=1
            try:
                b,final,typ=client.get(url)
                if "html" not in typ.lower():raise ValueError("Not HTML")
                if not product_url(final) or product_id(final)!=pid:raise ValueError("Redirected product")
                html=b.decode("utf-8-sig")
                row=parse(html,final)
                records[pid]=row
                print(pid,row["status"],row["name"],row["price"],row["nutrition"],row["reasons"],flush=True)
            except (ValueError,UnicodeError,urllib.error.URLError) as ex:
                errors[type(ex).__name__]+=1
                # Preserve prior successful observation on transient failures.
                print(pid,"parse/request error",str(ex)[:200],flush=True)
                if not old:records[pid]={"id":pid,"source_url":url,"checked_at":today(),"status":"error","reasons":[str(ex)[:160]]}
                if sum(errors.values())>=5:break
            save(cache)
    except Stop as e:
        cache["blocked"]={"date":today(),"reason":str(e)}
        print("COLLECTION STOPPED:",str(e),flush=True)
    except (OSError,ValueError) as e:
        print("Collection failed:",str(e)[:200],flush=True)
    cache["last_run"]=today()
    save(cache)
    print("Sklavenitis audit",json.dumps({"discovered":len(cache["urls"]),"attempted":attempted,"statuses":dict(collections.Counter(v.get("status") for v in cache["products"].values())),"blocked":cache.get("blocked"),"errors":dict(errors)},ensure_ascii=False),flush=True)
def self_test():
    from sklavenitis_pilot import self_test as test
    test()
    url=BASE+"/katigories/trofima-pantopoleioy/ospria/fakes/test-1234567/"
    html="""<h1>TEST 500g</h1><p>Κωδικός: 1234567</p><p>1,00€/τεμ.</p><p>2,00€/κιλό</p><table><tr><th></th><th>Ανά 100g</th></tr><tr><td>Ενέργεια</td><td>340kcal</td></tr><tr><td>Πρωτεΐνες</td><td>25g</td></tr></table>"""
    p=parse(html,url);assert p["status"]=="accepted" and p["price"]==1
    assert parse(html.replace("2,00€/κιλό","4,00€/κιλό"),url)["status"]=="review"
    assert parse(html.replace("Ανά 100g","Ανά 100ml"),url)["status"]=="review"
    assert not product_url(BASE+"/katigories/katharistika/test-1234567/")
    print("Collector tests passed")
if __name__=="__main__":
    self_test()
    if "--test" not in sys.argv:run()
