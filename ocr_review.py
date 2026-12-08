"""Bounded OCR review queue for openly licensed Open Food Facts nutrition photos.

No retailer crawling. Never promotes a fuzzy product match or OCR result to
verified nutrition. Source images are processed transiently and only links
and candidate numeric values are persisted.
"""
import json, os, pathlib, re, subprocess, sys, tempfile, time, urllib.request, urllib.error
from urllib.parse import urlparse
from build_data import norm, num
from pipeline import atomic, now
STATE=pathlib.Path(os.environ.get("BULK_STATE","state"))
HOSTS={"images.openfoodfacts.org","static.openfoodfacts.org"}
UA="BudgetBulkGR/1.0 (https://github.com/Throwmail/slop)"
def allowed(url):
    p=urlparse(url)
    return p.scheme=="https" and p.hostname in HOSTS and p.path.startswith("/images/products/") and not p.username and not p.password
def request(url,limit,photo=False):
    if photo and not allowed(url):raise ValueError("Unsupported image host/path")
    req=urllib.request.Request(url,headers={"User-Agent":UA})
    with urllib.request.urlopen(req,timeout=12) as res:
        if photo and not allowed(res.geturl()):raise ValueError("Unexpected image redirect")
        data=res.read(limit+1)
        if len(data)>limit:raise ValueError("Response exceeds size limit")
        return data
def find_label(text):
    """Only unambiguous single-basis labels; never guess multi-column values."""
    text=norm(text)
    bases=set(re.findall(r"(?:\b100\s*)(g|gr|γρ|ml)\b",text))
    units={"ml" if x=="ml" else "g" for x in bases}
    if len(units)!=1:return None
    if re.search(r"\b(?:per serving|ανα μεριδα|ανα δοση|% ri|%ri)\b",text):return None
    proteins=set(); kcal=set()
    for line in text.splitlines():
        if re.search(r"\b(?:πρωτεινεσ|πρωτεινη|proteins?|proteine[s]?)\b",line):
            # Reject lines containing more than one numerical quantity.
            n=re.findall(r"\d+(?:[.,]\d+)?",line)
            x=re.findall(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(?:g|gr|γρ)\b",line)
            if len(n)==1 and len(x)==1:proteins.add(num(x[0]))
        if re.search(r"\b(?:ενεργεια|energy|energie|θερμιδεσ)\b",line):
            x=re.findall(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*kcal\b",line)
            if len(x)==1:kcal.add(num(x[0]))
    if len(proteins)!=1 or len(kcal)!=1:return None
    p=next(iter(proteins));k=next(iter(kcal))
    if p is None or k is None or not 0<=p<=100 or not 0<=k<=900 or 4*p>k+10:return None
    return {"basis":"100"+next(iter(units)),"protein":p,"kcal":k}
def select_photo(product):
    selected=product.get("selected_images",{}).get("nutrition",{})
    for size in ("display","small","thumb"):
        urls=selected.get(size,{})
        for lang in ("el","en",*sorted(urls)):
            url=urls.get(lang)
            if isinstance(url,str) and allowed(url):return url
    url=product.get("image_nutrition_url")
    return url if isinstance(url,str) and allowed(url) else None
def scan(code):
    if not re.fullmatch(r"\d{8}|\d{12,14}",code):raise ValueError("Invalid barcode")
    source="https://world.openfoodfacts.org/product/"+code
    result=json.loads(request("https://world.openfoodfacts.org/api/v2/product/"+code+"?fields=code,product_name,selected_images,image_nutrition_url",2_000_000))
    p=result.get("product") or {}
    url=select_photo(p)
    out={"barcode":code,"source_url":source,"image_url":url,"checked_at":now(),"status":"No nutrition photo","image_license":"CC BY-SA","image_attribution":"Open Food Facts contributors"}
    if not url:return out
    data=request(url,10_000_000,photo=True)
    with tempfile.TemporaryDirectory() as tmp:
        path=pathlib.Path(tmp)/"label.img"
        path.write_bytes(data)
        # No shell; image size and per-image wall time are bounded.
        proc=subprocess.run(["tesseract",str(path),"stdout","-l","ell+eng","--psm","6"],capture_output=True,text=True,timeout=18,check=True)
    out["candidate"]=find_label(proc.stdout)
    out["status"]="Unreviewed OCR candidate" if out["candidate"] else "Needs manual photo reading"
    return out
def run():
    data=json.loads((STATE/"products.json").read_text())
    path=STATE/"ocr-review.json"
    old=json.loads(path.read_text()) if path.exists() else {}
    queue={}
    for r in data["rows"]:
        for c in r.get("match_candidates",[]):
            code=c["barcode"]
            queue[code]=max(queue.get(code,0),c["similarity"])
    # Unique barcode queue; do not retry permanent misses every day.
    todo=[c for c in sorted(queue,key=lambda c:(-queue[c],c)) if c not in old]
    limit=min(12,max(1,int(os.environ.get("OCR_BATCH","8"))))
    start=time.monotonic()
    for code in todo[:limit]:
        if time.monotonic()-start>210:break
        try:
            old[code]=scan(code)
        except urllib.error.HTTPError as e:
            if e.code==429:
                print("Rate limited; stopping batch",flush=True);break
            if e.code==404:
                old[code]={"barcode":code,"status":"Product unavailable","checked_at":now()}
            else:
                print("HTTP error",code,e.code,flush=True);continue
        except (OSError,ValueError,subprocess.SubprocessError) as e:
            print("Transient OCR failure",code,type(e).__name__,flush=True);continue
        print(code,old[code]["status"],flush=True)
        atomic(path,json.dumps(old,ensure_ascii=False,separators=(",",":")).encode())
        time.sleep(1.2)
    if not path.exists():atomic(path,b"{}")
    print("OCR queue",len(queue),"processed",len(old),"numeric candidates",sum(bool(v.get("candidate")) for v in old.values()),flush=True)
def self_test():
    assert find_label("Ανά 100g\nΕνέργεια 1000 kJ 240 kcal\nΠρωτεΐνες 25 g")=={"basis":"100g","protein":25,"kcal":240}
    assert find_label("per 100ml\nEnergy 60 kcal\nProtein 3,5 g")=={"basis":"100ml","protein":3.5,"kcal":60}
    assert find_label("per 100g per serving\nEnergy 300 kcal 150 kcal\nProtein 20 g 10 g") is None
    assert find_label("per 100g\nEnergy 50 kcal\nProtein 30 g") is None
    assert not allowed("https://example.com/images/products/x")
    print("OCR parser tests passed")
if __name__=="__main__":
    self_test()
    if "--test" not in sys.argv:run()
