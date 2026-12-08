"""Independent ranking validation and canonical food groups.
Conservative: generic nutrition needs corroborated package quantity, and
clearly incompatible categories never inherit a plain-food estimate.
"""
import re, json, collections, statistics
from build_data import norm, num, weight
from reference_foods import leaf_names, BY_CATEGORY
MASS=re.compile(r"(?<![\d.,])(?:(\d{1,2})\s*[x×χ]\s*)?(\d+(?:[.,]\d+)?)\s*(kg|κιλ[οα]|kgr|gr|γρ|g|ml|lt|l|λιτρ[οα])\b")
def title_weight(name):
    hits=list(MASS.finditer(norm(name)))
    if len(hits)!=1:return None,None
    m=hits[0]; q=num(m[2]); n=int(m[1] or "1")
    if not q or not 1<=n<=100:return None,None
    u=m[3]
    if u in ("kg","κιλο","κιλα","kgr","lt","l","λιτρο","λιτρα"):q*=1000
    return q*n,("ml" if u in ("ml","lt","l","λιτρο","λιτρα") else "g")

ALIASES={"Flour":"Wheat flour","White beans":"Dry beans","Parboiled rice":"Rice","Brown rice":"Rice"}
def canonical(p,leaves,old):
    # Source taxonomy disambiguates similar Greek words, e.g.
    # dried beans (φασόλια) vs frozen green beans (φασολάκια).
    if "frozen green beans" in leaves:return "Frozen green beans","Vegetables"
    if "frozen beans" in leaves:return "Frozen beans","Vegetables"
    if "frozen chickpeas" in leaves:return "Frozen chickpeas","Vegetables"
    if "macarroni" in leaves or any(x in leaves for x in ("spaghetti","lasagne","noodles (greek pasta)","spaghettini","penne","penne rigate","orzo","fusillini","conchiglie","linguine","tagliatelle","macaroni","rigatoni","elbows","ziti","farfalle","other pastas","manicotti","gemelli","spaghettoni","star-shaped pasta","angel hair")):
        if old in ("Tortellini","Gnocchi") or any(x in leaves for x in ("tortellini","gnocchi")):return old,"Grains"
        return "Pasta","Grains"
    if "flour" in leaves and old not in ("Corn flour",):return "Wheat flour","Grains"
    if "rice" in leaves:return "Rice","Grains"
    if "strained yogurt" in leaves:return "Greek yogurt","Dairy"
    if "cow yogurt" in leaves:return "Yogurt","Dairy"
    if "eggs" in leaves:return "Eggs","Eggs"
    g=next((BY_CATEGORY[x] for x in leaves if x in BY_CATEGORY),None)
    if g: 
        from reference_foods import RULE_BY_GROUP
        return ALIASES.get(g,g),RULE_BY_GROUP[g][1]
    return ALIASES.get(old,old),None

def reject(r,reason):
    r.update(protein_eur=None,kcal_eur=None,cost30=None,needs_label=True)
    r["note"]=reason+"; "+(r.get("note") or "nutrition needs verification")
    r["validation"]="Unranked: "+reason

def apply(rows,products,categories):
    reasons=collections.Counter()
    groups=collections.Counter()
    for r in rows:
        p=products[r["id"]]; leaves=leaf_names(p,categories); name=norm(r["name"])
        old=r["type"]
        group,cat=canonical(p,leaves,old)
        r["type"]=group
        if cat:r["category"]=cat
        estimated=r["confidence"] in ("Estimate","USDA estimate")
        ranked=r["protein_eur"] is not None or r["kcal_eur"] is not None
        if not ranked:continue
        reason=None
        if estimated:
            # Reject ingredient matches in composite foods rather than crediting
            # the entire pack with the ingredient's nutrition.
            nut_types={"Peanuts","Almonds","Sunflower seeds","Pumpkin seeds","Tahini","Walnuts","Peanut butter"}
            if old in nut_types and re.search(r"κριτσιν|παξιμαδ|χαλβα|μπαρ|μπισκοτ|σοκολατ|breadstick|halva|cookie|cereal bar",name):
                reason="Nut or seed ingredient mistaken for whole food"
            elif group!=ALIASES.get(old,old) and old not in ("Other / unclassified",) and not re.fullmatch(r"[a-f0-9]{32}",old or ""):
                reason="Estimated food type disagrees with source taxonomy"
            elif old in ("White beans","Dry beans","Chickpeas","Lentils","Split peas") and (any(x.startswith("frozen ") for x in leaves) or re.search(r"φασολακ|κατεψυγ|frozen",name)):
                reason="Dry-food nutrition incompatible with frozen vegetables"
            elif old in ("White beans","Dry beans","Chickpeas","Lentils","Split peas","Pasta","Oats","Rice","Flour","Wheat flour") and re.search(r"κονσερβ|μαγειρεμ|σαλατ|ετοιμο|canned|cooked|salad|ready.to.eat",name):
                reason="Dry-food estimate incompatible with prepared food"
            elif r["type"]=="Eggs" and "edible egg mass estimated" in r.get("note",""):
                pass # Explicit size/count estimate checked by reference module.
            else:
                tw,tu=title_weight(r["name"])
                w=r.get("weight")
                if not tw or tu!=r["unit"] or not w or abs(tw-w)>max(1,tw*.02):
                    reason="Package quantity not independently corroborated by product title"
        if reason:
            reject(r,reason);reasons[reason]+=1
        else:
            groups[r["type"]]+=1
            r["validation"]="Estimate with corroborated package" if estimated else "Matched nutrition; check exact label"
    print("Ranking exclusions",json.dumps(reasons,ensure_ascii=False),flush=True)
    print("Ranked distinct food groups",len(groups),flush=True)
    return dict(reasons)

def self_test():
    assert title_weight("ΜΑΡΑΤΑ 500ΓΡ")== (500,"g")
    assert title_weight("TEST 3x200g")== (600,"g")
    assert title_weight("TEST 1lt")== (1000,"ml")
    assert title_weight("TEST 10 φέτες")== (None,None)
    assert canonical({},["frozen green beans"],"White beans")==("Frozen green beans","Vegetables")
    assert canonical({},["lasagne","macarroni"],"abc")==("Pasta","Grains")
    assert canonical({},["breadsticks"],"Sunflower seeds")==("Breadsticks","Snacks")
    print("Ranking validation tests passed")
