"""Build a static, auditable food-price dataset. No browser-side external requests."""
import json, re, math, unicodedata, datetime, pathlib, urllib.request, collections, sys
BASE = "https://raw.githubusercontent.com/spyrosavl/posokanei/main/"
OFF = "https://huggingface.co/datasets/openfoodfacts/product-database/resolve/main/food.parquet"
SHOPS = {"sklavenitis":"Sklavenitis", "lidl":"Lidl", "ab_vasilopoulos":"AB"}
def fetch(url):
    req=urllib.request.Request(url,headers={"User-Agent":"BudgetBulkGR/1.0 (public grocery research)"})
    with urllib.request.urlopen(req,timeout=120) as f:
        return json.load(f)
def norm(s):
    return "".join(c for c in unicodedata.normalize("NFD",str(s or "").lower()) if not unicodedata.combining(c)).replace("ς","σ")
def key(s):
    s=norm(s)
    s=re.sub(r"\b\d+(?:[.,]\d+)?\s*(?:kg|κιλ[οα]|g|gr|γρ|ml|lt|l|λιτρ[οα])\b"," ",s)
    return " ".join(re.findall(r"[^\W_]+",s))
def num(x):
    try:
        v=float(str(x).replace(",","."))
        return v if math.isfinite(v) else None
    except (ValueError,TypeError):
        return None
def weight(p):
    u=norm(p.get("unit")); q=num(p.get("unit_quantity"))
    if q and q>0:
        if u in ("kg","κιλο","kgr"): return q*1000,"g"
        if u in ("l","lt","λιτρο"): return q*1000,"ml"
        if u in ("g","gr","γρ"): return q,"g"
        if u in ("ml",): return q,"ml"
    # Unknown/each weights must not be inferred from package marketing text.
    return None,"g"
