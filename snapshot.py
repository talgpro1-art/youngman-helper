"""One immutable, percentage-only payload per Streamlit rerun."""
import json, hashlib, re
from urllib.parse import urlsplit
from eligibility import eligible,identity
from model_panels import validate,card_rate,model_panel
from option_cards import santa_fe_panel

def ensure(ok,msg):
    if not ok:
        raise ValueError(msg)

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def check(edition):
    period=edition["period"]
    ensure(re.fullmatch(r"20\d\d-(?:0[1-9]|1[012])",period),"기준월")
    records=edition["records"]
    ensure(len(records)==50 and len({identity(x['vehicle']) for x in records})==50,"TOP50 구성")
    for i,r in enumerate(records,1):
        v=r['vehicle']
        ensure(eligible(v) and int(v['rank'])==i and v['source_period'].endswith(period),"순위·차종")
        ensure(v['vehicle']==v['brand']+' '+v['model'],"표시 차명")
        ensure(r['prices'] and r['prices'][0][0]==v['price_url'],"대표 가격표")
        urls=[u for u,_ in r['prices']+r['resources']]
        ensure(len(urls)==len(set(urls)) and all(urlsplit(u).scheme in ('http','https') and urlsplit(u).hostname for u in urls),"연결 주소")
        ensure(not v['catalog_url'] or v['catalog_url'] in urls,"카탈로그")
        d=r['display']
        ensure(set(d)=={'meta','start','end','rates','leader','options'} and set(d['meta'])=={'brand','model','vehicle','price_url','catalog_url','source_period'},"비율 필드")
        ensure(all(v[k]==z for k,z in d['meta'].items()),"사양·가격표 연결")
        validate(d)
        for name in d["rates"]:
            card_rate(d,name)
        santa=r['cards'] is None
        if santa:
            ensure(v['brand']=='현대' and v['model']=='싼타페',"싼타페 카드")
        row=dict(v,snapshot=r)
        html=model_panel(row,"verify",santa_fe_panel('verify') if santa else '')
        ensure("consult-card" in html and html.count('class="yr-rate ')==len(d['rates']) and '{title}' not in html,"상담 카드 연결")
        ensure(not re.search(r'\d[\d,]*\s*대(?:\b|중|의|가|를|에서|에|당)',html),"비공개 수량")
    raw=json.dumps(edition,ensure_ascii=False)
    ensure(not re.search(r'legacy_data\.|"(?:n|qty|units_sold|count|vid|vbeln|equnr|serge|kunnr|api_key|token|_count|opt_total)"\s*:|\d[\d,]*\s*대(?:\b|중|의|가|를|에서|에|당)',raw,re.I),"원본·대수 필드")
    return edition

def read_edition(path):
    env=json.loads(path.read_bytes())
    ensure(set(env)=={'payload','sha256'} and digest(env["payload"])==env["sha256"],"자료 손상")
    return check(env['payload'])
