"""Merge strictly validated direct retailer observations into current offers.

No network calls. Direct automated declarations are distinct from manual
checks. Retailer IDs scope observations; archive identities require an exact
normalized name and matching package. Unknown or rejected pages never fill
nutrition with guesses.
"""
import json,pathlib,re,datetime
from urllib.parse import urlparse
from build_data import norm,weight
from shopping_checks import identity
from ranking_validation import work_snack
from sklavenitis_collect import product_url,product_id

CONFIDENCE="Retailer declaration"
# URL category paths, not ingredient mentions in product names, determine groups.
GROUPS=[
 ("Soy mince","Soy",r"/sogia/",r"κιμα|κιμασ|textured|mince"),
 ("Lentils","Legumes",r"/fakes/",None),
 ("Dry beans","Legumes",r"/fasolia/",None),
 ("Split peas","Legumes",r"/revithia-fava-alla-ospria/",r"\bφαβα\b"),
 ("Chickpeas","Legumes",r"/revithia-fava-alla-ospria/",r"ρεβιθ"),
 ("Pasta","Grains",r"/zymarika/",None),
 ("Rice","Grains",r"/ryzia-ylika-gia-sushi/",r"ρυζι|rice"),
 ("Wheat flour","Grains",r"/aleyria-simigdalia/",r"αλευρι"),
 ("Semolina","Grains",r"/aleyria-simigdalia/",r"σιμιγδαλ"),
 ("Oats","Grains",r"/nifades-vromis-muesli/",r"νιφαδεσ βρωμ|rolled oats"),
 ("Muesli","Grains",r"/nifades-vromis-muesli/",r"μουσλι|muesli"),
 ("Tahini","Nuts",r"/tachini/",None),
 ("Peanut butter","Nuts",r"/fistikovoytyra-alla-aleimmata-ksiron-karpon/",r"φιστικοβουτυρ|φυστικοβουτυρ|peanut butter"),
 ("Peanuts","Nuts",r"/fistikia/",r"αραπικ|πινατσ|peanut"),
 ("Pistachios","Nuts",r"/fistikia/",r"αιγινησ|pistachio"),
 ("Almonds","Nuts",r"/amygdala-karydia/",r"αμυγδαλ"),
 ("Walnuts","Nuts",r"/amygdala-karydia/",r"καρυδ"),
 ("Pumpkin seeds","Nuts",r"/pasatempos-iliosporos/",r"κολοκυθοσπορ|πασατεμπ"),
 ("Sunflower seeds","Nuts",r"/pasatempos-iliosporos/",r"ηλιοσπορ"),
 ("Roasted chickpeas","Snacks",r"/foyntoykia-stragalia/",r"στραγαλ"),
 ("Hazelnuts","Nuts",r"/foyntoykia-stragalia/",r"φουντουκ"),
 ("Cashews","Nuts",r"/xiroi-karpoi-apoxiramena-froyta/",r"κασιουσ|κασιου|cashew"),
 ("Mixed nuts","Nuts",r"/xiroi-karpoi-apoxiramena-froyta/",r"μιξ|mix|αναμικτ"),
 ("Protein bars","Snacks",r"/mpares-proteinis/",None),
 ("Cereal bars","Snacks",r"/mpares-dimitriakon/",None),
 ("Protein pudding","Dairy",r"/poytiges-alla-proteinoycha-glyka-psygeiou/",r"πουτιγκ|pudding"),
 ("Greek yogurt","Dairy",r"/giaoyrtia-agelados-straggista/",None),
 ("Yogurt","Dairy",r"/giaoyrtia/",None),
 ("Cottage cheese","Dairy",r"/tyria-cottage/",None),
 ("Protein shake","Dairy",r"/proteinoucha-leitourgika-rofimata-galaktos/",None),
 ("Milk","Dairy",r"/galata-psygeioy/",r"γαλα"),
 ("Feta","Dairy",r"/feta-leyka-tyria/",r"φετα"),
 ("Gouda","Dairy",r"/turokomika-futika-anapliromata/",r"γκουντα|gouda"),
 ("Cheese","Dairy",r"/turokomika-futika-anapliromata/",None),
 ("Cold cuts","Meat",r"/allantika/",None),
 ("Chicken breast","Meat",r"/(?:kreas-poylerika|kreatika-poylerika|kreata-poylerika)/",r"στηθο.*κοτοπου|κοτοπου.*στηθο"),
]
def classify_url(r):
    path=urlparse(r["source_url"]).path
    name=norm(r["name"])
    for typ,cat,pattern,term in GROUPS:
        if re.search(pattern,path) and (term is None or re.search(term,name)):return typ,cat
    # Fall back to the narrow site category. Don't collapse all unknown foods
    # into one group or guess their nutrition from a title.
    parts=path.strip("/").split("/")
    if parts[0]=="katigories":parts=parts[1:]
    return parts[-2].replace("-"," ").capitalize(), "Other food / "+parts[0].replace("-"," ")

