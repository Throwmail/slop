"""Exact joins between independently inspected product declarations and dated archive prices.

No invented prices. Source links are preserved; label-check date is not a
price date. Match complete normalized product name, unit and pack quantity,
and require unique source identity and a priced Sklavenitis offer.
"""
import collections,json,pathlib,re,datetime
from urllib.parse import urlparse
from build_data import norm,key,weight,num
from ranking_validation import title_weight,work_snack

def identity(name,w,u):
    # Normalize explicit g/gr/γρ and kg/l spelling via key(); retain all
    # descriptors, brand, flavour, fat %, counts and multipack tokens.
    return (key(name),round(w or 0,3),u)

def apply(rows,raw):
    checks=json.loads(pathlib.Path("retailer_nutrition_checks.json").read_text(encoding="utf-8"))
    index=collections.defaultdict(list)
    for pid,p in raw.items():
        w,u=weight(p)
        if w:index[identity(p.get("name"),w,u)].append(pid)
    offers=collections.defaultdict(list)
    for r in rows:
        offers[r["id"]].append(r)
    shop_ids={"Sklavenitis":"sklavenitis","AB":"ab_vasilopoulos","Lidl":"lidl"}
    private=r"^(?:sklavenitis|σκαβενιτησ|σκλαβενιτησ|μαρατα|marata|millhouse|bonora|ab |αβ |lidl |galpo|γαλπο|crownfield|combino|milbona|noma|νωμα)"
    accepted=set(); accepted_offers=set(); missing=[]; ambiguous=[]; no_price=[]
    for e in checks:
        u=urlparse(e["label_source"])
        if u.scheme!="https" or u.hostname not in ("www.sklavenitis.gr","sklavenitis.gr") or not u.path.rstrip("/").endswith("-"+e["id"]):
            raise ValueError("Invalid nutrition source")
        datetime.date.fromisoformat(e["checked_at"])
        w=e["weight"]; unit=e["unit"];p=e["protein"];k=e["kcal"]
        if unit!="g" or not 0<w<=25000 or not 0<=p<=100 or not 0<=k<=900 or 4*p>k+10:raise ValueError("Invalid nutrient record")
        tw,tu=title_weight(e["name"])
        if not tw or tu!=unit or abs(w-tw)>0.01:raise ValueError("Uncorroborated package quantity")
        ids=index.get(identity(e["name"],w,unit),[])
        if not ids:missing.append(e["name"]);continue
        if len(ids)!=1:ambiguous.append(e["name"]);continue
        pid=ids[0]; found=False
        # A cross-store price is eligible only for a national brand on the
        # exact same unified source product, with a Sklavenitis anchor offer.
        anchor=any(x["shop"]=="Sklavenitis" and x.get("weight")==w and x.get("unit")==unit for x in offers.get(pid,[]))
        for r in offers.get(pid,[]):
            if r["shop"]!="Sklavenitis" and (not anchor or re.search(private,norm(e["name"]))):continue
            if r["confidence"] in ("Reviewed label","Retailer declaration","Barcode-linked label"):continue
            if r.get("weight")!=w or r.get("unit")!=unit or not r.get("price_date") or not r.get("price") or r["price"]<=0:continue
            if "Package and unit price disagree" in r.get("note","") or "Edible / drained weight not established" in r.get("note",""):continue
            # Explicitly compare normalized unit price when given.
            src=[o for o in raw[pid].get("retailer_prices",[]) if o.get("retailer")==shop_ids[r["shop"]] and num(o.get("price"))==r["price"]]
            prices=[num(o.get("price_normalized")) for o in src]
            prices=[x for x in prices if x and x>0]
            if prices and not any(abs(r["price"]/(w/1000)-x)<=max(.025,x*.01) for x in prices):continue
            price=r["price"];total=p*w/100
            r.update(type=e["type"],category=e["category"],protein=p,kcal=k,protein_eur=round(total/price,3),
                     kcal_eur=round(k*w/100/price,3),cost30=round(30*price/total,3) if total else None,
                     confidence="Reviewed label",note="Exact retailer declaration joined to dated PosoKanei archive price; confirm current price",
                     label_source=e["label_source"],checked_at=e["checked_at"],needs_label=False,barcode=None,
                     price_source="https://github.com/spyrosavl/posokanei",validation="Exact label and archive package match")
            work_snack(r,[])
            accepted.add(pid);accepted_offers.add((pid,r["shop"]));found=True
        if not found:no_price.append(e["name"])
    summary={"nutrition_registry_checks":len(checks),"nutrition_registry_ranked":len(accepted),"nutrition_registry_ranked_offers":len(accepted_offers),"nutrition_registry_missing":len(missing),"nutrition_registry_ambiguous":len(ambiguous),"nutrition_registry_no_eligible_price":len(no_price)}
    print("Exact declaration registry",json.dumps(summary,ensure_ascii=False),flush=True)
    print("Unmatched label names",json.dumps(missing,ensure_ascii=False),flush=True)
    return summary