# Specific conservative fallback rules: plain, unprepared foods only. Estimates are
# intentionally withheld for mixed foods, drained cans, bone-in meat and eggs by count.
# English/Greek category and name keywords classify variants independently of estimates.
RULES=[
 ("Soy mince","Soy",r"κιμα.{0,12}σογι|σογι.{0,12}κιμα|soy(?:a)? mince|textured soy",51,350,False,False),
 ("Lentils","Legumes",r"φακ[εη]|lentil",24.5,340,False,False),
 ("Split peas","Legumes",r"\bφαβα\b|split pea",24,340,False,False),
 ("Chickpeas","Legumes",r"ρεβιθ|chickpea",20,360,False,False),
 ("White beans","Legumes",r"φασολ|white beans|butter beans|gigantes",22,335,False,False),
 ("Oats","Grains",r"βρωμ|rolled oats|oat flakes",13,370,False,False),
 ("Pasta","Grains",r"σπαγγετ|μακαρον|πενεσ|κριθαρακ|ζυμαρικ|spaghetti|pasta",12,355,False,False),
 ("Rice","Grains",r"\bρυζι\b|\brice\b",7,355,False,False),
 ("Flour","Grains",r"αλευρι|\bflour\b",10,350,False,False),
 ("Peanut butter","Nuts",r"φυστικοβουτυρ|φιστικοβουτυρ|peanut butter",25,600,True,True),
 ("Peanuts","Nuts",r"αραπικ|πινατσ|peanuts",26,590,True,True),
 ("Almonds","Nuts",r"αμυγδαλ|almonds",21,580,True,True),
 ("Sunflower seeds","Nuts",r"ηλιοσπορ|sunflower seeds",21,580,True,True),
 ("Pumpkin seeds","Nuts",r"κολοκυθοσπορ|pumpkin seeds",30,560,True,True),
 ("Tahini","Nuts",r"ταχιν|tahini",17,595,True,True),
 ("Roasted chickpeas","Snacks",r"στραγαλ|roasted chickpeas",20,370,True,True),
 ("Greek yogurt","Dairy",r"γιαουρτ.{0,20}στραγγ|στραγγ.{0,20}γιαουρτ|greek yogurt",None,None,True,False),
 ("Yogurt","Dairy",r"γιαουρτ|yogurt|yoghurt",None,None,True,False),
 ("Milk powder","Dairy",r"γαλα.{0,20}σκον|powdered milk",None,None,False,False),
 ("Milk","Dairy",r"\bγαλα\b|\bmilk\b",None,None,True,False),
 ("Cottage cheese","Dairy",r"cottage|κοτατζ",None,None,True,False),
 ("Cheese","Dairy",r"τυρι|φετα|γκουντα|gouda|cheese",None,None,True,False),
 ("Chicken mince","Meat",r"κιμα.{0,20}κοτοπου|κοτοπου.{0,20}κιμα|chicken mince",19,165,False,False),
 ("Pork mince","Meat",r"κιμα.{0,20}χοιριν|χοιριν.{0,20}κιμα|pork mince",18,250,False,False),
 ("Beef mince","Meat",r"κιμα.{0,20}μοσχαρ|μοσχαρ.{0,20}κιμα|beef mince",20,220,False,False),
 ("Chicken breast","Meat",r"στηθο.{0,20}κοτοπου|κοτοπου.{0,20}στηθο|chicken breast",23,120,False,False),
 ("Chicken thigh","Meat",r"μπουτ.{0,20}κοτοπου|κοτοπου.{0,20}μπουτ|chicken thigh",None,None,False,False),
 ("Offal","Meat",r"συκωτ|εντοσθ|liver",None,None,False,False),
 ("Eggs","Eggs",r"\bαυγ[αο]|\bαβγ[αο]|\beggs?\b",None,None,False,False),
 ("Tuna","Fish",r"\bτονο[συ]?\b|\btuna\b",None,None,False,False),
 ("Sardines","Fish",r"σαρδελ|sardine",None,None,False,False),
 ("Bread","Grains",r"ψωμι|αρτοσ|bread|τοστ",None,None,True,True),
 ("Protein bars","Snacks",r"μπαρ.{0,20}πρωτε|protein bar",None,None,True,True),
 ("Cereal bars","Snacks",r"μπαρ.{0,20}δημητρ|cereal bar",None,None,True,True),
 ("Crackers","Snacks",r"κρακερ|cracker",None,None,True,True),
 ("Dried fruit","Snacks",r"σταφιδ|αποξηραμεν.{0,15}φρουτ|raisins|dried fruit",None,None,True,True),
 ("Oil","Fats",r"ελαιολαδ|ηλιελαι|olive oil|sunflower oil",None,None,False,False),
 ("Tofu","Soy",r"τοφου|\btofu\b",None,None,False,False),
]
NONFOOD=r"εντομοκτον|απορρυπαν|καθαριστικ|σαμπου|οδοντ|αφρολουτρ|καλλυντικ|σαπουν|χαρτικ|πανεσ|ζωοτροφ|pet food|shampoo|detergent|insecticid|toothpaste|cleaning|cosmetic|deodorant|personal care|laundry|diaper"
MIXED=r"ετοιμ|βραστ|μαγειρεμ|κονσερβ|σαλατ|σουπ|μπισκοτ|μπαρ|σοκολατ|γεμιστ|γαριδακ|αρωμα|χυμ|σνακ|ροφημ|soup|canned|cooked|salad|chocolate|drink|biscuit|bar\b|sauce|spread|flavour|flavor"
def classify(p):
    n=norm(p.get("name")); c=norm(str(p.get("category") or "")+" "+str(p.get("subcategory") or ""))
    if re.search(NONFOOD,c): return None
    # More specific snack type takes precedence over ingredient name.
    rules=sorted(RULES,key=lambda r:0 if r[0] in ("Roasted chickpeas","Protein bars","Cereal bars") else 1)
    for typ,cat,pattern,protein,kcal,snack,shelf in rules:
        if re.search(pattern,n):
            if re.search(MIXED,n) and typ not in ("Protein bars","Cereal bars","Roasted chickpeas"):
                protein=kcal=None
            if typ in ("Chicken breast","Chicken mince","Pork mince","Beef mince") and re.search(r"οστ|κοκκαλ|κοκαλ|πανε|μαρινα|bone|breaded",n):
                protein=kcal=None
            return typ,cat,protein,kcal,snack,shelf
    return str(p.get("category") or "Unclassified"),"Other / unclassified",None,None,False,False
def barcode(p):
    for k in ("barcode","ean","gtin","code","barcodes"):
        v=p.get(k)
        for x in (v if isinstance(v,list) else [v]):
            if x is not None and re.fullmatch(r"\d{8}|\d{12,14}",str(x)): return str(x)
    return None