def source_key(r):
    for k in ("price_source","label_source"):
        u=r.get(k) or ""
        if product_url(u):return product_id(u)
    pid=r.get("id","")
    return pid.rsplit(":",1)[-1] if pid.startswith("checked:Sklavenitis:") else None

def merge_retailer(rows,raw,state):
    path=state/"sklavenitis-cache.json"
    if not path.exists():return {"retailer_discovered":0,"retailer_accepted":0,"retailer_added":0,"retailer_blocked":None}
    data=json.loads(path.read_text(encoding="utf-8"))
    by_identity={}
    for pid,p in raw.items():
        w,u=weight(p)
        by_identity.setdefault(identity(p.get("name"),w,u),[]).append(pid)
    # Index by retailer product ID and existing exact archive identity.
    by_code={source_key(r):r for r in rows if r["shop"]=="Sklavenitis" and source_key(r)}
    by_pid={r["id"]:r for r in rows if r["shop"]=="Sklavenitis"}
    remove=set(); add=[]; created=0; accepted=0; unavailable=0
    for code,r in data.get("products",{}).items():
        if not product_url(r.get("source_url","")) or product_id(r["source_url"])!=code:continue
        old=by_code.get(code)
        if "Unavailable" in r.get("reasons",[]):
            if old:remove.add(old["id"]);unavailable+=1
            continue
        if r.get("status")!="accepted" or r.get("reasons"):continue
        n=r.get("nutrition") or {}; w=r.get("weight"); u=r.get("unit"); price=r.get("price")
        if not w or w<=0 or not price or price<=0 or u not in ("g","ml") or n.get("basis")!="100"+u:continue
        p=n.get("protein");k=n.get("kcal")
        if not isinstance(p,(int,float)) or not isinstance(k,(int,float)) or not 0<=p<=100 or not 0<=k<=900 or 4*p>k+10:continue
        date=r.get("checked_at")
        try:datetime.date.fromisoformat(date)
        except (ValueError,TypeError):continue
        if old and identity(old["name"],old.get("weight"),old.get("unit"))!=identity(r["name"],w,u):
            # Retailer ID changed packaging/formulation; do not retain obsolete
            # price/nutrition or silently attach it to the old archive product.
            remove.add(old["id"]);old=None
        exact=by_identity.get(identity(r["name"],w,u),[])
        pid=old["id"] if old else exact[0] if len(exact)==1 else "checked:Sklavenitis:"+code
        if pid in remove and old is None:pid="retailer:Sklavenitis:"+code
        if old and (old.get("price_date") or "")[:10]>date:continue
        typ,cat=(old["type"],old["category"]) if old and old["confidence"]=="Reviewed label" else classify_url(r)
        row=dict(id=pid,name=r["name"],type=typ,category=cat,shop="Sklavenitis",price=price,weight=w,unit=u,protein=p,kcal=k,
          protein_eur=round(p*w/(100*price),3),kcal_eur=round(k*w/(100*price),3),cost30=round(3000*price/(p*w),3) if p else None,
          confidence=CONFIDENCE,barcode=None,note="Direct retailer nutrition declaration; automated extraction, not physical label inspection. Price observed online; local availability not guaranteed.",
          discount=bool(r.get("discount")),price_date=date,price_source=r["source_url"],checked_at=date,images=[],label_source=r["source_url"],needs_label=False,validation="Validated retailer declaration")
        work_snack(row,[])
        if row["snack"]:
            if r.get("storage")=="Keep chilled":row["snack_storage"]="Keep chilled";row["shelf"]=False
            elif row["type"]=="Protein shake":row["snack_storage"]="Check label; refrigerate if required";row["shelf"]=False
        remove.add(pid)
        if old:remove.add(old["id"])
        add.append(row);accepted+=1
        if pid not in raw:
            raw[pid]={"id":pid,"name":r["name"],"unit":u,"unit_quantity":w,"retailer_observation":r};created+=1
    rows[:]=[r for r in rows if not (r["shop"]=="Sklavenitis" and r["id"] in remove)]
    rows.extend(add)
    return {"retailer_discovered":len(data.get("urls",{})),"retailer_accepted":accepted,"retailer_added":created,
            "retailer_unavailable_removed":unavailable,"retailer_blocked":data.get("blocked"),"retailer_last_run":data.get("last_run")}

def self_test():
    assert classify_url({"source_url":"https://www.sklavenitis.gr/katigories/trofima-pantopoleioy/ospria/fakes/test-1234567/","name":"TEST Φακές 500g"})==("Lentils","Legumes")
    assert classify_url({"source_url":"https://www.sklavenitis.gr/katigories/giaoyrtia-kremes-galaktos-epidorpia-psygeioy/giaoyrtia/giaoyrtia-agelados-straggista/test-1234567/","name":"TEST Γιαούρτι 500g"})==("Greek yogurt","Dairy")
    print("Retailer merge tests passed")
