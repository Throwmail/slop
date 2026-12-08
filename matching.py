"""Conservative product identity matching and review suggestions.

Automatic matches require the same brand, exact token multiset, package
quantity and unit, and a single candidate. Fuzzy matches never populate
nutrition values; they only enter the evidence-review queue.
"""
import collections
import math
import re
from build_data import norm, key, weight, num

# Transliterate only visually confusable Latin letters within Greek words.
# Do not translate names or discard flavour, fat %, dietary or variant tokens.
CONFUSABLE=str.maketrans({"a":"α","b":"β","e":"ε","h":"η","i":"ι","k":"κ","m":"μ","n":"ν","o":"ο","p":"ρ","t":"τ","x":"χ","y":"υ"})
def tokens(s):
    s=norm(s)
    s=re.sub(r"(?<=\d)\s*,\s*(?=\d)",".",s)
    s=re.sub(r"(?<![\w.])\d+(?:\.\d+)?\s*(?:kg|κιλ[οα]|gr|γρ|g|ml|lt|l|λιτρ[οα])\b"," ",s)
    out=[]
    for t in re.findall(r"\d+(?:\.\d+)?%?|[^\W\d_]+",s):
        if re.search(r"[\u0370-\u03ff]",t):
            t=t.translate(CONFUSABLE)
        out.append(t)
    return tuple(sorted(out))

def brand_key(s):
    return "".join(tokens(s))

def compatible(w,u,record):
    return bool(w and record[3] and abs(w-record[3])<=0.01 and record[4]==u)

def signature(name,brand):
    nt=list(tokens(name)); bt=list(tokens(brand))
    if not bt or not nt: return ()
    # Remove brand once only if all its tokens are present.
    if all(nt.count(t)>=bt.count(t) for t in set(bt)):
        for t in bt:nt.remove(t)
    return tuple(sorted(nt))

def build_lookup(entries):
    exact=collections.defaultdict(dict)
    brand_entries=collections.defaultdict(dict)
    for code,p,k,w,u,name,brands in entries:
        if not w or u not in ("g","ml") or not 0<=p<=100 or not 0<=k<=900 or 4*p>k+10:continue
        record=(code,p,k,w,u)
        for brand in str(brands or "").split(","):
            b=brand_key(brand)
            sig=signature(name,brand)
            if len(b)<2 or not sig:continue
            exact[(b,sig,u,round(w,2))][code]=record
            brand_entries[(b,u,round(w,2))][code]=(record,name,sig)
    return exact,brand_entries

def candidates_for(product,lookup):
    exact,brands=lookup
    w,u=weight(product)
    name=product.get("name",""); brand=product.get("brand","")
    b=brand_key(brand); sig=signature(name,brand)
    if not w or len(b)<2 or not sig:return None,[]
    exact_set=exact.get((b,sig,u,round(w,2)),{})
    # Name-only matches for liquids do not prove the 100ml basis.
    if len(exact_set)==1 and u=="g":
        return next(iter(exact_set.values())),[]
    # Keep ambiguous or near matches as review suggestions only.
    scored=[]
    src=collections.Counter(sig)
    for code,(rec,label,ss) in brands.get((b,u,round(w,2)),{}).items():
        dst=collections.Counter(ss)
        overlap=sum((src&dst).values())
        score=2*overlap/(sum(src.values())+sum(dst.values()))
        if score>=0.45:
            scored.append({"barcode":code,"name":label,"similarity":round(score,3),
                           "protein":rec[1],"kcal":rec[2],
                           "source_url":"https://world.openfoodfacts.org/product/"+code,
                           "status":"Unreviewed candidate"})
    return None,sorted(scored,key=lambda x:(-x["similarity"],x["barcode"]))[:3]

def self_test():
    entries=[
        ("12345678",25,350,500,"g","Φακές ψιλές","TEST"),
        ("12345679",22,350,500,"g","Φακές χονδρές","TEST"),
        ("12345680",20,350,400,"g","Φακές ψιλές","TEST"),
        ("12345681",3,65,1000,"ml","Γάλα πλήρες","TEST")]
    lookup=build_lookup(entries)
    p={"name":"TEST Ψιλές Φακές 500g","brand":"TEST","unit":"kg","unit_quantity":.5}
    rec,_=candidates_for(p,lookup)
    assert rec and rec[0]=="12345678"
    p["name"]="TEST Φακές κόκκινες 500g"
    rec,review=candidates_for(p,lookup)
    assert rec is None and review
    p["brand"]="OTHER"
    assert candidates_for(p,lookup)==(None,[])
    p={"name":"TEST Γάλα πλήρες 1lt","brand":"TEST","unit":"L","unit_quantity":1}
    rec,review=candidates_for(p,lookup)
    assert rec is None and review
    print("Conservative matching checks passed")
if __name__=="__main__":self_test()