def nutrition_index(codes):
    import duckdb
    db=duckdb.connect()
    db.execute("SET threads=2")
    db.execute("SET memory_limit='4GB'")
    db.execute("INSTALL httpfs; LOAD httpfs")
    # Pin a single immutable Hub revision for all range reads.
    revision=fetch("https://huggingface.co/api/datasets/openfoodfacts/product-database")["sha"]
    if not re.fullmatch(r"[a-f0-9]{40}",revision):
        raise ValueError("Invalid nutrition dataset revision")
    off_url=OFF.replace("/resolve/main/","/resolve/"+revision+"/")
    print("Nutrition dataset revision:",revision,flush=True)
    db.execute("SET http_timeout=60")
    # Read projected columns only; use Greece-tagged products for conservative name
    # matches, plus any exact source barcodes regardless of country.
    sql="""SELECT code, product_name, brands, product_quantity, product_quantity_unit, nutriments
      FROM read_parquet(?) WHERE coalesce(obsolete,false)=false
      AND (list_contains(countries_tags,'en:greece') OR code IN (SELECT unnest(?::VARCHAR[])))"""
    result=db.execute(sql,[off_url,list(codes)])
    bycode={}; byname=collections.defaultdict(list)
    while True:
        batch=result.fetchmany(1000)
        if not batch: break
        for code,names,brands,q,u,nutrients in batch:
            nutrients={v["name"]:num(v.get("100g")) for v in (nutrients or []) if v and v.get("name")}
            protein=nutrients.get("proteins"); kcal=nutrients.get("energy-kcal")
            if protein is None and kcal is None: continue
            if protein is not None and not 0<=protein<=100: continue
            if kcal is not None and not 0<=kcal<=900: continue
            w=num(q)
            unit=norm(u)
            if w and unit in ("kg","l"): w*=1000; unit="g" if unit=="kg" else "ml"
            record=(str(code),protein,kcal,w,unit)
            bycode[str(code)]=record
            for name in names or []:
                if not name or not name.get("text"): continue
                nk=key(name["text"])
                if len(nk)<5: continue
                for brand in str(brands or "").split(","):
                    bk=key(brand)
                    if len(bk)<2: continue
                    full=nk if nk.startswith(bk+" ") else bk+" "+nk
                    byname[full].append(record)
    return bycode,byname
def image_candidates(p):
    candidates = [p.get("image_url")]
    for item in p.get("images") or []:
        if isinstance(item,str):
            candidates.append(item)
        elif isinstance(item,dict):
            candidates.extend(item.get(k) for k in ("url","image_url","src"))
    return list(dict.fromkeys(x for x in candidates if isinstance(x,str) and x.startswith("https://")))[:12]

def reviewed_label(p, labels, unit):
    # Only manually reviewed exact product variants; do not promote OCR guesses.
    label = labels.get(str(p.get("id")))
    if not isinstance(label,dict) or label.get("reviewed") is not True:
        return None
    if key(label.get("product_name")) != key(p.get("name")):
        return None
    if label.get("basis") != ("100ml" if unit=="ml" else "100g"):
        return None
    if not isinstance(label.get("source_url"),str) or not label["source_url"].startswith("https://"):
        return None
    protein,kcal=num(label.get("protein")),num(label.get("kcal"))
    if protein is None or kcal is None or not 0<=protein<=100 or not 0<=kcal<=900:
        return None
    return protein,kcal,label["source_url"]

def make_rows(snap, bycode, byname, labels=None, proposed=None):
    proposed=proposed or {}
    labels=labels or {}
    rows=[]; store_ids=set(); food_ids=set(); rejected=0
    categories=snap.get("categories",{}).get("categories",[])
    byid={c.get("category_id"):c for c in categories}
    roots={c.get("category_id") for c in categories if c.get("depth")==0 and norm(c.get("category_name")) in ("τροφιμα","ποτα")}
    def is_food(p):
        if not roots:
            return True # synthetic unit tests; real snapshots must have roots
        for cid in p.get("category_ids") or []:
            visited=set()
            while cid and cid not in visited:
                if cid in roots: return True
                visited.add(cid)
                cid=byid.get(cid,{}).get("parent_id")
        return False
    for p in snap["products"]:
        pid=str(p.get("id")); options=[r for r in p.get("retailer_prices",[]) if r.get("retailer") in SHOPS and r.get("country","GR")=="GR" and (num(r.get("price")) or 0)>0]
        if not options: continue
        store_ids.add(pid)
        if not is_food(p): continue
        cls=classify(p)
        if not cls: continue
        food_ids.add(pid)
        typ,cat,protein,kcal,snack,shelf=cls
        w,u=weight(p)
        code=barcode(p); record=bycode.get(code); confidence="Barcode" if record else "Unknown"
        if not record and w and u=="g":
            candidates={v[0]:v for v in byname.get(key(p.get("name")),[]) if v[3] and abs(v[3]-w)<1 and v[4]==u}
            if len(candidates)==1: record=next(iter(candidates.values()));confidence="Exact name"
        if not record and pid in proposed and u=="g":
            record=proposed[pid];confidence="Brand + tokens"
        if record and u=="ml":
            record=None;confidence="Unknown"
        if record:
            code,protein,kcal,_,_=record
        elif protein is not None or kcal is not None:
            confidence="Estimate"
        else:
            confidence="Unknown"
        label=reviewed_label(p,labels,u)
        evidence=None
        if label:
            protein,kcal,evidence=label
            confidence="Reviewed label"
        images=image_candidates(p)
        # Cans with liquid, bone-in meat, shell-on nuts, and count-only packs need
        # edible/drained weights. Do not rank using a gross weight.
        risk=re.search(r"κονσερβ|\bτονο[συ]?\b|σαρδελ|\btuna\b|με κοκ|με οστ|με κελυφ|με φλουδ|in shell|bone.in",norm(p.get("name"))) or cat=="Eggs"
        for r in options:
            price=num(r["price"]); rp=num(r.get("price_normalized")); usable=w
            note="Generic nutrition" if confidence=="Estimate" else ""
            if risk: usable=None;note="Edible / drained weight not established"
            if usable and rp and abs(price/(usable/1000)-rp)>max(0.1,rp*.25):
                usable=None;note="Package and unit price disagree"
            if not usable and not note: note="Weight unknown"
            total=protein*usable/100 if protein is not None and usable else None
            energy=kcal*usable/100 if kcal is not None and usable else None
            rows.append(dict(id=pid,name=p.get("name",""),type=typ if cat!="Other / unclassified" else pid,category=cat,shop=SHOPS[r["retailer"]],price=price,weight=w,unit=u,protein=protein,kcal=kcal,protein_eur=round(total/price,3) if total is not None else None,kcal_eur=round(energy/price,3) if energy is not None else None,cost30=round(30*price/total,3) if total else None,confidence=confidence,barcode=code,note=note,snack=snack,shelf=shelf,discount=bool(r.get("is_discount")),price_date=r.get("last_updated"),images=images,label_source=evidence,needs_label=confidence in ("Estimate","Unknown") or protein is None or kcal is None))
    ranked={r["id"] for r in rows if r["protein_eur"] is not None or r["kcal_eur"] is not None}
    matched={r["id"] for r in rows if r["confidence"] in ("Barcode","Exact name","Brand + tokens","Reviewed label")}
    estimated={r["id"] for r in rows if r["confidence"]=="Estimate"}
    return rows,dict(source_total=len(snap["products"]),store_products=len(store_ids),food_candidates=len(food_ids),ranked_products=len(ranked),matched_products=len(matched),estimated_products=len(estimated),unranked_products=len(food_ids-ranked),reviewed_label_products=len({r["id"] for r in rows if r["confidence"]=="Reviewed label"}),photo_review_candidates=len({r["id"] for r in rows if r["needs_label"] and r["images"]}))
