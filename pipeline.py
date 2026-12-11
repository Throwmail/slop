"""Persistent Budget Bulk GR data builder. Standard library only for daily updates."""
import collections
import csv
import datetime as dt
import gzip
import json
import os
import pathlib
import re
import sqlite3
import sys
import tempfile
from build_data import BASE, fetch, key, norm, num, make_rows, self_test, barcode, weight

STATE=pathlib.Path(os.environ.get("BULK_STATE","state"))
INDEX=STATE/"off-gr.json.gz"
DB=STATE/"master.sqlite3"
PUBLIC=STATE/"products.json"
def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
def atomic(path, content):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(content); temp=f.name
    os.replace(temp,path)
def snapshot():
    ptr=fetch(BASE+"data/latest.json")
    path=ptr["path"]
    if not re.fullmatch(r"data/\d{4}/posokanei-\d{4}-\d{2}-\d{2}\.json",path):
        raise ValueError("Invalid archive path")
    snap=fetch(BASE+path)
    categories=snap.get("categories",{}).get("categories",[])
    if not snap.get("products") or len(snap["products"])!=snap.get("collected"):
        raise ValueError("Incomplete price archive")
    if snap.get("collected")!=snap.get("total"):
        raise ValueError("Archive reports incomplete catalogue")
    if not any(c.get("depth")==0 and norm(c.get("category_name"))=="τροφιμα" for c in categories):
        raise ValueError("Food taxonomy missing")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",snap.get("date","")):
        raise ValueError("Invalid snapshot date")
    print("Archive snapshot",snap["date"],len(snap["products"]),flush=True)
    return snap
def package(q,u,quantity):
    n=num(q); u=norm(u)
    if n and n>0 and u in ("g","ml","kg","l"):
        return (n*1000,"g" if u=="kg" else "ml") if u in ("kg","l") else (n,u)
    # Exact simple quantity only; avoid ambiguous multipacks.
    m=re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(g|gr|γρ|kg|ml|l|lt)\s*",norm(quantity))
    if m:
        n=num(m[1]); u=m[2]
        return (n*1000,"g" if u=="kg" else "ml") if u in ("kg","l","lt") else (n,"ml" if u=="ml" else "g")
    return None,None
