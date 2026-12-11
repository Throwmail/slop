"""Merge small individually checked factual price/label observations.
No network collector, copied descriptions, or automatic price renewal.
Preserve separate evidence, date, and shop scope; never match fuzzy variants.
"""
import json,re,datetime,pathlib
from urllib.parse import urlparse
from build_data import norm,weight,num
from ranking_validation import work_snack
def identity(n,w,u):
    return (re.sub(r"[\W_]+","",norm(n)),round(w or 0,3),u)
def merge(rows,products,extra_entries=None):
    entries=json.loads(pathlib.Path("shopping_checks.json").read_text(encoding="utf-8"))
    if extra_entries:entries.extend(extra_entries)
    index={}
    for pid,p in products.items():
        w,u=weight(p)
        index.setdefault(identity(p.get("name"),w,u),[]).append(pid)
    added=0
    for e in entries:
        assert e["shop"] in ("Sklavenitis","Lidl","AB")
        assert e["unit"] in ("g","ml") and e["weight"]>0 and e["price"]>0
        assert 0<=e["protein"]<=100 and 0<=e["kcal"]<=900 and e["protein"]*4<=e["kcal"]+10
        assert all(urlparse(e[k]).scheme=="https" for k in ("price_source","label_source"))
        if e["price_date"]:datetime.date.fromisoformat(e["price_date"])
        datetime.date.fromisoformat(e["checked_at"])
        linked=e.get("evidence_kind")=="barcode_linked"
        archived=e.get("evidence_kind")=="archive_snapshot"
        browser=e.get("evidence_kind") in ("browser_snapshot","archive_snapshot")
        if linked:
            code=e.get("barcode","")
            assert re.fullmatch(r"\d{8}|\d{12,14}",code)
            assert sum(int(x)*(3 if i%2 else 1) for i,x in enumerate(reversed(code)))%10==0
            assert e["label_source"]=="https://goodcart.gr/p/"+code
            assert e["price_source"]==e["label_source"]
            expected=e["price"]/(e["weight"]/1000)
            assert abs(expected-e["unit_price"])<=.03, "Price/pack mismatch"
        exact=index.get(identity(e["name"],e["weight"],e["unit"]),[])
        pid=exact[0] if len(exact)==1 else "checked:"+e["shop"]+":"+e["id"]
        existing=[r for r in rows if r["id"]==pid and r["shop"]==e["shop"]]
        latest=max(existing,key=lambda r:r.get("price_date") or "",default=None)
        if browser and latest and latest.get("confidence") in ("Reviewed label","Retailer declaration","Barcode-linked label") and (latest.get("checked_at") or "")>e["checked_at"]:continue
        price=e["price"];date=e["price_date"];source=e["price_source"];discount=e["discount"]
        if latest and (latest.get("price_date") or "")[:10]>(date or ""):
            price=latest["price"];date=latest["price_date"];source=None;discount=latest["discount"]
        p=e["protein"];k=e["kcal"];w=e["weight"]
        if e.get("weight_basis")=="drained":
            assert e["unit"]=="g" and e["net_weight"]>=w>0
            # The declaration and edible mass use the same drained basis.
            # Never substitute a gross or net can weight.
        row=dict(id=pid,name=e["name"],type=e["type"],category=e["category"],shop=e["shop"],price=price,
            weight=w,unit=e["unit"],protein=p,kcal=k,protein_eur=round(p*w/100/price,3),
            kcal_eur=round(k*w/100/price,3),cost30=round(30*price/(p*w/100),3) if p else None,
            confidence="Barcode-linked label" if linked else "Retailer declaration" if browser else "Reviewed label",barcode=e.get("barcode"),note=("Barcode-linked community label via GoodCart; not independently inspected. " if linked else "Historical Common Crawl retailer declaration; automatically validated. " if archived else "User-captured retailer declaration; automatically validated. " if browser else "Individually checked declaration. ")+("Price observed on retailer page; local stock not guaranteed" if browser else "Price is an indexed observation, not live stock"),
            discount=discount,price_date=date,price_source=source,price_age_note=e.get("price_age_note") if source else None,checked_at=e["checked_at"],images=[],
            label_source=e["label_source"],needs_label=False,validation="Barcode-linked product declaration" if linked else "Product-specific declaration")
        if archived:
            row["archive_evidence"]=e["archive_evidence"]
        if e.get("weight_basis")=="drained":
            row["weight_basis"]="drained";row["net_weight"]=e["net_weight"]
            row["note"]+="; calculated from "+str(w)+"g drained weight, not "+str(e["net_weight"])+"g net contents"
        work_snack(row,[])
        if row["snack"] and e.get("storage") in ("Keep chilled","Shelf-stable","Shelf-stable unopened","Shelf-stable unopened; refrigerate after opening"):
            row["snack_storage"]=e["storage"]
            row["shelf"]=e["storage"].startswith("Shelf-stable")
        rows[:]=[r for r in rows if not (r["id"]==pid and r["shop"]==e["shop"])]
        rows.append(row)
        if pid not in products:
            products[pid]={"id":pid,"name":e["name"],"unit":e["unit"],"unit_quantity":w,"individual_check":e}
            added+=1
    print("Individually checked observations:",len(entries),"new products:",added,flush=True)
    return added,len(entries)
