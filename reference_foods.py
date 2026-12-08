"""Reference-food estimates from the public-domain USDA SR Legacy release.
Never treat a generic value as a product label. Match a narrow price-catalogue
category, not a vague word anywhere in a product name.
"""
import csv, io, json, math, re, statistics, zipfile
from build_data import norm, num, weight
URL="https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_csv_2018-04.zip"
# Exact leaf categories (English names from the source taxonomy).
# Values are computed from SR foods, not hardcoded product nutrition.
RULES=[
 ("Lentils","Legumes",["Lentils"],r"^Lentils, (raw|pink or red, raw)",False,False),
 ("Chickpeas","Legumes",["Chickpea"],r"^Chickpeas .*mature seeds, raw",False,False),
 ("Dry beans","Legumes",["Beans"],r"^Beans, (white|kidney|navy|great northern|lima|pinto).*mature seeds, raw",False,False),
 ("Split peas","Legumes",["Fava beans"],r"^Peas, split, mature seeds, raw",False,False),
 ("Oats","Grains",["Oats"],r"^Oats$|^Cereals, oats, regular and quick, not fortified, dry",False,False),
 ("Pasta","Grains",["Spaghetti","Spaghettini","Penne","Penne Rigate","Orzo","Macaroni","Other Pastas","Linguine","Rigatoni","Fusillini","Farfalle","Elbows","Ziti","Spaghettoni","Conchiglie","Angel Hair","Gemelli","Manicotti","Star-Shaped Pasta"],r"^Pasta, dry, (enriched|unenriched)$|^Spaghetti, dry, enriched$",False,False),
 ("Rice","Grains",["Long Grain Rice","Carolina Rice","Basmati","Glutinous Rice","Arborio","Japanese ( sushi) Rice","Mploy Roz","Exotic Rice"],r"^Rice, white, (long|medium|short)-grain, (regular, )?(raw|unenriched, raw|enriched, raw)$",False,False),
 ("Parboiled rice","Grains",["Parboiled Rice"],r"^Rice, white, long-grain, parboiled,.*raw",False,False),
 ("Brown rice","Grains",["Brown Rice"],r"^Rice, brown,.*raw",False,False),
 ("Quinoa","Grains",["White Quinoa","Red Quinoa"],r"^Quinoa, uncooked$",False,False),
 ("Bulgur","Grains",["Groats"],r"^Bulgur, dry$",False,False),
 ("Couscous","Grains",["Cous Cous"],r"^Couscous, dry$",False,False),
 ("Wheat flour","Grains",["All purpose flour","Hard Flour","Soft Flour","Flour for bread","Flour for pies","Farina"],r"^Wheat flour, white, all-purpose, (enriched|unenriched)",False,False),
 ("Semolina","Grains",["Semolina"],r"^Semolina, (enriched|unenriched)",False,False),
 ("Corn flour","Grains",["Cornflour"],r"^Corn flour, whole-grain",False,False),
 ("Bread","Grains",["Standard-sized bread","Sandwiches bread"],r"^Bread, (white|whole-wheat|wheat), commercially prepared",True,True),
 ("Pita bread","Grains",["Pitta Bread"],r"^Bread, pita, (white|whole-wheat)",True,True),
 ("Rusks","Snacks",["Rusk","Rusks"],r"^Bread, (dry|toasted)|^Melba toast",True,True),
 ("Breadsticks","Snacks",["Breadsticks"],r"^Bread sticks, plain",True,True),
 ("Crackers","Snacks",["Crackers"],r"^Crackers, (saltines|standard snack-type|whole-wheat)",True,True),
 ("Corn flakes","Snacks",["Corn Flakes"],r"^Cereals ready-to-eat,.*CORN FLAKES",True,True),
 ("Granola","Snacks",["Granola"],r"^Cereals ready-to-eat, granola, homemade",True,True),
 ("Muesli","Snacks",["Muesli"],r"^Cereals ready-to-eat, muesli",True,True),
 ("Cereal bars","Snacks",["Bar Cereals"],r"^Snacks, granola bars, (hard|soft)",True,True),
 ("Potato chips","Snacks",["Chips"],r"^Snacks, potato chips, plain",True,True),
 ("Corn chips","Snacks",["Nachos","Corn chips"],r"^Snacks, (corn-based, extruded, chips|tortilla chips), plain",True,True),
 ("Cheese puffs","Snacks",["Cheese Puffs"],r"^Snacks, corn-based, extruded, cheese",True,True),
 ("Croissants","Snacks",["Croissants"],r"^Croissants, (butter|cheese|apple)",True,False),
 ("Biscuits","Snacks",["Biscuit","Filled Biscuits, Various Flavors","Digestive Βiscuit","Petit beurre","Butter Biscuits"],r"^Cookies, (butter|shortbread|sandwich|sugar),",True,True),
 ("Milk chocolate","Snacks",["Milk Chocolates"],r"^Candies, milk chocolate$",True,True),
 ("Dark chocolate","Snacks",["Dark chocolates"],r"^Chocolate, dark,.*cacao solids",True,True),
 ("White chocolate","Snacks",["White Chocolate"],r"^Candies, white chocolate",True,True),
 ("Tahini","Nuts",["Taxini"],r"^Seeds, sesame butter, tahini",True,True),
 ("Walnuts","Nuts",["Walnuts"],r"^Nuts, walnuts, english$",True,True),
 ("Almond butter","Nuts",["Almond Butter"],r"^Nuts, almond butter, plain",True,True),
 ("Sesame","Nuts",["Sesame"],r"^Seeds, sesame seeds, whole, dried",False,True),
 ("Coconut","Nuts",["Coconut Gratings"],r"^Nuts, coconut meat, dried \\(desiccated\\), not sweetened",True,True),
 ("Feta","Dairy",["Feta"],r"^Cheese, feta$",True,False),
 ("Gouda","Dairy",["Gouda"],r"^Cheese, gouda$",True,False),
 ("Gruyere","Dairy",["Gruyere"],r"^Cheese, gruyere$",True,False),
 ("Edam","Dairy",["Edam"],r"^Cheese, edam$",True,False),
 ("Cheddar","Dairy",["Cheddar"],r"^Cheese, cheddar$",True,False),
 ("Mozzarella","Dairy",["Mozzarella"],r"^Cheese, mozzarella, (whole milk|part skim milk)$",True,False),
 ("Parmesan","Dairy",["Parmigiano"],r"^Cheese, parmesan, (hard|grated)$",True,False),
 ("Swiss cheese","Dairy",["Emmental"],r"^Cheese, swiss$",True,False),
 ("Blue cheese","Dairy",["Blue-Veined Cheese"],r"^Cheese, blue$",True,False),
 ("Ricotta","Dairy",["Ricotta"],r"^Cheese, ricotta, (whole milk|part skim milk)$",True,False),
 ("Hard Greek cheese","Dairy",["Kefaloturi","Kefalograviera","Kaseri cheese","Regato","Pecorino"],r"^Cheese, (romano|parmesan, hard|gruyere)$",True,False),
 ("Evaporated milk","Dairy",["Evaporated Milk"],r"^Milk, canned, evaporated, (with added vitamin D|nonfat)",False,False),
 ("Butter","Fats",["Butter"],r"^Butter, (salted|without salt)$",False,False),
 ("Olive oil","Fats",["Olive oil","Extra Virgin Olive oil","Kernel Oil"],r"^Oil, olive, salad or cooking$",False,True),
 ("Sunflower oil","Fats",["Sunflower Oil"],r"^Oil, sunflower,.*",False,True),
 ("Corn oil","Fats",["Corn Oil"],r"^Oil, corn, industrial and retail",False,True),
 ("Frozen peas","Vegetables",["Frozen Peas"],r"^Peas, green, frozen, unprepared$",False,False),
 ("Frozen spinach","Vegetables",["Frozen spinach"],r"^Spinach, frozen, chopped or leaf, unprepared$",False,False),
 ("Frozen broccoli","Vegetables",["Frozen Broccoli"],r"^Broccoli, frozen, chopped, unprepared$",False,False),
 ("Frozen corn","Vegetables",["Frozen Corn"],r"^Corn, sweet, yellow, frozen, kernels cut off cob, unprepared$",False,False),
 ("Frozen green beans","Vegetables",["Frozen Green Beans"],r"^Beans, snap, green, frozen, all styles, unprepared$",False,False),
 ("Potatoes","Vegetables",["Potatoes"],r"^Potatoes, flesh and skin, raw$",False,False),
 ("Honey","Other",["Honey"],r"^Honey$",True,True),
 ("Sugar","Other",["White Sugar","Unrefined Sugar","Confectioners Sugar"],r"^Sugars, granulated$",False,True),
 ("Jam","Other",["Marmalade"],r"^Jams and preserves",True,True),
 ("Peanut butter","Nuts",[],r"^Peanut butter, (smooth|chunk style),",True,True),
 ("Peanuts","Nuts",[],r"^Peanuts, all types, dry-roasted, without salt$",True,True),
 ("Soy mince","Soy",[],r"^Soy protein, textured$",False,False),
 ("Chicken mince","Meat",[],r"^Chicken, ground, raw$",False,False),
 ("Pork mince","Meat",[],r"^Pork, fresh, ground, raw$",False,False),
 ("Beef mince","Meat",[],r"^Beef, ground, 85% lean meat / 15% fat, raw$",False,False),
 ("Chicken breast","Meat",[],r"^Chicken, broilers or fryers, breast, meat only, raw$",False,False),
 ("Chicken thigh","Meat",[],r"^Chicken, broilers or fryers, thigh, meat only, raw$",False,False),
 ("Eggs","Eggs",["Eggs"],r"^Egg, whole, raw, fresh$",False,False),
 ("Greek yogurt whole","Dairy",[],r"^Yogurt, Greek, plain, whole milk$",True,False),
 ("Greek yogurt lowfat","Dairy",[],r"^Yogurt, Greek, plain, lowfat$",True,False),
 ("Greek yogurt nonfat","Dairy",[],r"^Yogurt, Greek, plain, nonfat$",True,False),
 ("Plain yogurt whole","Dairy",[],r"^Yogurt, plain, whole milk",True,False),
 ("Plain yogurt lowfat","Dairy",[],r"^Yogurt, plain, low fat",True,False),
 ("Plain yogurt nonfat","Dairy",[],r"^Yogurt, plain, skim milk",True,False),
 ("Whole milk","Dairy",[],r"^Milk, whole, 3.25% milkfat, with added vitamin D$",True,False),
 ("Low-fat milk","Dairy",[],r"^Milk, reduced fat, fluid, 2% milkfat, with added vitamin A and vitamin D$",True,False),
 ("Skim milk","Dairy",[],r"^Milk, nonfat, fluid, with added vitamin A and vitamin D",True,False),
 ("Milk powder","Dairy",[],r"^Milk, dry, whole,",False,False),
 ("Skim milk powder","Dairy",[],r"^Milk, dry, nonfat,",False,False),
 ("Cottage cheese","Dairy",[],r"^Cheese, cottage, creamed, large or small curd$",True,False),
 ("Turkey cold cuts","Meat",["Turkey Cured Meat"],r"^Turkey breast, (prepackaged or deli|sliced, prepackaged)",True,False),
 ("Ham","Meat",["Ham, Shoulder blade"],r"^Ham, sliced, regular",True,False),
 ("Salami","Meat",["Air Salami","Salami"],r"^Salami, (dry or hard|Italian, pork)",True,False),
]
def load_archive(path):
    with zipfile.ZipFile(path) as z:
        def reader(name):
            paths=[x for x in z.namelist() if x.rsplit("/",1)[-1]==name]
            if len(paths)!=1:raise ValueError("Missing or duplicate USDA "+name)
            return csv.DictReader(io.TextIOWrapper(z.open(paths[0]),encoding="utf-8-sig"))
        foods={r["fdc_id"]:r["description"] for r in reader("food.csv")}
        nutrients={}
        for r in reader("food_nutrient.csv"):
            if r["nutrient_id"] not in ("1003","1008"):continue
            val=num(r["amount"])
            if val is not None:nutrients.setdefault(r["fdc_id"],{})[r["nutrient_id"]]=val
        result={}
        for group,cat,cats,pattern,snack,shelf in RULES:
            records=[]
            for fid,desc in foods.items():
                if not re.search(pattern,desc,re.I):continue
                n=nutrients.get(fid,{})
                p=n.get("1003");k=n.get("1008")
                if p is None or k is None or not 0<=p<=100 or not 0<=k<=900 or 4*p>k+10:continue
                records.append({"id":fid,"name":desc,"protein":p,"kcal":k})
            if records:
                result[group]={"protein":round(statistics.median(r["protein"] for r in records),2),"kcal":round(statistics.median(r["kcal"] for r in records),1),"foods":records}
        if len(result)<30:raise ValueError("Too few USDA food rules resolved: "+str(len(result)))
        return result