def import_off(path):
    """Scan a completed local bulk export; never query the remote parquet in place."""
    csv.field_size_limit(16*1024*1024)
    rows=[]; scanned=0
    with gzip.open(path,"rt",encoding="utf-8",newline="") as f:
        reader=csv.DictReader(f,delimiter="\t")
        required={"code","product_name","brands","countries_tags","proteins_100g","energy-kcal_100g","quantity"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("OFF export missing expected fields: "+str(required-set(reader.fieldnames or [])))
        for r in reader:
            scanned+=1
            if scanned%250000==0: print("OFF records scanned",scanned,"kept",len(rows),flush=True)
            code=r.get("code",""); name=r.get("product_name",""); brands=r.get("brands","")
            if "en:greece" not in r.get("countries_tags","").split(",") and not code.startswith(("520","521")) and not re.search(r"[\u0370-\u03ff]",name):
                continue
            if not re.fullmatch(r"\d{8}|\d{12,14}",code): continue
            p=num(r.get("proteins_100g")); k=num(r.get("energy-kcal_100g"))
            if p is None or k is None or not 0<=p<=100 or not 0<=k<=900: continue
            w,u=package(r.get("product_quantity"),r.get("product_quantity_unit"),r.get("quantity"))
            rows.append([code,p,k,w,u,name,brands])
    if scanned<100000 or len(rows)<100:
        raise ValueError("Implausibly small nutrition export; retaining previous index")
    data={"imported_at":now(),"scanned":scanned,"rows":rows,"source":"https://world.openfoodfacts.org/data","license":"ODbL-1.0"}
    atomic(INDEX,gzip.compress(json.dumps(data,ensure_ascii=False,separators=(",",":")).encode(),mtime=0))
    print("OFF index complete",scanned,len(rows),flush=True)
def load_index():
    bycode={};byname=collections.defaultdict(list)
    if not INDEX.exists():
        return bycode,byname,{"status":"Not imported","records":0}
    with gzip.open(INDEX,"rt",encoding="utf-8") as f: data=json.load(f)
    for code,p,k,w,u,name,brands in data["rows"]:
        rec=(code,p,k,w,u);bycode[code]=rec
        nk=key(name)
        for brand in str(brands).split(","):
            bk=key(brand)
            if len(nk)<5 or len(bk)<2:continue
            full=nk if nk.startswith(bk+" ") else bk+" "+nk
            byname[full].append(rec)
    return bycode,byname,{"status":"Loaded","records":len(bycode),"imported_at":data["imported_at"]}
SCHEMA="""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS products(id TEXT PRIMARY KEY, name TEXT NOT NULL, raw_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS offers(product_id TEXT NOT NULL REFERENCES products(id),shop TEXT NOT NULL,price REAL NOT NULL,price_date TEXT,details TEXT NOT NULL,PRIMARY KEY(product_id,shop));
CREATE TABLE IF NOT EXISTS price_history(product_id TEXT NOT NULL,shop TEXT NOT NULL,price REAL NOT NULL,observed_date TEXT NOT NULL,discount INTEGER NOT NULL,PRIMARY KEY(product_id,shop,observed_date));
CREATE TABLE IF NOT EXISTS nutrition(product_id TEXT PRIMARY KEY REFERENCES products(id),protein REAL,kcal REAL,confidence TEXT NOT NULL,evidence_url TEXT,barcode TEXT,details TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
"""
def build(snap=None):
    self_test()
    STATE.mkdir(parents=True,exist_ok=True)
    if snap is None: snap=snapshot()
    bycode,byname,off=load_index()
    labels=json.loads(pathlib.Path("reviewed_labels.json").read_text(encoding="utf-8"))
    from matching import build_lookup,candidates_for
    candidates={}
    proposed={}
    if INDEX.exists():
        with gzip.open(INDEX,"rt",encoding="utf-8") as f: entries=json.load(f)["rows"]
        lookup=build_lookup(entries)
        for p in snap["products"]:
            pid=str(p.get("id"));w,u=weight(p)
            if not w or not p.get("brand"):continue
            rec,review=candidates_for(p,lookup)
            if rec:
                # The existing row builder still requires a unique weight/unit match.
                proposed[pid]=rec
            if review:candidates[pid]=review
    rows,stats=make_rows(snap,bycode,byname,labels,proposed)
    # A stable, compact reference file is populated once by the data workflow.
    # Generic estimates are never counted as product-specific matches.
    reference_path=STATE/"usda-reference.json"
    if reference_path.exists():
        from reference_foods import apply as apply_reference
        reference=json.loads(reference_path.read_text(encoding="utf-8"))
        apply_reference(rows,{str(p["id"]):p for p in snap["products"]},
                        {c["category_id"]:c for c in snap["categories"]["categories"]},reference)
    else:
        print("USDA reference file not available; retaining existing fallback estimates",flush=True)
    from ranking_validation import apply as validate_rankings
    stats["ranking_exclusions"]=validate_rankings(rows,{str(p["id"]):p for p in snap["products"]},
                        {c["category_id"]:c for c in snap["categories"]["categories"]})
    raw={str(p["id"]):p for p in snap["products"]}
    from shopping_checks import merge as merge_checks
    # A user-provided catalogue export is parsed offline; only successful
    # evidence validation produces an eligible product declaration.
    from snapshot_import import process as validate_capture
    from retailer_merge import classify_url
    captured=[]; capture_review=0
    for path in sorted(pathlib.Path("browser-captures").glob("*.json")):
        result=validate_capture(json.loads(path.read_text(encoding="utf-8")))
        capture_review+=len(result["review"])
        for entry in result["accepted"]:
            typ,cat=classify_url({"source_url":entry["label_source"],"name":entry["name"]})
            entry.update(type=typ,category=cat)
            captured.append(entry)
    # Resolve duplicates across separate capture batches, before publication.
    unique_captures={}; conflicts=set()
    for e in sorted(captured,key=lambda x:(x["checked_at"],x["id"])):
        old=unique_captures.get(e["id"])
        if old and old["checked_at"]==e["checked_at"] and any(old[k]!=e[k] for k in ("name","weight","unit","price","protein","kcal")):
            conflicts.add((e["id"],e["checked_at"]))
        unique_captures[e["id"]]=e
    captured=[e for e in unique_captures.values() if (e["id"],e["checked_at"]) not in conflicts]
    stats["browser_capture_validated"]=len(captured)
    stats["browser_capture_review"]=capture_review+len(conflicts)
    # Historical captures remain separately dated; only validated observations
    # from the matching public archive response are eligible.
    archived=[]
    ap=STATE/"archive-observations.json"
    if ap.exists():
        report=json.loads(ap.read_text())
        candidates={}
        conflicts=set()
        for e in report.get("accepted",[]):
            if e.get("evidence_kind")!="archive_snapshot" or not e.get("archive_evidence"):continue
            key=e["id"]
            old=candidates.get(key)
            if old and old["checked_at"]==e["checked_at"] and any(old[k]!=e[k] for k in ("name","weight","unit","price","protein","kcal")):
                conflicts.add((key,e["checked_at"]))
            if not old or e["checked_at"]>=old["checked_at"]:candidates[key]=e
        for e in candidates.values():
            if (e["id"],e["checked_at"]) in conflicts:continue
            typ,cat=classify_url({"source_url":e["label_source"],"name":e["name"]})
            e.update(type=typ,category=cat)
            archived.append(e)
        stats["archive_review"]=len(report.get("review",[]))
        stats["archive_network_errors"]=len(report.get("network_errors",[]))
    stats["archive_validated"]=len(archived)
    added,checked=merge_checks(rows,raw,archived+captured)
    stats["archive_ranked_products"]=len({r["id"] for r in rows if r.get("archive_evidence")})
    from nutrition_registry import apply as apply_registry
    stats.update(apply_registry(rows,raw))
    from retailer_merge import merge_retailer
    retail=merge_retailer(rows,raw,STATE)
    stats.update(retail)
    stats["individual_price_checks"]=checked
    stats["food_candidates"]+=added+retail["retailer_added"]
    stats["matched_products"]=len({r["id"] for r in rows if r["confidence"] in ("Barcode","Exact name","Brand + tokens","Reviewed label","Barcode-linked label","Retailer declaration")})
    stats["reviewed_label_products"]=len({r["id"] for r in rows if r["confidence"]=="Reviewed label"})
    stats["barcode_linked_products"]=len({r["id"] for r in rows if r["confidence"]=="Barcode-linked label"})
    for r in rows:
        if r["type"]==r["id"]:r["type"]=r["name"]
    stats["direct_retailer_products"]=len({r["id"] for r in rows if r["confidence"]=="Retailer declaration"})
    stats["non_estimated_ranked"]=len({r["id"] for r in rows if r["confidence"] in ("Reviewed label","Barcode-linked label","Retailer declaration") and (r["protein_eur"] is not None or r["kcal_eur"] is not None)})
    stats["work_snack_products"]=len({r["id"] for r in rows if r["snack"]})
    stats["reference_groups"]=len(reference) if reference_path.exists() else 0
    ranked={r["id"] for r in rows if r["protein_eur"] is not None or r["kcal_eur"] is not None}
    stats["ranked_products"]=len(ranked)
    stats["unranked_products"]=stats["food_candidates"]-len(ranked)
    stats["estimated_products"]=len({r["id"] for r in rows if r["confidence"] in ("Estimate","USDA estimate")})
    stats["usda_estimated_products"]=len({r["id"] for r in rows if r["confidence"]=="USDA estimate" and r["id"] in ranked})
    for r in rows:
        if r["confidence"] in ("Estimate","USDA estimate","Unknown") and r["id"] in candidates:
            r["match_candidates"]=candidates[r["id"]]
    stats["candidate_review_products"]=len({r["id"] for r in rows if r.get("match_candidates")})
    stats["ranked_matched_products"]=len({r["id"] for r in rows if r["confidence"] in ("Barcode","Exact name","Brand + tokens","Reviewed label","Barcode-linked label","Retailer declaration") and (r["protein_eur"] is not None or r["kcal_eur"] is not None)})
    # retain only the cheapest source quote for each product/store; never conflate shops
    unique={}
    for r in rows:
        k=(r["id"],r["shop"])
        if k not in unique or r["price"]<unique[k]["price"]:unique[k]=r
    rows=list(unique.values())
    if not rows or not stats["ranked_products"]:raise ValueError("No rankable rows; refusing to publish")
    if PUBLIC.exists():
        prev=json.loads(PUBLIC.read_text())
        if prev["date"]>snap["date"]:raise ValueError("Price source is older than stored snapshot")
        if len(rows)<len(prev["rows"])*.5:raise ValueError("Unexpected coverage loss; refusing to publish")
        if off["status"]!="Loaded" and prev["stats"].get("matched_products",0)>0:
            raise ValueError("Missing nutrition index; preserving previous data")
    stats["nutrition_database_status"]=off["status"]
    stats["nutrition_index_records"]=off["records"]
    stats["nutrition_index_imported_at"]=off.get("imported_at")
    # Keep persistent historical price observations, and normalized current nutrition/offer tables.
    con=sqlite3.connect(DB)
    con.executescript(SCHEMA)
    with con:
        con.execute("DELETE FROM offers")
        for r in rows:
            pid=r["id"]
            con.execute("INSERT INTO products VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,raw_json=excluded.raw_json",(pid,r["name"],json.dumps(raw[pid],ensure_ascii=False)))
            con.execute("INSERT INTO offers VALUES(?,?,?,?,?)",(pid,r["shop"],r["price"],r.get("price_date"),json.dumps(r,ensure_ascii=False)))
            d=(r.get("price_date") or "")[:10]
            if d:con.execute("INSERT INTO price_history VALUES(?,?,?,?,?) ON CONFLICT(product_id,shop,observed_date) DO UPDATE SET price=excluded.price,discount=excluded.discount",(pid,r["shop"],r["price"],d,int(r["discount"])))
            con.execute("INSERT INTO nutrition VALUES(?,?,?,?,?,?,?) ON CONFLICT(product_id) DO UPDATE SET protein=excluded.protein,kcal=excluded.kcal,confidence=excluded.confidence,evidence_url=excluded.evidence_url,barcode=excluded.barcode,details=excluded.details",(pid,r["protein"],r["kcal"],r["confidence"],r.get("label_source"),r.get("barcode"),json.dumps({"needs_label":r.get("needs_label"),"images":r.get("images")},ensure_ascii=False)))
        con.execute("INSERT INTO metadata VALUES('price_date',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(snap["date"],))
    if con.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("SQLite integrity check failed")
    con.close()
    out={"date":snap["date"],"generated":now(),"stats":stats,"rows":rows}
    atomic(PUBLIC,json.dumps(out,ensure_ascii=False,separators=(",",":")).encode())
    print(json.dumps(stats),flush=True)
    # Audit the real shopping results, rather than only counting products.
    def top(metric,snack=False,confirmed=False):
        seen=set(); result=[]
        for r in sorted(rows,key=lambda x:-(x.get(metric) or 0)):
            if (confirmed and r["confidence"] not in ("Reviewed label","Barcode-linked label","Retailer declaration")) or (snack and not r["snack"]) or (r.get(metric) or 0)<=0 or r["type"] in seen:continue
            seen.add(r["type"])
            result.append({k:r.get(k) for k in ("name","type","shop","price","weight","protein","kcal","protein_eur","kcal_eur","confidence","price_date","snack_portion","snack_protein","snack_kcal","snack_cost","snack_storage")})
            if len(result)>=15:break
        return result
    for r in rows:
        for field in ("protein_eur","kcal_eur"):
            v=r.get(field)
            if v is not None and (not isinstance(v,(int,float)) or not 0<=v<=100000):
                raise ValueError("Invalid nutrition ratio: "+str(r["id"]))
    audit={"date":snap["date"],"generated":out["generated"],"stats":stats,
           "protein":top("protein_eur"),"snacks":top("protein_eur",True),
           "calories":top("kcal_eur"),"confirmed_protein":top("protein_eur",confirmed=True),"confirmed_snacks":top("protein_eur",True,True),"confirmed_calories":top("kcal_eur",confirmed=True),
           "by_store":{shop:{"discovered":len({r["id"] for r in rows if r["shop"]==shop}),
                              "protein_ranked":len({r["id"] for r in rows if r["shop"]==shop and (r["protein_eur"] or 0)>0}),
                              "nutrition_matches":len({r["id"] for r in rows if r["shop"]==shop and r["confidence"] in ("Barcode","Exact name","Brand + tokens","Reviewed label","Barcode-linked label","Retailer declaration")}),
                              "retailer_reviewed_labels":len({r["id"] for r in rows if r["shop"]==shop and r["confidence"]=="Reviewed label"}),
                              "barcode_linked_labels":len({r["id"] for r in rows if r["shop"]==shop and r["confidence"]=="Barcode-linked label"}),
                              "work_snacks":len({r["id"] for r in rows if r["shop"]==shop and r["snack"]})}
                       for shop in ("Sklavenitis","Lidl","AB")}}
    # Compact queue for independent evidence review; never automatically
    # elevate name-matched nutrition to reviewed declaration.
    review=[]
    for r in sorted(rows,key=lambda x:-(x.get("protein_eur") or 0)):
        if r["confidence"] not in ("Barcode","Exact name","Brand + tokens"):continue
        review.append({k:r.get(k) for k in ("id","name","type","shop","price","price_date","weight","unit","protein","kcal","protein_eur","barcode","confidence")})
    audit["identity_review_queue"]=review
    atomic(STATE/"quality-audit.json",json.dumps(audit,ensure_ascii=False,indent=2).encode())
    print("Top protein groups:",json.dumps(audit["protein"],ensure_ascii=False),flush=True)
if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="import-usda":
        from reference_foods import make_reference
        STATE.mkdir(parents=True,exist_ok=True)
        make_reference(sys.argv[2],STATE/"usda-reference.json")
    elif len(sys.argv)>1 and sys.argv[1]=="import-off":import_off(sys.argv[2])
    elif len(sys.argv)>1 and sys.argv[1]=="test":
        self_test()
        from matching import self_test as match_test
        match_test()
        from ranking_validation import self_test as rank_test
        rank_test()
        from retailer_merge import self_test as retail_test
        retail_test()
        from snapshot_import import self_test as snapshot_test
        snapshot_test()
        assert package(None,None,"500 g")== (500,"g")
        assert package(None,None,"2 x 500 g")== (None,None)
        assert package("0.5","l","")== (500,"ml")
        print("Pipeline unit checks passed")
    else:build()
