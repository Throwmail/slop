"""One-time coverage audit of Open Prices (ODbL), without collecting retailer pages.
Read only minimal product, shop, price and proof IDs; no user identities or
receipt images are persisted. This is a candidate dataset, not verified labels.
"""
import collections,datetime as dt,gzip,json,os,pathlib,re,sys
import duckdb
from build_data import norm
from pipeline import atomic
STATE=pathlib.Path(os.environ.get("BULK_STATE","state"))
def run(path):
    con=duckdb.connect()
    cols={r[0] for r in con.execute("DESCRIBE SELECT * FROM read_parquet(?)",[path]).fetchall()}
    need={"id","type","product_code","price","price_per","currency","date","proof_id","proof_type","location_osm_address_country_code","location_osm_display_name"}
    if not need<=cols:raise ValueError("Schema missing "+str(need-cols))
    brand="location_osm_brand" if "location_osm_brand" in cols else "NULL"
    rs=con.execute(f"""SELECT id,product_code,price,price_per,date,proof_id,proof_type,location_osm_display_name,{brand}
        FROM read_parquet(?) WHERE upper(location_osm_address_country_code)='GR'
        AND currency='EUR' AND type='PRODUCT' AND product_code IS NOT NULL""",[path]).fetchall()
    with gzip.open(STATE/"off-gr.json.gz","rt",encoding="utf-8") as f:off=json.load(f)
    index={r[0]:r for r in off["rows"]}
    shops=collections.Counter(); matched=collections.Counter(); results={}
    for i,code,price,per,date,proof,proof_type,location,b in rs:
        name=norm(b or (location or "").split(",")[0])
        shop=next((s for pattern,s in [(r"\blidl\b","Lidl"),(r"σκλαβενιτησ|sklavenitis","Sklavenitis"),(r"βασιλοπουλ|vasilopoulos|vassilopoulos","AB")] if re.search(pattern,name)),None)
        if not shop:continue
        shops[shop]+=1
        if not re.fullmatch(r"\d{8}|\d{12,14}",str(code)) or sum(int(c)*(3 if j%2 else 1) for j,c in enumerate(reversed(str(code))))%10:continue
        if per not in (None,"UNIT") or proof_type not in ("PRICE_TAG","RECEIPT","SHOP_IMPORT") or not proof or not date or not price or float(price)<=0:continue
        rec=index.get(code)
        if not rec:continue
        _,p,k,w,u,n,brands=rec
        if u!="g" or not w or not n or not 0<=p<=100 or not 0<=k<=900 or 4*p>k+10:continue
        if re.search(r"τονοσ|σαρδελ|κονσερβ|με κοκ|με οστ|με κελυφ|tuna|sardine|in shell|bone.in",norm(n)):continue
        matched[shop]+=1
        key=(code,shop)
        v=dict(barcode=code,shop=shop,name=n,brands=brands,weight=w,unit=u,protein=p,kcal=k,price=float(price),price_date=str(date),price_source="https://prices.openfoodfacts.org/prices/"+str(i),proof_id=proof,label_source="https://world.openfoodfacts.org/product/"+code,confidence="Barcode-linked candidate")
        if key not in results or v["price_date"]>results[key]["price_date"]:results[key]=v
    summary={"greek_product_price_records":len(rs),"target_store_price_records":dict(shops),"eligible_matches":dict(matched),"unique_product_store_candidates":len(results),"source":"https://huggingface.co/datasets/openfoodfacts/open-prices","license":"ODbL"}
    print(json.dumps(summary),flush=True)
    atomic(STATE/"open-prices-audit.json",json.dumps({"summary":summary,"candidates":list(results.values())},ensure_ascii=False,indent=2).encode())
if __name__=="__main__":run(sys.argv[1])
