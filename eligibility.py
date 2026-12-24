"""Sales ranking gate. Use the same selection before export and on every master load."""
import re
import unicodedata

# Add only confirmed (brand, model) exclusions here. An active flag never overrides buses.
COMPANY_EXCLUSIONS = frozenset()
FIELDS = ("model", "vehicle", "vehicle_name", "segment", "category", "vehicle_type",
          "body_type", "차종", "차명", "차급", "차량", "모델", "차량명")
BUS_WORD = re.compile(r"(?<![a-z])(?:(?:mini|micro|city|school|shuttle|intercity|tour|omni|electric|trolley|coach)[\s-]*)?(?:bus(?:es)?|coach(?:es)?)(?![a-z])")
BUS_NAMES = ("카운티", "일렉시티", "그랜버드", "에어로타운", "에어로시티", "슈퍼에어로", "뉴슈퍼에어로",
             "eleccity", "aerotown", "aerocity", "granbird", "grandbird", "county", "universe")

def clean(value):
    return unicodedata.normalize("NFKC", str("" if value is None else value)).casefold().strip()

def compact(value):
    return re.sub(r"[\W_]+", "", clean(value))

def identity(row):
    return compact(row.get("brand")), compact(row.get("model") or row.get("vehicle"))

def eligible(row):
    if clean(row.get("active", "Y")) != "y":
        return False
    for k in ("available","company_eligible","취급여부","취급가능","취급가능여부"):
        flag = clean(row.get(k))
        if compact(flag) in {"n","no","false","불가","취급불가","미취급","취급불능","취급제외","제외","불가능"} or re.fullmatch(r"0(?:\.0+)?",flag):
            return False
    for k in ("is_bus","취급불가","excluded","취급제외"):
        flag = clean(row.get(k))
        if compact(flag) in {"true","y","yes","제외","불가","취급불가","취급제외","미취급"} or re.fullmatch(r"1(?:\.0+)?",flag):
            return False
    if not identity(row)[1] or identity(row) in {(compact(b), compact(m)) for b,m in COMPANY_EXCLUSIONS}:
        return False
    for k in FIELDS:
        label = clean(row.get(k))
        flat = compact(label)
        if "버스" in flat or BUS_WORD.search(label.replace("_"," ")) or flat in {"bus","buses","minibus","microbus"}:
            return False
        if any(alias in flat for alias in BUS_NAMES):
            return False
    return True

def select_top50(candidates):
    """Filter before limiting. Leave a short list short when no eligible reserve exists."""
    selected, seen = [], set()
    for row in sorted(candidates, key=lambda r: int(r["rank"])):
        key = identity(row)
        if not eligible(row) or key in seen or int(row["rank"]) <= 0:
            continue
        seen.add(key)
        selected.append(dict(row, rank=len(selected)+1))
        if len(selected) == 50:
            break
    return selected
