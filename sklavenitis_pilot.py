"""Offline pilot for parsing authorized Sklavenitis product HTML.

No network calls. Do not fetch, retain or publish retailer catalogue material
without the applicable permission. Test fixtures below are synthetic.
"""
from html.parser import HTMLParser
from urllib.parse import urlparse
import json
import re
import sys
import unicodedata

def clean(s):
    return " ".join(s.split())

def norm(s):
    return "".join(c for c in unicodedata.normalize("NFD",clean(s).lower())
                   if not unicodedata.combining(c)).replace("ς","σ")

class ProductHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables=[]; self.table=None; self.row=None; self.cell=None
        self.h1=False; self.titles=[]; self.title=[]; self.text=[]
        self.skip=0
    def handle_starttag(self, tag, attrs):
        if tag in ("script","style"):
            self.skip+=1
        if self.skip: return
        if tag=="h1": self.h1=True; self.title=[]
        if tag=="table" and self.table is None: self.table=[]
        if tag=="tr" and self.table is not None: self.row=[]
        if tag in ("th","td") and self.row is not None: self.cell=[]
        if tag=="br":
            self.text.append(" ")
            if self.cell is not None: self.cell.append(" ")
    def handle_endtag(self, tag):
        if tag in ("script","style") and self.skip:
            self.skip-=1
            return
        if self.skip: return
        if tag=="h1" and self.h1:
            self.titles.append(clean(" ".join(self.title)));self.h1=False
        if tag in ("td","th") and self.cell is not None:
            self.row.append(clean(" ".join(self.cell)));self.cell=None
        if tag=="tr" and self.row is not None:
            self.table.append(self.row);self.row=None
        if tag=="table" and self.table is not None:
            self.tables.append(self.table);self.table=None
    def handle_data(self,data):
        if self.skip: return
        if data.strip():
            self.text.append(data)
            if self.h1: self.title.append(data)
            if self.cell is not None: self.cell.append(data)

def parse_number(s):
    if not re.fullmatch(r"\d+(?:[.,]\d+)?",s): raise ValueError("Ambiguous number")
    return float(s.replace(",","."))

def package(name):
    # Title-only inference is provisional, not a confirmed edible/drained weight.
    matches=list(re.finditer(r"(?<![\d.,])(?:(\d+)\s*[x×χh]\s*)?(\d+(?:[.,]\d+)?)\s*(kg|gr|γρ|g|ml|lt|l)\b",norm(name)))
    if len(matches)!=1:return None,None
    m=matches[0]
    n=int(m[1] or "1")*parse_number(m[2]);u=m[3]
    if u in ("kg","l","lt"): n*=1000
    return n,"ml" if u in ("ml","l","lt") else "g"

def nutrition(tables):
    candidates=[]
    for table in tables:
        # Locate the explicit 100-unit header, not a serving or % RI column.
        for hi,row in enumerate(table):
            for col,heading in enumerate(row):
                m=re.fullmatch(r"(?:ανα\s*|per\s*)?100\s*(g|gr|γρ|ml)",norm(heading))
                if not m:continue
                basis="100ml" if m[1]=="ml" else "100g"
                fields={}
                for r in table[hi+1:]:
                    if not r or len(r)<=col: continue
                    label=norm(r[0]); value=norm(r[col])
                    if label in ("πρωτεινεσ","πρωτεινη","protein","proteins"):
                        x=re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(?:g|gr|γρ)",value)
                        if x:fields["protein"]=parse_number(x[1])
                    if label in ("ενεργεια","energy","θερμιδεσ"):
                        x=re.search(r"(\d+(?:[.,]\d+)?)\s*kcal\b",value)
                        if x:fields["kcal"]=parse_number(x[1])
                if set(fields)=={"protein","kcal"} and 0<=fields["protein"]<=100 and 0<=fields["kcal"]<=900:
                    if fields["protein"]*4<=fields["kcal"]+10:
                        candidates.append((basis,fields["protein"],fields["kcal"]))
    unique=list(dict.fromkeys(candidates))
    if len(unique)!=1:return None
    basis,p,k=unique[0]
    return {"basis":basis,"protein":p,"kcal":k}