def make_reference(path,out):
    result=load_archive(path)
    out.write_text(json.dumps(result,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print("USDA reference groups resolved",len(result),"/",len(RULES),flush=True)
    print("Missing USDA references:",", ".join(r[0] for r in RULES if r[0] not in result),flush=True)

RULE_BY_GROUP={r[0]:r for r in RULES}
BY_CATEGORY={norm(c):r[0] for r in RULES for c in r[2]}
# Exclude ingredients, foods with incompatible preparation, mixtures, and
# products whose fat/fortification differs from the plain reference.
SPECIAL=r"πρωτειν|protein|high protein|fortif|εμπλουτισ|φυτικ|vegan|plant.based|χωρισ γλουτεν|gluten.free|χωρισ ζαχαρ|sugar.free|light|ελαφρ|χαμηλ.{0,8}λιπαρ|reduced fat|zero"
MIX=r"ετοιμ|βραστ|μαγειρεμ|σαλατ|σουπ|κονσερβ|γεμιστ|μαρινα|πανε|με σαλτ|sauce|cooked|salad|soup|breaded|marinated|filled"
FLAVOUR=r"σοκολατ|βανιλ|φραουλ|μελι|φρουτ|μπανα|κακαο|δημητρ|chocolate|vanilla|strawberry|honey|fruit|flavou|flavo"
def leaf_names(p,snap):
    by=snap
    cats=[by[c] for c in p.get("category_ids",[]) if c in by]
    return [norm(c.get("name_en")) for c in sorted(cats,key=lambda c:-c.get("depth",0))]

def choose(p,leaves,oldtype):
    n=norm(p.get("name"))
    # High-protein products must use an actual label; ordinary reference cannot
    # stand in for protein-fortified formulations or imitation products.
    if re.search(r"πρωτειν|protein|φυτικ|vegan|plant.based|εμπλουτισ|gluten.free|χωρισ γλουτεν",n) and oldtype!="Soy mince":return None
    dairy=any(x in leaves for x in ("strained yogurt","cow yogurt","fresh milk","high pasteurisation milk","fresh/high-temperature pasteurized/long-life"))
    if dairy or oldtype in ("Greek yogurt","Yogurt","Milk","Milk powder","Cottage cheese"):
        if re.search(FLAVOUR,n) or re.search(r"επιδoρπ|επιδορπ|dessert|ροφημ|drink|ζαχαρ|sweeten|κατσικ|προβει",n):return None
        if oldtype=="Milk powder":
            if re.search(r"αποβουτυρ|skim|nonfat",n):return "Skim milk powder"
            return "Milk powder" if re.search(r"πληρεσ|whole",n) else None
        if oldtype=="Cottage cheese":
            return None if re.search(SPECIAL,n) else "Cottage cheese"
        fat=re.search(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*%",n)
        pct=num(fat[1]) if fat else None
        if re.search(r"αποβουτυρ|nonfat|skim",n):pct=0
        if re.search(r"\bπληρεσ\b|\bwhole\b",n) and pct is None:pct=4
        if pct is None:return None
        if "strained yogurt" in leaves or oldtype=="Greek yogurt":
            return "Greek yogurt nonfat" if pct<=0.5 else "Greek yogurt lowfat" if pct<=3 else "Greek yogurt whole" if pct<=6 else None
        if "cow yogurt" in leaves or oldtype=="Yogurt":
            return "Plain yogurt nonfat" if pct<=0.5 else "Plain yogurt lowfat" if pct<=2.5 else "Plain yogurt whole" if pct<=5 else None
        return "Skim milk" if pct<=0.5 else "Low-fat milk" if pct<=2.5 else "Whole milk" if pct<=4.5 else None
    if re.search(SPECIAL,n):return None
    # For single ingredients trust narrow source category. Exclude obvious
    # mixed preparations, frozen legumes, and variant names that change values.
    group=next((BY_CATEGORY[x] for x in leaves if x in BY_CATEGORY),None)
    if group:
        if group in ("Lentils","Chickpeas","Dry beans","Split peas","Pasta","Rice","Oats","Wheat flour","Quinoa","Bulgur","Couscous") and re.search(MIX+r"|κατεψυγ|frozen|instant|ετοιμ|mix|μειγμα",n):return None
        if group in ("Feta","Gouda","Gruyere","Edam","Cheddar","Mozzarella","Parmesan","Swiss cheese","Blue cheese","Ricotta","Hard Greek cheese") and re.search(r"κρεμα|cream|αλοιφ|spread|μιξ|mix|αναπληρωμ",n):return None
        if group in ("Evaporated milk",) and re.search(r"ζαχαρουχ|condensed|sweetened",n):return None
        # Fava is ambiguous between broad beans and split peas in translation;
        # use the split-pea reference only for explicit Greek fava.
        if group=="Split peas" and not re.search(r"\bφαβα\b",n):return None
        return group
    if oldtype in ("Soy mince","Peanut butter","Peanuts","Chicken mince","Pork mince","Beef mince","Chicken breast","Chicken thigh"):
        if re.search(MIX+r"|με οστ|με κοκ|με κελυφ|με φλουδ|in shell|bone.in",n):return None
        if oldtype in ("Chicken breast","Chicken thigh") and not re.search(r"φιλετ|fillet|boneless|χωρισ οστ",n):return None
        return oldtype
    return None

def apply(rows,products,categories,reference):
    counts={}
    for r in rows:
        if r["confidence"] not in ("Unknown","Estimate"):continue
        p=products[r["id"]];leaves=leaf_names(p,categories)
        group=choose(p,leaves,r["type"])
        if not group or group not in reference:continue
        val=reference[group]; rule=RULE_BY_GROUP[group]
        w,u=weight(p)
        n=norm(p.get("name"))
        if re.search(r"κονσερβ|\bτονοσ\b|σαρδελ|με κοκ|με οστ|με κελυφ|με φλουδ|in shell|bone.in",n):continue
        if "Package and unit price disagree" in r.get("note",""):continue
        if w and group!="Eggs":
            offers=[x for x in p.get("retailer_prices",[]) if x.get("retailer") in {"sklavenitis","lidl","ab_vasilopoulos"} and {"sklavenitis":"Sklavenitis","lidl":"Lidl","ab_vasilopoulos":"AB"}[x["retailer"]]==r["shop"] and num(x.get("price"))==r["price"]]
            normalized=[num(x.get("price_normalized")) for x in offers]
            normalized=[v for v in normalized if v is not None and v>0]
            if normalized and not any(abs(r["price"]/(w/1000)-v)<=max(.1,v*.25) for v in normalized):continue
        mass=w;basis="100g";detail="USDA generic reference; not exact product label"
        if group=="Eggs":
            # EU M/L/XL/S are shell-on mass classes; conservative edible
            # mass estimates, not actual measured pack weight.
            count=re.search(r"(?<!\d)(\d{1,2})\s*(?:τεμ|τεμαχ|pcs|eggs|αυγα)\b",n)
            size=re.search(r"\b(?:size|μεγεθοσ)\s*(xl|l|m|s|μ)\b|\b(xl|l|m|s|μ|large|medium|small|μεσα|μεσαια|μεγαλα|μικρα)\b",n)
            if not count or not size:continue
            size=next((v for v in size.groups() if v),"")
            grams={"xl":65,"l":55,"large":55,"μεγαλα":55,"m":45,"μ":45,"medium":45,"μεσα":45,"μεσαια":45,"s":38,"small":38,"μικρα":38}.get(size)
            if not grams or not 1<=int(count[1])<=30:continue
            mass=int(count[1])*grams;u="g";w=mass
            detail+="; edible egg mass estimated from count and size"
        elif not w:continue
        elif u=="ml":
            density=0.91 if group in ("Olive oil","Sunflower oil","Corn oil") else 1.03 if group in ("Whole milk","Low-fat milk","Skim milk") else None
            if density is None:continue
            mass=w*density
            basis="100ml"
            detail+="; density estimated"
        # Use group-derived values and calculate actual package totals.
        protein=val["protein"];kcal=val["kcal"]
        factor=mass/w if u=="ml" and w else 1
        total=protein*mass/100;energy=kcal*mass/100
        if not math.isfinite(total) or not math.isfinite(energy) or r["price"]<=0:continue
        typ="Greek yogurt" if group.startswith("Greek yogurt") else "Yogurt" if group.startswith("Plain yogurt") else "Milk" if group in ("Whole milk","Low-fat milk","Skim milk") else group
        r.update(type=typ,category=rule[1],protein=round(protein*factor,2),kcal=round(kcal*factor,1),protein_eur=round(total/r["price"],3),kcal_eur=round(energy/r["price"],3),cost30=round(30*r["price"]/total,3) if total>0 else None,weight=w,unit=u,confidence="USDA estimate",note=detail,needs_label=True,snack=rule[4],shelf=rule[5],reference_source="https://fdc.nal.usda.gov/food-details/"+val["foods"][0]["id"]+"/nutrients",reference_foods=[x["name"] for x in val["foods"]])
        counts[group]=counts.get(group,0)+1
    print("Reference estimate rows by group",json.dumps(counts,ensure_ascii=False),flush=True)
