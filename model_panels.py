"""Model-wide aggregate quote incidence and separately sourced sales examples."""
import re
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from datetime import date
import json
from option_cards import OPTIONS, santa_fe_panel
from pilot_displays import e, symbol, link

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
QUOTE_STYLE = "<style>" + (ROOT / "assets" / "pilot-displays.css").read_text(encoding="utf-8") + "</style>"
def valid_rate(value):
    return (isinstance(value, str) and re.fullmatch(r'(?:[0-9]{1,2}\.[0-9]|100\.0)%', value)
            and value != "0.0%") or value == "0.1% 미만"


def validate(row):
    if set(row) != {"meta","start","end","leader","options","rates"}:
        raise ValueError("Unexpected release fields")
    if row["start"] and not date.fromisoformat(row["start"]) <= date.fromisoformat(row["end"]):
        raise ValueError("Invalid period")
    leader = row["leader"]
    if leader and (len(leader)!=3 or not valid_rate(leader[2])):
        raise ValueError("Invalid leader")
    seen = set()
    last_rate, last_rank = 101.0, 0
    for index,(rank,name,value) in enumerate(row["options"],1):
        if (not name or name in seen or not valid_rate(value)
            or type(rank) is not int or rank <= 0 or rank not in {last_rank,index}):
            raise ValueError("Invalid ranking")
        rate = 0.0 if value == "0.1% 미만" else float(value[:-1])
        if last_rate < rate or (rank == last_rank and last_rate != rate):
            raise ValueError("Inconsistent ranks")
        seen.add(name)
        last_rank, last_rate = rank, rate


def _title(name):
    return {"Pearl White Multi-":"Pearl White",
            "빌트인 캠 2 + 증강현실 내비게이션":"빌트인 캠 2 + 증강현실 내비",
            "빌트인 캠 2, 증강현실 내비게이션":"빌트인 캠 2 + 증강현실 내비",
            "BOSE 서라운드 사운드 시스템 외":"BOSE 서라운드 외",
            "일렉트로크로믹 글래스 루프":"전자 변색 글래스 루프"}.get(name,name)


def _meter(rank,name,rate):
    label=f"{rank}위 {name} · 견적 선택률 {rate}"
    width="0.1%" if rate=="0.1% 미만" else rate
    return (f'<div class="iq-stat" title="{e(label)}" aria-label="{e(label)}" role="img">'
            f'<div><span><em>{rank}</em>{e(_title(name))}</span><b>{e(rate)}</b></div>'
            f'<div class="iq-track"><i style="width:{width}"></i></div></div>')


def _metrics(row):
    head=""
    if row["leader"]:
        title,name,rate=row["leader"]
        head=(f'<div class="iq-head"><div class="iq-spec"><span class="iq-tag">{e(title)}</span>'
              f'<strong>{e(name)}</strong><span class="yr-sub">{e(rate)}</span></div></div>')
    items=row["options"]
    if not items:
        return head
    meters="".join(_meter(*item) for item in items[:4])
    detail="".join(f'<div class="yr-record"><em>{rank}</em><span>{e(name)}</span>'
                   f'<b>{e(rate)}</b></div>' for rank,name,rate in items)
    note = ('<div class="yr-note">외장색은 견적에 적힌 품목별로 집계해 실제 차량 색상과 다를 수 있습니다.</div>'
            if row["meta"]["model"] == "Model Y" and row["meta"]["brand"] == "테슬라" else "")
    return (head + '<div class="iq-heading">전체 트림 유상 옵션 선택률 <span class="yr-caption">신차장기 투입 차량 중 해당 옵션이 견적에 포함된 비율 · 트림별 가격 차이 포함</span></div>'
            f'<div class="iq-meters">{meters}</div>'
            f'<details class="yr-more"><summary>전체 순위 {len(items)}개{symbol("expand_more")}</summary>'
            f'<div class="yr-expanded"><div class="yr-note">유상 외장색을 포함하며 일부 품목명은 줄여 썼습니다.</div>'
            f'{note}{detail}</div></details>')


def _amount(code):
    if code.endswith("@"):
        return f'{int(code[:-1]):,}만 원'
    return f"+{int(code):,}만 원" if code.isdigit() else e(code)


def card_rate(row, name):
    metric = row["rates"].get(name)
    if not metric:
        return ""
    kind,source,rate = metric
    if not valid_rate(rate) or not source:
        raise ValueError("Invalid rate")
    if kind == "quote":
        if not any(opt == source and rate == val for _,opt,val in row["options"]):
            raise ValueError("Incorrect option mapping")
        label, style = "견적 선택률", "quote"
    elif kind in ("trim","spec"):
        label, style = ("트림 비중" if kind == "trim" else "사양 비중"), "spec"
    else:
        raise ValueError("Unknown rate")
    title = f"{source} · {label} {rate}"
    reference = (f'<span class="yr-ref">견적 품목 · {e(source)}</span>' if kind == "quote" and
                 "".join(name.split()).casefold() != "".join(source.split()).casefold() else "")
    return (f'<div class="yr-rate yr-{style}" title="{e(title)}" aria-label="{e(title)}" role="group">'
            f'<div><span>{label}</span><b>{e(rate)}</b></div>{reference}</div>')