def parse_product(html,source_url):
    u=urlparse(source_url)
    if u.scheme!="https" or u.hostname not in ("www.sklavenitis.gr","sklavenitis.gr"):
        raise ValueError("Expected HTTPS Sklavenitis product URL")
    parser=ProductHTML();parser.feed(html)
    titles=list(dict.fromkeys(t for t in parser.titles if t))
    if len(titles)!=1: raise ValueError("Product title ambiguous")
    name=titles[0]; text=clean(" ".join(parser.text))
    ids=set(re.findall(r"Κωδικός\s*:\s*(\d+)\b",text,re.IGNORECASE))
    url_id=re.search(r"-(\d+)/?$",u.path)
    if len(ids)!=1 or not url_id or next(iter(ids))!=url_id[1]:
        raise ValueError("Product identifier mismatch")
    pid=next(iter(ids))
    unavailable=bool(re.search(r"προσωρινα\s+(?:μη\s+)?διαθεσιμο|μη\s+διαθεσιμο|εξαντλη",norm(text)))
    # Accept only explicitly per-item prices, never per-kilo or per-litre prices.
    prices=set(re.findall(r"(?<![\d.,])(\d+(?:[.,]\d{1,2})?)\s*€\s*/\s*τεμ\.?",text,re.IGNORECASE))
    price=parse_number(next(iter(prices))) if len(prices)==1 and not unavailable else None
    if price is not None and price<=0:price=None
    w,unit=package(name)
    n=nutrition(parser.tables)
    reasons=[]
    if not n:reasons.append("Missing or ambiguous 100-unit nutrition table")
    if w is None:reasons.append("Package quantity uncertain")
    if n and unit and n["basis"]!="100"+unit:reasons.append("Nutrition and package units disagree")
    if price is None:reasons.append("No unambiguous active per-item price")
    if re.search(r"κονσερβ|τονοσ|σαρδελ|με κοκ|με οστ|με κελυφ|με φλουδ",norm(name)):
        reasons.append("Check edible or drained quantity")
    return {"retailer":"Sklavenitis","retailer_id":pid,"name":name,
            "source_url":source_url,"price":price,"package_quantity":w,
            "package_unit":unit,"nutrition":n,"unavailable":unavailable,
            "review_reasons":reasons,"status":"candidate_requires_review"}

def self_test():
    base="https://www.sklavenitis.gr/katigories/test/product-12345/"
    sample="""<h1>TEST Snack 90g</h1><p>Κωδικός: 12345</p>
    <p>50,00€/κιλό</p><p>4,50€/τεμ.</p>
    <table><tr><th></th><th>Ανά 100g</th></tr>
    <tr><td>Ενέργεια</td><td>1000kJ/240kcal</td></tr>
    <tr><td>Πρωτεΐνες</td><td>25g</td></tr></table>"""
    p=parse_product(sample,base)
    assert p["retailer_id"]=="12345" and p["price"]==4.5
    assert p["package_quantity"]==90 and p["nutrition"]=={"basis":"100g","protein":25,"kcal":240}
    assert p["status"]=="candidate_requires_review"
    milk="""<h1>TEST Milk 1lt</h1><p>Κωδικός: 12345</p><p>1,10€/τεμ.</p>
    <table><tr><th></th><th>Ανά 100ml</th><th>Ανά 250ml</th></tr>
    <tr><td>Ενέργεια</td><td>270kJ/64kcal</td><td>160kcal</td></tr>
    <tr><td>Πρωτεΐνες</td><td>3,3g</td><td>8,25g</td></tr></table>"""
    m=parse_product(milk,base)
    assert m["package_quantity"]==1000 and m["nutrition"]["protein"]==3.3 and m["nutrition"]["basis"]=="100ml"
    assert package("TEST Yogurt 3x200g")== (600,"g")
    assert nutrition([[["","Ανά 250ml"],["Πρωτεΐνες","8g"],["Ενέργεια","160kcal"]]]) is None
    assert parse_product(sample+"<p>Το προϊόν δεν είναι προσωρινά διαθέσιμο.</p>",base)["price"] is None
    try:parse_product(sample,base.replace("12345","99999"))
    except ValueError:pass
    else:raise AssertionError("Mismatched product ID accepted")
    print("Sklavenitis offline parser: all synthetic checks passed")
if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1]=="test":self_test()
    elif len(sys.argv)==3:
        with open(sys.argv[1],encoding="utf-8") as f: print(json.dumps(parse_product(f.read(),sys.argv[2]),ensure_ascii=False,indent=2))
    else: raise SystemExit("Use: python sklavenitis_pilot.py test | authorized.html product-url")
