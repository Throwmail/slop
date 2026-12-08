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


def work_snack(r,leaves):
    """Portable, ready as sold, practical serving; not ingredients.
    A bulk pack of nuts/yogurt can be portioned with minimal effort.
    Typical portions are estimates, not manufacturer serving declarations.
    """
    n=norm(r["name"]); t=r["type"]; w=r.get("weight")
    r.update(snack=False,shelf=False,snack_portion=None,snack_protein=None,snack_kcal=None,snack_cost=None,snack_storage=None)
    if not w or w<=0 or r.get("protein_eur") is None or r.get("kcal_eur") is None:return
    if r.get("protein") is None or r.get("kcal") is None:return
    if re.search(r"κατεψυγ|frozen|για ψησιμο|για τηγαν|ωμο κοτοπου|raw chicken|cook before",n):return
    if r["unit"]=="ml" and r.get("confidence")=="Estimate":return
    serving=None; storage=None
    # Prefer the actual individual unit size for wrapped multipacks.
    multi=re.search(r"(?<!\d)(\d{1,2})\s*[x×χ]\s*(\d+(?:[.,]\d+)?)\s*(g|gr|γρ|ml)\b",n)
    individual=num(multi[2]) if multi else w
    if t in ("Peanuts","Almonds","Walnuts","Roasted chickpeas","Mixed nuts","Cashews","Pistachios","Hazelnuts","Pumpkin seeds","Sunflower seeds","Trail mix"):
        if not set(leaves)&{"nuts","peanuts","almonds","walnuts","cashews","pistachios","hazelnuts","pumpkin seeds","sunflower seeds","other snacks","chickpea","mixed nuts"} and r.get("confidence")=="Estimate":return
        if re.search(r"με κελυφ|με φλουδ|αξεφλουδ|in.shell|unshelled|κριτσιν|χαλβα|μπαρ|βουτυρ|σοκολατ|δημητρ|γκρανολ|μουσλι|clusters|granola|muesli|cereal|breadstick|halva|butter",n):return
        serving=min(60,w);storage="Shelf-stable"
    elif t in ("Greek yogurt","Yogurt","Cottage cheese") and r["unit"]=="g":
        serving=min(250,individual if multi else w);storage="Keep chilled"
    elif re.search(r"μπαρ|(?:\bbar\b)",n) and (t in ("Protein bars","Cereal bars") or any(x in leaves for x in ("bar cereals",))):
        if r["unit"]!="g":return
        if not multi and w>100:return # unknown count: not a single bar
        if not 20<=individual<=100:return
        serving=min(w,individual);storage="Shelf-stable"
    elif re.search(r"πουτιγκ|pudding|skyr|επιδoρπ|επιδορπ",n) and re.search(r"πρωτειν|protein|skyr",n) and r["unit"]=="g":
        if not 100<=individual<=350:return
        serving=min(w,individual);storage="Keep chilled"
    elif r["unit"]=="ml" and (t in ("Milk","Protein shake") or re.search(r"κεφιρ|kefir|protein.*(?:drink|shake)|ροφημ.{0,25}πρωτειν",n)):
        if not 150<=individual<=500:return # not a family-size carton
        serving=min(w,individual);storage="Check label; keep chilled if required"
        if re.search(r"\buht\b|μακρασ διαρκειασ",n):storage="Shelf-stable unopened"
    elif re.search(r"\b(?:jerky|biltong)\b|αποξηραμενο κρεασ",n) and r["unit"]=="g":
        serving=min(w,60);storage="Check storage label"
    elif re.search(r"ετοιμ.{0,12}σαντουιτσ|ready.to.eat sandwich",n) and r["unit"]=="g" and 100<=individual<=350:
        serving=individual;storage="Keep chilled"
    elif re.search(r"babybel|mini babybel|cheese snack|τυρακι.{0,15}σνακ",n) and r["unit"]=="g":
        if individual>100:return
        serving=min(w,individual);storage="Keep chilled"
    # Not plain bread, cheese blocks, grated cheese, spreads, flour,
    # oil, raw oats, cooking pitas, or family-size cartons.
    if serving is None:return
    if r.get("confidence")=="Estimate" and t not in ("Peanuts","Almonds","Walnuts","Roasted chickpeas","Mixed nuts","Cashews","Pistachios","Hazelnuts","Pumpkin seeds","Sunflower seeds","Trail mix"):return
    p=r["protein"]*serving/100;k=r["kcal"]*serving/100
    # User's bulk: both macros matter per real-world serving.
    if p<8 or (k<100 and p<15):return
    r.update(snack=True,shelf=storage.startswith("Shelf-stable"),snack_portion=round(serving,1),
             snack_protein=round(p,1),snack_kcal=round(k),snack_cost=round(r["price"]*serving/w,2),snack_storage=storage)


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
        if not ranked:
            work_snack(r,leaves)
            continue
        reason=None
        if estimated:
            # Reject ingredient matches in composite foods rather than crediting
            # the entire pack with the ingredient's nutrition.
            nut_types={"Peanuts","Almonds","Sunflower seeds","Pumpkin seeds","Tahini","Walnuts","Peanut butter"}
            # The original keyword fallback is only safe if the source
            # taxonomy corroborates the *whole product* rather than an ingredient.
            legacy_groups={
                "Soy mince":{"soy","soy products","legume","meat substitutes","plant-based meat"},
                "Lentils":{"lentils"},"Split peas":{"fava beans"},
                "Chickpeas":{"chickpea"},"White beans":{"beans"},"Dry beans":{"beans"},
                "Oats":{"oats"},"Pasta":{"macarroni","spaghetti","spaghettini","penne","penne rigate","orzo","macaroni","other pastas","linguine","rigatoni","fusillini","farfalle","elbows","ziti","spaghettoni","conchiglie","angel hair","gemelli","manicotti","star-shaped pasta"},
                "Rice":{"rice","long grain rice","carolina rice","basmati","glutinous rice","brown rice","parboiled rice","arborio","japanese ( sushi) rice","mploy roz","exotic rice"},
                "Flour":{"flour","all purpose flour","hard flour","soft flour","flour for bread","flour for pies"},
                "Wheat flour":{"flour","all purpose flour","hard flour","soft flour","flour for bread","flour for pies"},
                "Peanut butter":{"peanut butter","nuts","jams / honey / spreads"},
                "Peanuts":{"nuts","peanuts"},"Almonds":{"nuts","almonds"},
                "Sunflower seeds":{"nuts","sunflower seeds"},"Pumpkin seeds":{"nuts","pumpkin seeds"},
                "Tahini":{"taxini"},"Roasted chickpeas":{"nuts","other snacks","chickpea"},
                "Chicken mince":{"fresh poultry"},"Chicken breast":{"fresh poultry"},
                "Pork mince":{"fresh pork","pork"},"Beef mince":{"fresh beef","beef"}
            }
            if r["confidence"]=="Estimate" and not set(leaves)&legacy_groups.get(old,set()):
                reason="Keyword-only nutrition not supported by product taxonomy"
            elif r["confidence"]=="Estimate" and r["unit"]=="ml":
                reason="Dry or solid reference cannot be applied to liquid nutrition"
            elif old in nut_types and (re.search(r"κριτσιν|παξιμαδ|χαλβα|μπαρ|μπισκοτ|σοκολατ|δημητρ|γκρανολ|μουσλι|clusters|granola|muesli|cereal|breadstick|halva|cookie|κρουασαν|croissant|παγωτο",name) or any(x in leaves for x in ("cereal","children's cereal","whole grain cereals","granola","muesli","corn flakes","bar cereals","halva","croissants"))):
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
        work_snack(r,leaves)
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
    base={"name":"Greek yogurt 1kg","type":"Greek yogurt","weight":1000,"unit":"g","price":3,"protein":10,"kcal":75,"protein_eur":33,"kcal_eur":250}
    work_snack(base,["strained yogurt"])
    assert base["snack"] and base["snack_protein"]==25 and base["snack_kcal"]==188
    for name,t in (("Gouda grated 300g","Gouda"),("Bread 680g","Bread"),("Peanut butter 350g","Peanut butter"),("Pita bread 820g","Pita bread")):
        x=dict(base,name=name,type=t);work_snack(x,[]);assert not x["snack"]
    x=dict(base,name="Roasted peanuts 200g",type="Peanuts",weight=200,protein=25,kcal=590);work_snack(x,[]);assert x["snack"] and x["shelf"]
    x=dict(base,name="Milk 1L",type="Milk",unit="ml",weight=1000,protein=3.4,kcal=65);work_snack(x,[]);assert not x["snack"]
    x=dict(base,name="Protein bar 4x50g",type="Protein bars",weight=200,protein=30,kcal=400);work_snack(x,[]);assert x["snack"] and x["snack_portion"]==50
    x=dict(base,name="Cereal with almonds 325g",type="Almonds",weight=325,protein=21,kcal=580);work_snack(x,["cereal"]);assert not x["snack"]
    x=dict(base,name="Kefir with oats 330ml",type="Oats",weight=330,unit="ml",protein=13,kcal=370,confidence="Estimate");work_snack(x,[]);assert not x["snack"]
    print("Ranking and work snack validation tests passed")