def self_test():
    assert weight({"unit":"kg","unit_quantity":.5})==(500,"g")
    p={"id":"x","name":"Φακές ψιλές 500g","category":"Όσπρια","unit":"kg","unit_quantity":.5,"retailer_prices":[{"retailer":"lidl","country":"GR","price":1,"price_normalized":2}]}
    rows,stats=make_rows({"products":[p]}, {}, {})
    assert rows[0]["protein_eur"]==122.5 and stats["ranked_products"]==1
    assert classify({"category":"Σαμπουάν","name":"test"}) is None
    assert key("ΜΑΡΑΤΑ  Φακές 500g")=="μαρατα φακεσ"
    p["image_url"]="https://example.org/pack.jpg"
    label={"x":{"reviewed":True,"product_name":p["name"],"basis":"100g","protein":26,"kcal":340,"source_url":"https://example.org/label.jpg"}}
    rows,_=make_rows({"products":[p]}, {}, {},label)
    assert rows[0]["confidence"]=="Reviewed label" and rows[0]["protein_eur"]==130
    assert rows[0]["images"]==[p["image_url"]] and not rows[0]["needs_label"]
    label["x"]["basis"]="100ml"
    assert make_rows({"products":[p]}, {}, {},label)[0][0]["confidence"]=="Estimate"
    print("Self-tests passed")
def main():
    self_test()
    ptr=fetch(BASE+"data/latest.json")
    path=ptr["path"]
    if not re.fullmatch(r"data/\d{4}/posokanei-\d{4}-\d{2}-\d{2}\.json",path): raise ValueError("Unexpected archive path")
    snap=fetch(BASE+path)
    if not snap.get("products"): raise ValueError("Empty price snapshot")
    codes={c for p in snap["products"] if (c:=barcode(p))}
    print("Price snapshot",snap["date"],len(snap["products"]),"source barcodes",len(codes),flush=True)
    bycode,byname={},{}
    off_status="Not loaded"
    try:
        bycode,byname=nutrition_index(codes);off_status="Loaded"
    except Exception as e:
        print("Nutrition database failed; publishing labeled estimates only:",str(e),flush=True)
        off_status="Unavailable: "+type(e).__name__
    labels=json.loads(pathlib.Path("reviewed_labels.json").read_text(encoding="utf-8"))
    rows,stats=make_rows(snap,bycode,byname,labels)
    if not rows: raise ValueError("No matching store prices; refusing empty deployment")
    stats["nutrition_database_status"]=off_status
    print(json.dumps(stats),flush=True)
    output={"date":snap["date"],"generated":datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),"stats":stats,"rows":rows}
    pathlib.Path("site/products.json").write_text(json.dumps(output,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
if __name__=="__main__":
    if "--test" in sys.argv: self_test()
    else: main()