def _variants(c):
    return "".join(
        f'<div class="trim-price"><div><span>{e(z["trim"])}</span><strong>{e(z["amount"])}</strong></div>'
        f'<p>{e(z["condition"])}<br>{e(z["breakdown"])}</p></div>'
        for z in c["variants"])


def _card(c, row):
    if c.get("variants"):
        return ('<div class="consult-card iq-card" role="listitem">'
                f'<div class="consult-title">{symbol(c["icon"])}{e(c["name"])}</div>'
                f'{card_rate(row,c["name"])}{_variants(c)}'
                f'<div class="iq-talk">{symbol("chat_bubble_outline")}<span>{e(c["tip"])}</span></div></div>')
    return ('<div class="consult-card iq-card" role="listitem"><div class="iq-line">'
            f'<div class="consult-title">{symbol(c["icon"])}{e(c["name"])}</div>'
            f'<strong>{_amount(c["amount"])}</strong></div>'
            f'{card_rate(row, c["name"])}'
            f'<div class="iq-body">{e(c["detail"])}</div>'
            f'<div class="iq-talk">{symbol("chat_bubble_outline")}<span>{e(c["tip"])}</span></div></div>')


def _advice(cfg,rail_id,row):
    more=len(cfg["items"])>1
    controls=""
    if more:
        controls = '<div class="rail-controls">' + "".join(
            f'<button type="button" aria-controls="{e(rail_id)}" aria-label="{a} 옵션" data-move="{v}">'
            f'{symbol(icon)}</button>' for a,v,icon in
            [("이전",-1,"chevron_left"),("다음",1,"chevron_right")])+'</div>'
    cards="".join(_card(c,row) for c in cfg["items"])
    source=link(cfg["source"],cfg["ref"] if "second" not in cfg else "ES 350e 공식 가격")
    if "second" in cfg:
        source += link(cfg["second"],"ES 500e 공식 가격")
    if "twin" in cfg:
        source += link(cfg["twin"],"트윈 모터 가격표")
    if "hybrid" in cfg:
        source += link(cfg["hybrid"],"하이브리드 공식 가격표")
    for url,label in cfg.get("additional_prices",[]):
        if urlsplit(url).scheme != "https":
            raise ValueError("Invalid price source")
        source += link(url,label)
    title = "트림별 상담 카드" if cfg.get("trim_only") else "옵션 상담 카드"
    rail="consult-rail" if more else "iq-single"
    return (f'<div class="consult-head"><div><div class="iq-heading">{title}</div>'
            f'<div class="consult-spec">가격표 기준 · {e(cfg["spec"])}</div></div>{controls}</div>'
            f'<div class="{rail}" id="{e(rail_id)}" tabindex="0" role="list" aria-label="상담 카드">{cards}</div>'
            f'<div class="consult-source">{source}</div>')


def matched_model(vehicle):
    """Allow sales material only for the validated, active model and source period."""
    if vehicle.get("active")!="Y":
        return None, None
    try:
        snapshot=vehicle["snapshot"]
        row,cfg=snapshot["display"],snapshot["cards"]
        for k,value in row["meta"].items():
            actual=vehicle.get(k)
            if (actual.strip() if isinstance(actual,str) else "")!=value:
                return None, None
        return row,cfg
    except (KeyError, TypeError, OSError, ValueError, AttributeError):
        return None, None


def model_panel(vehicle, rail_id, original=""):
    row,cfg=matched_model(vehicle)
    if row is None:
        return ""
    try:
        content = (_advice(cfg,rail_id,row) if cfg else
                   santa_fe_panel(rail_id, lambda name: card_rate(row, name)) if original else "")
        if not content:
            return ""
        period=""
        if row["start"]:
            begin,end=[row[k].replace("-",".") for k in ("start","end")]
            period=f'<div class="yr-period">집계 기간 {begin} ~ {end}</div>'
        checked=vehicle["snapshot"].get("reviewed","")
        if checked:
            title = "과거 견적 예시 · 현재 사양·추가금 미확인" if vehicle.get("verification_status") == "CONFIGURATOR_ONLY" else "가격표·상담 카드 확인"
            period+=f'<div class="yr-period">{title} {e(checked.replace("-","."))}</div>'
        historical = ('<div class="yr-note">싼타페 기존·신형 혼재 가능 과거 견적 참고 통계입니다. 더 뉴 싼타페의 옵션 선택률로 해석하지 마세요.</div>' if row['meta']['brand'] == '현대' and row['meta']['model'] == '싼타페' else '')
        return ('<div class="iq yr">'+historical+_metrics(row)+content+period+'</div>')
    except (KeyError, TypeError, OSError, ValueError, AttributeError):
        return ""
